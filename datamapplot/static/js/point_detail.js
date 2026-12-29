/**
 * Shows the metadata of the point that was clicked last, until it is closed or
 * another point is clicked. The point is marked on the map.
 */
class PointDetailWidget {
    /**
     * @param {HTMLElement} container
     * @param {Object} options
     * @param {string} options.title
     * @param {Array<Object>} options.fields  The first one is the main text.
     * @param {string|null} options.template  HTML with {column} placeholders, instead.
     * @param {Object|null} options.image  The field with the address of an image.
     * @param {Object|null} options.link  The field with the address of a page.
     * @param {string} options.placeholder  Shown without a point, in a drawer; in
     *   a corner, the panel is hidden then.
     */
    constructor(container, options, datamap) {
        Object.assign(this, options);
        this.container = container;
        this.datamap = datamap;
        this.point = null;
        const drawer = container.closest('.drawer-container');
        this.drawer = ['left', 'right', 'bottom'].find((side) => drawer?.classList.contains(`drawer-${side}`));
        this.fieldsByName = Object.fromEntries(this.fields.map((field) => [field.name, field]));
        this._render();
        this._update();

        const { id } = container;
        datamap.onClick(id, (info, event) => {
            if (!info?.picked || info.layer?.id !== 'dataPointLayer') return;
            if (datamap.isInputTaken(id)) return;
            // A tap shows the card for touch screens, which has a button for this
            if (datamap._tapInspect?.shouldSuppressUserClick(info, event)) return;
            this.show(info.index);
        });
        datamap.addPointAction(id, { label: this.title, run: (index) => this.show(index) });
    }

    _render() {
        const heading = document.createElement('div');
        heading.className = 'dmp-heading';
        const name = document.createElement('span');
        name.textContent = this.title;
        this.closeButton = document.createElement('button');
        this.closeButton.className = 'dmp-button icon';
        this.closeButton.title = 'Close';
        this.closeButton.setAttribute('aria-label', 'Close');
        this.closeButton.innerHTML = widgetIcons.close;
        this.closeButton.addEventListener('click', () => this.show(null));
        heading.append(name, this.closeButton);
        this.content = document.createElement('div');
        this.content.className = 'dmp-scroll point-detail-content';
        this.content.setAttribute('aria-live', 'polite');
        this.container.append(heading, this.content);
    }

    /** Show a point by its index, or none with null. */
    show(point) {
        this.point = point;
        this._update();
        if (point !== null && this.drawer && window.drawerManager) {
            window.drawerManager.openDrawer(this.drawer);
        }
    }

    getState() {
        return { point: this.point };
    }

    setState({ point = null } = {}) {
        this.datamap.loaded.then(() => {
            const isPoint = Number.isInteger(point) && point >= 0 && point < this.datamap.pointData.x.length;
            this.point = isPoint ? point : null;
            this._update();
        });
    }

    _update() {
        const { point } = this;
        const isEmpty = point === null;
        this.container.classList.toggle('point-detail-closed', isEmpty && !this.drawer);
        this.closeButton.style.visibility = isEmpty ? 'hidden' : '';
        if (isEmpty) {
            const message = document.createElement('div');
            message.className = 'dmp-empty';
            message.textContent = this.placeholder;
            this.content.replaceChildren(message);
        } else {
            this.content.replaceChildren(...this._describe(point));
            this.content.scrollTop = 0;
        }
        this.datamap.markPoints(this.container.id, isEmpty ? [] : [point]);
    }

    _describe(point) {
        const value = (field) => this.datamap.metaData[field.name]?.[point] ?? null;
        const parts = [];
        const image = this.image && handlerTools.safeUrl(value(this.image), { image: true });
        if (image) {
            const element = document.createElement('img');
            element.className = 'point-detail-image';
            element.alt = this.image.label;
            element.addEventListener('error', () => element.remove());
            element.src = image;
            parts.push(element);
        }
        if (this.template !== null) {
            const element = document.createElement('div');
            element.className = 'dmp-text';
            element.innerHTML = handlerTools.fillTemplate(this.template, point, this.fieldsByName);
            parts.push(element);
        } else {
            this.fields.forEach((field, i) => {
                const html = handlerTools.formatHtml(value(field), field);
                if (html === '') return;
                const text = document.createElement('div');
                text.className = 'dmp-text point-detail-value';
                text.innerHTML = html;
                if (i === 0) {
                    text.classList.add('point-detail-main');
                    parts.push(text);
                    return;
                }
                const row = document.createElement('div');
                row.className = 'dmp-field';
                const label = document.createElement('div');
                label.className = 'dmp-label';
                label.textContent = field.label;
                row.append(label, text);
                parts.push(row);
            });
        }
        const link = this.link && handlerTools.safeUrl(value(this.link));
        if (link) {
            const row = document.createElement('div');
            row.className = 'dmp-text';
            const element = document.createElement('a');
            element.href = link;
            element.target = '_blank';
            element.rel = 'noopener noreferrer';
            element.textContent = this.link.label;
            row.append(element);
            parts.push(row);
        }
        return parts;
    }
}
