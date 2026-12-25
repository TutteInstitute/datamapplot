/**
 * Leads readers through views of the map, each with a text, and copies links
 * to the page as it looks at the moment.
 *
 * What a view does not mention is as it was when the plot opened, so a view
 * looks the same whichever one comes before it.
 */
class StoryWidget {
    /**
     * @param {HTMLElement} container
     * @param {Object} options
     * @param {string} options.id  The id of this widget in datamap.widgets.
     * @param {Array<Object>} options.views  name, text, html, bounds, and the
     *   states of other widgets by their id.
     * @param {number|null} options.autoplay  Seconds for each view.
     * @param {boolean} options.shareLink
     */
    constructor(container, { id, views, autoplay, shareLink }, datamap) {
        this.container = container;
        this.id = id;
        this.views = views;
        this.autoplay = autoplay;
        this.datamap = datamap;
        this.current = 0;
        this.timer = null;
        this.start = null;
        // What the views set, and so has to be reset for those that do not
        this.movesMap = views.some((view) => view.bounds);
        this.widgetIds = [...new Set(views.flatMap((view) => Object.keys(view.states)))];
        // Pages inside of notebooks have no address, only their contents
        this.canShare = shareLink && StoryWidget.hasAddress();
        this._render();
        if (views.length > 0) this._showText();
        container.style.display = views.length > 0 || this.canShare ? '' : 'none';
        datamap.loaded.then(() => this._begin());
    }

    static hasAddress() {
        return ['http:', 'https:', 'file:'].includes(window.location.protocol);
    }

    async _begin() {
        this.start = {
            view: this.datamap.getViewState(),
            states: Object.fromEntries(this.widgetIds
                .filter((id) => this.datamap.widgets[id])
                .map((id) => [id, this.datamap.widgets[id].getState()])),
        };
        if (this.canShare) window.addEventListener('hashchange', () => this._openLink());
        if (this.canShare && await this._openLink()) return;
        if (this.views.length === 0) return;
        this._apply(this.views[0], { duration: 0 });
        const isStill = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (!isStill) this.play();
    }

    // ------------------------------------------------------------------
    //  Views
    // ------------------------------------------------------------------

    _hasView(index) {
        return Number.isInteger(index) && index >= 0 && index < this.views.length;
    }

    /** Go to a view by its number, from 0. */
    show(index) {
        if (!this._hasView(index)) return;
        this.current = index;
        this._showText();
        if (this.start) this._apply(this.views[index]);
    }

    play() {
        if (!this.playButton || this.timer !== null) return;
        // From the start again after the last view
        if (this.current === this.views.length - 1) this.show(0);
        this.timer = setInterval(() => {
            this.show(this.current + 1);
            if (this.current === this.views.length - 1) this.pause();
        }, this.autoplay * 1000);
        this._updateButtons();
    }

    pause() {
        if (this.timer === null) return;
        clearInterval(this.timer);
        this.timer = null;
        this._updateButtons();
    }

    getState() {
        return { view: this.current };
    }

    setState({ view = 0 } = {}) {
        this.pause();
        this.show(view);
    }

    _apply(view, { duration = 1000 } = {}) {
        for (const id of Object.keys(this.start.states)) {
            this.datamap.widgets[id].setState(view.states[id] ?? this.start.states[id]);
        }
        // Afterwards, as widgets may move the map as well
        if (view.bounds) this.datamap.zoomToBounds(view.bounds, { duration });
        else if (this.movesMap) {
            this.datamap.setViewState({ ...this.start.view, transitionDuration: duration });
        }
    }

    // ------------------------------------------------------------------
    //  Links
    // ------------------------------------------------------------------

    /** The address of the page as it looks now. */
    async createLink() {
        const { datamap } = this;
        const states = datamap.getWidgetStates();
        delete states[this.id];
        const { longitude, latitude, zoom } = datamap.getViewState();
        const state = {
            version: 1,
            view: { longitude, latitude, zoom, size: StoryWidget.screenSize() },
            step: this.current,
            states,
        };
        const url = new URL(window.location.href);
        url.hash = `datamap=${await StoryWidget.encode(state)}`;
        return url.href;
    }

    /** Show what the address of the page says. Returns whether it says anything. */
    async _openLink() {
        const match = window.location.hash.match(/^#datamap=(.+)$/);
        if (!match || match[1] === this.ownHash) return false;
        let state;
        try {
            state = await StoryWidget.decode(match[1]);
            if (state?.version !== 1) throw new Error('unknown version');
        } catch (error) {
            console.warn('The link to this data map cannot be read:', error);
            this._showMessage('This link cannot be read.');
            return false;
        }
        this.pause();
        if (this._hasView(state.step)) {
            this.current = state.step;
            this._showText();
        }
        const { datamap } = this;
        for (const [id, widgetState] of Object.entries(state.states ?? {})) {
            if (id === this.id) continue;
            // Links may be from an earlier version of the plot, or edited
            try { datamap.setWidgetStates({ [id]: widgetState }); } catch (error) {
                console.warn(`The link has no valid state for ${id}:`, error);
            }
        }
        const { longitude, latitude, zoom, size } = state.view ?? {};
        if ([longitude, latitude, zoom, size].every(Number.isFinite) && size > 0) {
            // As much of the map, whatever the size of the window
            datamap.setViewState({
                longitude, latitude, zoom: zoom + Math.log2(StoryWidget.screenSize() / size), transitionDuration: 0,
            });
        }
        return true;
    }

    static screenSize() {
        const { clientWidth, clientHeight } = document.documentElement;
        return Math.min(clientWidth, clientHeight);
    }

    /** Write JSON for an address, compressed where browsers can. */
    static async encode(value) {
        let bytes = new TextEncoder().encode(JSON.stringify(value));
        const isCompressed = typeof CompressionStream === 'function';
        if (isCompressed) {
            const stream = new Blob([bytes]).stream().pipeThrough(new CompressionStream('deflate-raw'));
            bytes = new Uint8Array(await new Response(stream).arrayBuffer());
        }
        let text = '';
        for (const byte of bytes) text += String.fromCharCode(byte);
        const encoded = btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
        return (isCompressed ? 'z' : 'j') + encoded;
    }

    static async decode(text) {
        const binary = atob(text.slice(1).replace(/-/g, '+').replace(/_/g, '/'));
        let bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
        if (text[0] === 'z') {
            const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
            bytes = new Uint8Array(await new Response(stream).arrayBuffer());
        }
        return JSON.parse(new TextDecoder().decode(bytes));
    }

    async _share() {
        const link = await this.createLink();
        // Also in the address bar, for browsers that do not let pages copy
        this.ownHash = link.split('#datamap=')[1];
        window.history.replaceState(null, '', link);
        let isCopied = true;
        try { await navigator.clipboard.writeText(link); } catch (error) { isCopied = false; }
        const isLong = link.length > 8000 ? ' It is long, so some apps may cut it off.' : '';
        this._showMessage(isCopied
            ? `Link copied.${isLong}`
            : `The link is in the address bar.${isLong}`);
    }

    // ------------------------------------------------------------------
    //  Panel
    // ------------------------------------------------------------------

    _render() {
        const create = (tag, className, parent = this.container) => {
            const element = document.createElement(tag);
            element.className = className;
            parent.append(element);
            return element;
        };
        const button = (name, content, onClick, className = 'dmp-button icon') => {
            const element = create('button', className, this.controls);
            element.title = name;
            element.innerHTML = content;
            element.addEventListener('click', onClick);
            if (className.includes('icon')) element.setAttribute('aria-label', name);
            return element;
        };
        if (this.views.length > 0) {
            this.container.classList.add('story-with-views');
            this.heading = create('div', 'dmp-heading');
            this.text = create('div', 'dmp-text dmp-scroll story-text');
            this.text.setAttribute('aria-live', 'polite');
        }
        this.controls = create('div', 'dmp-row story-controls');
        if (this.views.length > 1) {
            const go = (change) => () => {
                this.pause();
                this.show(this.current + change);
            };
            this.previousButton = button('Previous', '<span class="dmp-chevron left"></span>', go(-1));
            this.position = create('span', 'dmp-muted story-position', this.controls);
            this.nextButton = button('Next', '<span class="dmp-chevron"></span>', go(1));
            if (this.autoplay) {
                this.playButton = button('Play', widgetIcons.play, () => (
                    this.timer === null ? this.play() : this.pause()
                ));
                // Readers who move the map want to look at it
                for (const type of ['pointerdown', 'wheel']) {
                    this.datamap.container.addEventListener(type, () => this.pause(), { capture: true, passive: true });
                }
            }
        }
        if (this.canShare) {
            button(
                'Copy a link to the map as it is now', `${widgetIcons.link}Copy link`,
                () => this._share(), 'dmp-button story-share'
            );
        }
        this.controls.hidden = this.controls.children.length === 0;
        this.message = create('div', 'dmp-empty story-message');
        this.message.setAttribute('role', 'status');
        this.message.hidden = true;
    }

    _showText() {
        const { name, text, html } = this.views[this.current];
        this.heading.textContent = name;
        this.heading.hidden = !name;
        this.text.classList.toggle('story-html', html);
        this.text[html ? 'innerHTML' : 'textContent'] = text;
        this.text.hidden = !text;
        this.text.scrollTop = 0;
        if (this.message) this.message.hidden = true;
        this._updateButtons();
    }

    _updateButtons() {
        if (this.views.length < 2) return;
        const last = this.views.length - 1;
        this.position.textContent = `${this.current + 1} / ${last + 1}`;
        this.previousButton.disabled = this.current === 0;
        this.nextButton.disabled = this.current === last;
        if (this.playButton) {
            const name = this.timer === null ? 'Play' : 'Pause';
            this.playButton.title = name;
            this.playButton.setAttribute('aria-label', name);
            this.playButton.innerHTML = widgetIcons[name.toLowerCase()];
        }
    }

    _showMessage(text) {
        this.message.textContent = text;
        this.message.hidden = false;
    }
}
