/**
 * Annotations on the map: text, arrows, circles and rectangles.
 *
 * They are drawn on a canvas over the map and under the widgets, which never
 * takes any events. Their positions are those of the data, and are projected to
 * the screen each time the view changes.
 *
 * Pointer events are caught on their way to the map: those for annotations stop
 * here, and all others go on, so that the map and the widgets work as always.
 *
 * An annotation is a plain object, the same as in exported files:
 *   { id, type: 'text', position, text, color, size, ... }
 *   { id, type: 'arrow', start, end, color, width, arrowheadSize }
 *   { id, type: 'circle', center, radius, strokeColor, strokeWidth, fillColor, fillOpacity }
 *   { id, type: 'rectangle', topLeft, bottomRight, strokeColor, ... }
 */
class AnnotationWidget {
    static TYPES = {
        text: { title: 'Text', points: ['position'] },
        arrow: { title: 'Arrow', points: ['start', 'end'] },
        circle: { title: 'Circle', points: ['center'] },
        rectangle: { title: 'Rectangle', points: ['topLeft', 'bottomRight'] },
    };

    /** All annotation widgets of the page, and the one that was used last. */
    static instances = new Set();
    static current = null;

    constructor(containerId, config, datamap) {
        this.containerId = containerId;
        this.config = config;
        this.datamap = datamap;
        this.container = document.getElementById(containerId);
        this.readOnly = config.features.read_only;

        this.annotations = [];
        this.selectedId = null;
        this.tool = null;
        this.draft = null;       // what is being drawn
        this.gesture = null;     // what the pointer is doing, from down to up
        this.editor = null;      // the text field, while there is one
        this.undoStack = [];
        this.redoStack = [];

        const page = getComputedStyle(document.body);
        const { defaults } = config;
        this.fontFamily = page.fontFamily;
        this.style = {
            textColor: defaults.text_color ?? page.color,
            textSize: defaults.text_size,
            strokeColor: defaults.stroke_color ?? this._themeColor('danger'),
            strokeWidth: defaults.stroke_width,
            fillOpacity: defaults.fill_opacity,
        };
        this.palette = config.palette ?? [
            page.color, this._themeColor('danger'), this._themeColor('accent'),
            '#f28e2b', '#59a14f', '#b07aa1',
        ];

        AnnotationWidget.instances.add(this);
        AnnotationWidget.current ??= this;
        this._events = new AbortController();
        this._createCanvas();
        this.datamap.onViewStateChange(this.containerId, () => this.redraw());
        if (!this.readOnly) {
            this._createPanel();
            this._listen();
        }
        this.annotations = this._read(this._stored() ?? config.initial_annotations);
        this._update();
    }

    /** Take the widget off the page. */
    destroy() {
        this.editor?.close(false);
        this.selectTool(null);
        this._events.abort();
        this._resizeObserver.disconnect();
        this.datamap.offViewStateChange(this.containerId);
        this.datamap.setInputMode(this.containerId, null);
        cancelAnimationFrame(this._frame);
        this.canvas.remove();
        this.container.replaceChildren();
        AnnotationWidget.instances.delete(this);
        if (AnnotationWidget.current === this) AnnotationWidget.current = null;
    }

    get selected() {
        return this.annotations.find((a) => a.id === this.selectedId) ?? null;
    }

    _themeColor(name) {
        // As a color rather than a variable, for the canvas and exported files
        const probe = document.createElement('span');
        probe.style.color = `var(--dmp-${name}-color)`;
        document.body.append(probe);
        const { color } = getComputedStyle(probe);
        probe.remove();
        return color;
    }

    // ------------------------------------------------------------------
    //  Reading and changing annotations
    // ------------------------------------------------------------------

    /** Complete and check annotations from Python or a file. */
    _read(list) {
        if (!Array.isArray(list)) throw new Error('it has no list of annotations');
        const ids = new Set();
        return list.map((given, i) => {
            const type = AnnotationWidget.TYPES[given?.type];
            if (!type) throw new Error(`annotation ${i + 1} has the unknown type "${given?.type}"`);
            const isPoint = (p) => Number.isFinite(p?.x) && Number.isFinite(p?.y);
            if (!type.points.every((name) => isPoint(given[name]))
                || (given.type === 'circle' && !(given.radius > 0))
                || (given.type === 'text' && typeof given.text !== 'string')) {
                throw new Error(`annotation ${i + 1} (${given.type}) is not complete`);
            }
            const annotation = this._new(given.type, structuredClone(given));
            if (ids.has(annotation.id)) annotation.id = this._newId();
            ids.add(annotation.id);
            return annotation;
        });
    }

    _newId() {
        return `ann-${Date.now()}-${Math.random().toString(36).slice(2, 11)}`;
    }

    /** An annotation with the current style, except for what is given. */
    _new(type, given) {
        const { style } = this;
        const known = Object.fromEntries(Object.entries(given).filter(([, value]) => value != null));
        const base = { id: this._newId(), type, created: Date.now(), modified: Date.now() };
        if (type === 'text') {
            return {
                ...base, color: style.textColor, size: style.textSize, fontWeight: 'normal',
                fontFamily: this.fontFamily, padding: 4, ...known,
            };
        }
        if (type === 'arrow') {
            return { ...base, color: style.strokeColor, width: style.strokeWidth, arrowheadSize: 10, ...known };
        }
        return {
            ...base, strokeColor: style.strokeColor, strokeWidth: style.strokeWidth,
            fillColor: known.strokeColor ?? style.strokeColor, fillOpacity: style.fillOpacity, ...known,
        };
    }

    /**
     * Make a change that can be undone.
     * @param {Function} change  Changes this.annotations or what is in it.
     */
    change(change) {
        const before = structuredClone(this.annotations);
        change();
        this._commit(before);
    }

    /** Keep what has changed since `before` was copied. */
    _commit(before) {
        if (JSON.stringify(before) !== JSON.stringify(this.annotations)) {
            this.undoStack.push(before);
            if (this.undoStack.length > 100) this.undoStack.shift();
            this.redoStack = [];
            this._store();
        }
        this._update();
    }

    undo() { this._step(this.undoStack, this.redoStack); }

    redo() { this._step(this.redoStack, this.undoStack); }

    _step(from, to) {
        if (!from.length) return;
        this._cancel();
        to.push(this.annotations);
        this.annotations = from.pop();
        this._store();
        this._update();
    }

    addAnnotation(annotation) {
        const [added] = this._read([annotation]);
        this.change(() => this.annotations.push(added));
        return added.id;
    }

    deleteAnnotation(id) {
        this.change(() => { this.annotations = this.annotations.filter((a) => a.id !== id); });
    }

    clearAnnotations() {
        this.change(() => { this.annotations = []; });
    }

    /** Replace all annotations with those of an exported file. */
    loadAnnotations(list) {
        const read = this._read(list);
        this.change(() => { this.annotations = read; });
    }

    selectAnnotation(id) {
        AnnotationWidget.current = this;
        for (const other of AnnotationWidget.instances) {
            if (other !== this && id && other.selectedId) other.selectAnnotation(null);
        }
        this.selectedId = id;
        this._update();
    }

    // ------------------------------------------------------------------
    //  Files and storage
    // ------------------------------------------------------------------

    exportAnnotations() {
        const contents = {
            version: '1.0', created: new Date().toISOString(), annotations: this.annotations,
        };
        const url = URL.createObjectURL(
            new Blob([JSON.stringify(contents, null, 2)], { type: 'application/json' })
        );
        const link = document.createElement('a');
        link.href = url;
        link.download = this.config.features.export_filename ?? `annotations-${Date.now()}.json`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }

    async importFile(file) {
        try {
            this.loadAnnotations(JSON.parse(await file.text()).annotations);
            this._showMessage('');
        } catch (error) {
            this._showMessage(`${file.name} could not be loaded: ${error.message}.`);
        }
    }

    get _storageKey() {
        const { persist } = this.config.features;
        const name = typeof persist === 'string' ? persist : `${location.pathname}#${this.containerId}`;
        return `datamapplot-annotations:${name}`;
    }

    _stored() {
        if (!this.config.features.persist) return null;
        try {
            const stored = JSON.parse(localStorage.getItem(this._storageKey));
            if (stored) this._read(stored);
            return stored;
        } catch (error) {
            console.warn('The stored annotations could not be read', error);
            return null;
        }
    }

    _store() {
        if (!this.config.features.persist) return;
        try {
            localStorage.setItem(this._storageKey, JSON.stringify(this.annotations));
        } catch (error) {
            this._showMessage('The annotations could not be stored in this browser.');
        }
    }

    // ------------------------------------------------------------------
    //  The panel
    // ------------------------------------------------------------------

    _createPanel() {
        const { tools, features } = this.config;
        const button = (action, title, icon = action) => `
            <button class="dmp-button icon" data-action="${action}" title="${title}">${widgetIcons[icon]}</button>`;
        this.container.innerHTML = `
            <div class="dmp-heading"><span>Annotations</span>
                <div class="dmp-row">
                    ${button('undo', 'Undo')}${button('redo', 'Redo')}
                    ${features.import ? button('import', 'Load from a file', 'upload') : ''}
                    ${features.export ? button('export', 'Save to a file', 'download') : ''}
                </div>
            </div>
            <div class="dmp-segments annotation-tools">
                ${Object.entries(AnnotationWidget.TYPES).filter(([type]) => tools[type]).map(([type, { title }]) => `
                    <button class="dmp-button" data-tool="${type}" title="${title}" aria-pressed="false">${widgetIcons[type]}</button>`).join('')}
            </div>
            <div class="dmp-row annotation-style">
                <div class="annotation-palette"></div>
                <span class="dmp-muted"></span>
                <input type="range">
            </div>
            <div class="dmp-list dmp-scroll annotation-list"></div>
            <div class="dmp-text annotation-message" style="display:none"></div>
            <input type="file" accept=".json,application/json" style="display:none">`;

        const find = (selector) => this.container.querySelector(selector);
        this.parts = {
            style: find('.annotation-style'), palette: find('.annotation-palette'),
            sizeLabel: find('.annotation-style > span'), size: find('input[type="range"]'),
            list: find('.annotation-list'), message: find('.annotation-message'),
            file: find('input[type="file"]'),
        };
        const actions = {
            undo: () => this.undo(),
            redo: () => this.redo(),
            import: () => this.parts.file.click(),
            export: () => this.exportAnnotations(),
        };
        this.container.addEventListener('click', (event) => {
            const clicked = event.target.closest('button');
            if (!clicked) return;
            AnnotationWidget.current = this;
            const { action, tool } = clicked.dataset;
            if (action) actions[action]();
            if (tool) this.selectTool(tool === this.tool ? null : tool);
        });
        this.parts.file.addEventListener('change', () => {
            const [file] = this.parts.file.files;
            if (file) this.importFile(file);
            this.parts.file.value = '';  // so that the same file can be loaded again
        });

        for (const color of this.palette) {
            const swatch = document.createElement('button');
            swatch.className = 'dmp-swatch';
            swatch.title = color;
            swatch.style.backgroundColor = color;
            swatch.addEventListener('click', () => this.change(() => this._setStyle({ color })));
            this.parts.palette.append(swatch);
        }
        // One step to undo for all sizes until the slider is released
        let before = null;
        this.parts.size.addEventListener('input', () => {
            before ??= structuredClone(this.annotations);
            this._setStyle({ size: Number(this.parts.size.value) });
            this.redraw();
        });
        this.parts.size.addEventListener('change', () => {
            if (before) this._commit(before);
            before = null;
        });
    }

    /** The color and size of the selected annotation, or of the next one. */
    _getStyle() {
        const a = this.selected;
        const type = a?.type ?? this.tool;
        if (!type) return null;
        const { style } = this;
        if (type === 'text') return { type, color: a?.color ?? style.textColor, size: a?.size ?? style.textSize };
        return {
            type,
            color: a?.strokeColor ?? a?.color ?? style.strokeColor,
            size: a?.strokeWidth ?? a?.width ?? style.strokeWidth,
        };
    }

    /** Set it, also for the annotations that come next. */
    _setStyle({ color, size }) {
        const { style, selected } = this;
        const type = selected?.type ?? this.tool;
        const set = (target, names, value) => {
            if (target && value !== undefined) for (const name of names) target[name] = value;
        };
        if (type === 'text') {
            set(style, ['textColor'], color);
            set(style, ['textSize'], size);
            set(selected, ['color'], color);
            set(selected, ['size'], size);
        } else if (type) {
            set(style, ['strokeColor'], color);
            set(style, ['strokeWidth'], size);
            const isArrow = type === 'arrow';
            set(selected, isArrow ? ['color'] : ['strokeColor', 'fillColor'], color);
            set(selected, isArrow ? ['width'] : ['strokeWidth'], size);
        }
        if (selected) selected.modified = Date.now();
    }

    _showMessage(text) {
        if (!this.parts) return;
        this.parts.message.textContent = text;
        this.parts.message.style.display = text ? '' : 'none';
    }

    /** Bring the panel and the canvas up to date. */
    _update() {
        if (!this.selected) this.selectedId = null;
        this.redraw();
        if (this.readOnly) return;
        const { parts } = this;
        const setDisabled = (action, disabled) => {
            const button = this.container.querySelector(`[data-action="${action}"]`);
            if (button) button.disabled = disabled;
        };
        setDisabled('undo', !this.undoStack.length);
        setDisabled('redo', !this.redoStack.length);
        setDisabled('export', !this.annotations.length);
        for (const button of this.container.querySelectorAll('[data-tool]')) {
            const isActive = button.dataset.tool === this.tool;
            button.classList.toggle('active', isActive);
            button.setAttribute('aria-pressed', isActive);
        }

        const style = this._getStyle();
        parts.style.style.display = style ? '' : 'none';
        if (style) {
            const isText = style.type === 'text';
            parts.sizeLabel.textContent = isText ? 'Size' : 'Width';
            Object.assign(parts.size, isText ? { min: 8, max: 72 } : { min: 1, max: 12 });
            parts.size.step = isText ? 1 : 0.5;
            parts.size.value = style.size;
            for (const swatch of parts.palette.children) {
                swatch.classList.toggle('active', swatch.title === style.color);
            }
        }

        parts.list.style.display = this.annotations.length ? '' : 'none';
        parts.list.replaceChildren(...this.annotations.map((a) => {
            const { title } = AnnotationWidget.TYPES[a.type];
            const row = document.createElement('div');
            row.className = 'dmp-row';
            row.classList.toggle('active', a.id === this.selectedId);
            row.innerHTML = `${widgetIcons[a.type]}
                <button class="dmp-grow annotation-name"></button>
                <button class="dmp-button icon danger" title="Delete">${widgetIcons.close}</button>`;
            const [, name, remove] = row.children;
            name.textContent = a.type === 'text' ? a.text : title;
            name.addEventListener('click', () => {
                this.selectTool(null);
                this.selectAnnotation(a.id);
                this._bringIntoView(a);
            });
            remove.addEventListener('click', () => this.deleteAnnotation(a.id));
            return row;
        }));
    }

    _bringIntoView(a) {
        const [x, y] = this._toScreen(a[AnnotationWidget.TYPES[a.type].points[0]]);
        if (x > 0 && y > 0 && x < this.canvas.clientWidth && y < this.canvas.clientHeight) return;
        const p = a[AnnotationWidget.TYPES[a.type].points[0]];
        this.datamap.setViewState({ ...this.datamap.getViewState(), longitude: p.x, latitude: p.y });
        this.redraw();
    }

    selectTool(tool) {
        AnnotationWidget.current = this;
        this._cancel();
        if (tool) {
            for (const other of AnnotationWidget.instances) {
                if (other !== this && other.tool) other.selectTool(null);
            }
            this.selectAnnotation(null);
        }
        this.tool = tool;
        this.datamap.setInputMode(this.containerId, tool ? { cursor: 'crosshair' } : null);
        if (!this._events.signal.aborted) this._update();
    }

    /** Give up what is being drawn, moved or written. */
    _cancel() {
        this.editor?.close(false);
        if (this.gesture?.before) this.annotations = this.gesture.before;
        const wasBusy = !!(this.gesture || this.draft);
        this.gesture = null;
        this.draft = null;
        this.snapped = null;
        return wasBusy;
    }

    // ------------------------------------------------------------------
    //  Positions
    // ------------------------------------------------------------------

    _toScreen({ x, y }) {
        return this.datamap.getViewport()?.project([x, y]) ?? [0, 0];
    }

    _toData([sx, sy]) {
        const [x, y] = this.datamap.getViewport().unproject([sx, sy]);
        return { x, y };
    }

    _eventPosition(event) {
        const { left, top } = this.canvas.getBoundingClientRect();
        return [event.clientX - left, event.clientY - top];
    }

    /** The data position for a place on the screen: that of a point near it, if asked for. */
    _snap(place) {
        const { snap_to_points: isOn, snap_distance: distance } = this.config.features;
        const points = this.datamap.pointLayer?.props.data.attributes?.getPosition.value;
        this.snapped = null;
        if (isOn && points) {
            const a = this._toData([place[0] - distance, place[1] - distance]);
            const b = this._toData([place[0] + distance, place[1] + distance]);
            const [left, right] = [Math.min(a.x, b.x), Math.max(a.x, b.x)];
            const [low, high] = [Math.min(a.y, b.y), Math.max(a.y, b.y)];
            let nearest = distance;
            for (let i = 0; i < points.length; i += 2) {
                const x = points[i];
                const y = points[i + 1];
                if (x < left || x > right || y < low || y > high) continue;
                const [sx, sy] = this._toScreen({ x, y });
                const d = Math.hypot(sx - place[0], sy - place[1]);
                if (d <= nearest) [nearest, this.snapped] = [d, { x, y }];
            }
        }
        return this.snapped ? { ...this.snapped } : this._toData(place);
    }

    /** The radius on the screen of a circle, and back. */
    _pixelsPerUnit(center) {
        return Math.abs(this._toScreen({ x: center.x + 1, y: center.y })[0] - this._toScreen(center)[0]);
    }

    _textBox(a) {
        const zoom = this.datamap.getViewState().zoom;
        const scale = a.createdAtZoom == null ? 1 : 2 ** (zoom - a.createdAtZoom);
        const size = Math.max(4, Math.min(a.size * scale, 200));
        const font = `${a.fontWeight} ${size}px ${a.fontFamily}`;
        const lines = a.text.split('\n');
        this.ctx.font = font;
        const w = Math.max(...lines.map((line) => this.ctx.measureText(line).width));
        const h = size * 1.2 * lines.length;
        let [x, y] = this._toScreen(a.position);
        x += a.offset?.x ?? 0;
        y += a.offset?.y ?? 0;
        if (a.align === 'center') { x -= w / 2; y -= h / 2; }
        return { x, y, w, h, size, scale, font, lines };
    }

    /** The places by which an annotation can be resized: [name, x, y]. */
    _handles(a) {
        if (a.type === 'arrow') return ['start', 'end'].map((name) => [name, ...this._toScreen(a[name])]);
        if (a.type === 'circle') {
            const [x, y] = this._toScreen(a.center);
            const r = a.radius * this._pixelsPerUnit(a.center);
            return [['radius', x + r, y], ['radius', x - r, y], ['radius', x, y + r], ['radius', x, y - r]];
        }
        if (a.type === 'rectangle') {
            const [x1, y1] = this._toScreen(a.topLeft);
            const [x2, y2] = this._toScreen(a.bottomRight);
            return [
                [['topLeft', 'topLeft'], x1, y1], [['bottomRight', 'bottomRight'], x2, y2],
                [['topLeft', 'bottomRight'], x1, y2], [['bottomRight', 'topLeft'], x2, y1],
            ];
        }
        const { x, y, w, h } = this._textBox(a);
        return [['size', x + w + a.padding, y + h + a.padding]];
    }

    /** 'edge' or 'inside' if a place is on an annotation. */
    _hit(a, [px, py], slop) {
        if (a.type === 'text') {
            const { x, y, w, h } = this._textBox(a);
            const near = px > x - slop && px < x + w + slop && py > y - slop && py < y + h + slop;
            return near && 'edge';
        }
        if (a.type === 'arrow') {
            const [x1, y1] = this._toScreen(a.start);
            const [x2, y2] = this._toScreen(a.end);
            const [dx, dy] = [x2 - x1, y2 - y1];
            const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy || 1)));
            return Math.hypot(px - x1 - t * dx, py - y1 - t * dy) <= slop + a.width / 2 && 'edge';
        }
        let distance;  // to the outline, negative inside
        if (a.type === 'circle') {
            const [x, y] = this._toScreen(a.center);
            distance = Math.hypot(px - x, py - y) - a.radius * this._pixelsPerUnit(a.center);
        } else {
            const [x1, y1] = this._toScreen(a.topLeft);
            const [x2, y2] = this._toScreen(a.bottomRight);
            const dx = Math.abs(px - (x1 + x2) / 2) - Math.abs(x2 - x1) / 2;
            const dy = Math.abs(py - (y1 + y2) / 2) - Math.abs(y2 - y1) / 2;
            distance = Math.max(dx, dy);
        }
        if (Math.abs(distance) <= slop + a.strokeWidth / 2) return 'edge';
        return distance < 0 && a.fillOpacity > 0 && 'inside';
    }

    /** What is at a place: a handle of the selected annotation, or an annotation. */
    _find(place, isTouch) {
        const slop = isTouch ? 14 : 6;
        const { selected } = this;
        if (selected) {
            const handle = this._handles(selected)
                .find(([, x, y]) => Math.hypot(x - place[0], y - place[1]) <= slop + 2);
            if (handle) return { annotation: selected, handle: handle[0] };
            // The selected annotation can be moved from within, over all others
            if (this._hit(selected, place, slop)) return { annotation: selected, part: 'edge' };
        }
        let inside = null;
        for (const annotation of [...this.annotations].reverse()) {
            const part = this._hit(annotation, place, slop);
            if (part === 'edge') return { annotation, part };
            if (part) inside ??= { annotation, part };
        }
        return inside;
    }

    // ------------------------------------------------------------------
    //  Pointer and keyboard
    // ------------------------------------------------------------------

    _listen() {
        const { signal } = this._events;
        // On the window and capturing, to be asked before the map
        const on = (type, handler) => window.addEventListener(type, handler.bind(this), { capture: true, signal });
        on('pointerdown', this._pointerDown);
        on('pointermove', this._pointerMove);
        on('pointerup', this._pointerUp);
        on('pointercancel', this._pointerCancel);
        on('keydown', this._keyDown);
    }

    _pointerDown(event) {
        if (event.target !== this.datamap.deckgl.canvas || !event.isPrimary || event.button !== 0) return;
        if (this.datamap.isInputTaken(this.containerId)) return;
        if (this.editor) {
            // A click elsewhere is the end of writing, and nothing else
            this.editor.close(true);
            event.stopImmediatePropagation();
            return;
        }
        const place = this._eventPosition(event);
        const gesture = { pointerId: event.pointerId, from: place, last: place, moved: false };
        const found = this.tool ? null : this._find(place, event.pointerType === 'touch');

        if (this.tool) {
            gesture.kind = 'draw';
            if (this.tool !== 'text') gesture.origin = this._snap(place);
        } else if (found && (found.handle || found.part === 'edge')) {
            const { annotation, handle } = found;
            const { lastTap } = this;
            Object.assign(gesture, {
                kind: handle ? 'resize' : 'move', handle,
                before: structuredClone(this.annotations),
                original: structuredClone(annotation),
                isDouble: lastTap?.id === annotation.id && event.timeStamp - lastTap.time < 400,
            });
            this.selectAnnotation(annotation.id);
        } else {
            // It may be a click, on nothing or inside a shape; else the map is panned
            this.gesture = { ...gesture, kind: 'tap', inside: found?.annotation };
            return;
        }
        this.gesture = gesture;
        event.stopImmediatePropagation();
        try { event.target.setPointerCapture(event.pointerId); } catch { /* not a real pointer */ }
    }

    _pointerMove(event) {
        const { gesture } = this;
        const place = this._eventPosition(event);
        if (!gesture) {
            if (event.pointerType !== 'touch' && !event.buttons) this._showCursor(event, place);
            return;
        }
        if (event.pointerId !== gesture.pointerId) return;
        const distance = Math.hypot(place[0] - gesture.from[0], place[1] - gesture.from[1]);
        if (distance > 4) gesture.moved = true;
        if (gesture.kind === 'tap') return;
        event.stopImmediatePropagation();
        if (!gesture.moved) return;
        if (gesture.kind === 'draw') this._draw(gesture, place);
        else if (gesture.kind === 'move') this._move(gesture, place);
        else this._resize(gesture, place);
        this.redraw();
    }

    _pointerUp(event) {
        const { gesture } = this;
        if (!gesture || event.pointerId !== gesture.pointerId) return;
        const { kind, moved } = gesture;
        this.gesture = null;
        if (kind === 'tap') {
            if (!moved) this._tap(gesture);
            return;
        }
        event.stopImmediatePropagation();
        this.snapped = null;

        if (kind === 'draw') {
            const { draft, tool } = this;
            this.draft = null;
            if (tool === 'text') {
                if (!moved) this._write(gesture.from);
            } else if (draft) {
                this.selectTool(null);
                this.change(() => this.annotations.push(draft));
                this.selectAnnotation(draft.id);
            }
        } else if (moved) {
            this.selected.modified = Date.now();
            this._commit(gesture.before);
        } else if (gesture.isDouble && this.selected.type === 'text') {
            this._write(null, this.selected);
        } else {
            this.lastTap = { id: this.selectedId, time: event.timeStamp };
        }
        this.redraw();
    }

    _pointerCancel(event) {
        if (event.pointerId !== this.gesture?.pointerId) return;
        this._cancel();
        this._update();
    }

    /** A click inside a shape selects it, unless there is a point to click on. */
    _tap({ inside, from: [x, y] }) {
        if (inside) {
            const { deckgl } = this.datamap;
            const picked = deckgl.pickObject({ x, y, radius: deckgl.props.pickingRadius || 0 });
            if (picked?.index >= 0) return;
        }
        if (inside || this.selectedId) this.selectAnnotation(inside?.id ?? null);
    }

    _showCursor(event, place) {
        if (this.tool) return;
        const found = event.target === this.datamap.deckgl.canvas
            && !this.datamap.isInputTaken(this.containerId) && this._find(place);
        let cursor = null;
        if (found?.handle) cursor = this.selected.type === 'arrow' ? 'crosshair' : 'nwse-resize';
        else if (found?.part === 'edge') cursor = 'move';
        if (cursor === (this._cursor ?? null)) return;
        this._cursor = cursor;
        this.datamap.setInputMode(this.containerId, cursor && { cursor, pan: true });
    }

    _draw({ origin }, place) {
        const { tool } = this;
        if (tool === 'text') return;
        const to = tool === 'circle' ? this._toData(place) : this._snap(place);
        const id = this.draft?.id ?? this._newId();
        if (tool === 'arrow') this.draft = this._new(tool, { id, start: origin, end: to });
        if (tool === 'rectangle') this.draft = this._new(tool, { id, topLeft: origin, bottomRight: to });
        if (tool === 'circle') this.draft = this._new(tool, { id, center: origin, radius: this._radius(origin, place) });
    }

    _radius(center, [px, py]) {
        const [x, y] = this._toScreen(center);
        return Math.max(1, Math.hypot(px - x, py - y)) / this._pixelsPerUnit(center);
    }

    _move({ from, original }, place) {
        const { points } = AnnotationWidget.TYPES[original.type];
        const [dx, dy] = [place[0] - from[0], place[1] - from[1]];
        const { selected } = this;
        for (const name of points) {
            const [x, y] = this._toScreen(original[name]);
            // With two points, snapping each would change the shape
            const moved = [x + dx, y + dy];
            selected[name] = points.length === 1 ? this._snap(moved) : this._toData(moved);
        }
    }

    _resize({ handle, original }, place) {
        const { selected } = this;
        if (handle === 'radius') {
            selected.radius = this._radius(original.center, place);
        } else if (handle === 'size') {
            const { x, y, w, h, scale } = this._textBox(original);
            const [cx, cy] = original.align === 'center' ? [x + w / 2, y + h / 2] : [x, y];
            const grown = Math.hypot(Math.max(1, place[0] - cx), Math.max(1, place[1] - cy))
                / Math.hypot(x + w + original.padding - cx, y + h + original.padding - cy);
            const size = Math.max(6, Math.min(original.size * scale * grown, 200)) / scale;
            selected.size = Math.round(size * 10) / 10;
        } else if (Array.isArray(handle)) {
            // A corner: x from one point and y from the other
            const to = this._snap(place);
            selected[handle[0]].x = to.x;
            selected[handle[1]].y = to.y;
        } else {
            selected[handle] = this._snap(place);
        }
    }

    _keyDown(event) {
        if (AnnotationWidget.current !== this) return;
        if (event.target.closest?.('input:not([type="range"]), textarea, select, [contenteditable]')) return;
        const key = event.key.toLowerCase();
        const command = event.metaKey || event.ctrlKey;
        let action = null;
        if (key === 'escape') {
            if (this.gesture?.before || this.draft) action = () => { this._cancel(); this._update(); };
            else if (this.tool) action = () => this.selectTool(null);
            else if (this.selectedId) action = () => this.selectAnnotation(null);
        } else if (command && key === 'z') {
            if (event.shiftKey ? this.redoStack.length : this.undoStack.length) {
                action = () => (event.shiftKey ? this.redo() : this.undo());
            }
        } else if (command && key === 'y') {
            if (this.redoStack.length) action = () => this.redo();
        } else if ((key === 'delete' || key === 'backspace') && this.selectedId && !this.gesture) {
            action = () => this.deleteAnnotation(this.selectedId);
        }
        if (!action) return;
        event.preventDefault();
        event.stopImmediatePropagation();
        action();
    }

    // ------------------------------------------------------------------
    //  Writing text
    // ------------------------------------------------------------------

    /**
     * Open a text field on the map.
     * @param {Array|null} place  Where a new text is to be.
     * @param {Object} existing  The text to edit instead.
     */
    _write(place, existing = null) {
        const annotation = existing ?? this._new('text', {
            position: this._snap(place), text: '', createdAtZoom: this.datamap.getViewState().zoom,
        });
        this.snapped = null;
        const field = document.createElement('textarea');
        field.className = 'annotation-text-input';
        field.rows = 1;
        field.value = annotation.text;
        field.setAttribute('aria-label', 'Text of the annotation');
        field.style.color = annotation.color;

        const position = () => {
            const box = this._textBox({ ...annotation, text: field.value || ' ' });
            const { left, top } = this.canvas.getBoundingClientRect();
            field.style.font = box.font;
            field.style.lineHeight = '1.2';
            field.style.width = `${Math.max(box.w + box.size, 6 * box.size)}px`;
            field.style.height = `${box.h}px`;
            field.style.left = `${left + box.x - 5}px`;  // its border and padding
            field.style.top = `${top + box.y - 3}px`;
        };
        // Removing the field makes it lose the focus, so this can be called again
        let isOpen = true;
        const close = (save) => {
            if (!isOpen) return;
            isOpen = false;
            this.editor = null;
            field.remove();
            const text = field.value.trim();
            if (!existing) this.selectTool(null);
            if (!save || (!text && !existing)) { this._update(); return; }
            this.change(() => {
                if (!text) this.annotations = this.annotations.filter((a) => a.id !== annotation.id);
                else if (!existing) this.annotations.push({ ...annotation, text });
                else if (text !== existing.text) Object.assign(existing, { text, modified: Date.now() });
            });
            if (text) this.selectAnnotation(annotation.id);
        };
        field.addEventListener('input', position);
        field.addEventListener('blur', () => close(true));
        field.addEventListener('keydown', (event) => {
            event.stopPropagation();
            if (event.isComposing) return;
            if (event.key === 'Escape') close(false);
            if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); close(true); }
        });
        this.editor = { id: annotation.id, close, position };
        document.body.append(field);
        position();
        field.focus({ preventScroll: true });
        field.select();
        this.redraw();
    }

    // ------------------------------------------------------------------
    //  Drawing
    // ------------------------------------------------------------------

    _createCanvas() {
        this.canvas = document.createElement('canvas');
        this.canvas.className = 'annotation-overlay-canvas';
        this.datamap.container.append(this.canvas);
        this.ctx = this.canvas.getContext('2d');
        this._resizeObserver = new ResizeObserver(() => this.redraw());
        this._resizeObserver.observe(this.datamap.container);
    }

    /** Draw everything, in the next frame. */
    redraw() {
        this._frame ??= requestAnimationFrame(() => {
            this._frame = null;
            this._paint();
        });
    }

    _paint() {
        const { ctx, canvas, datamap } = this;
        const { clientWidth, clientHeight } = datamap.container;
        const ratio = window.devicePixelRatio || 1;
        const [width, height] = [Math.round(clientWidth * ratio), Math.round(clientHeight * ratio)];
        if (canvas.width !== width || canvas.height !== height) {
            Object.assign(canvas, { width, height });
            Object.assign(canvas.style, { width: `${clientWidth}px`, height: `${clientHeight}px` });
        }
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        ctx.clearRect(0, 0, clientWidth, clientHeight);
        if (!datamap.getViewport()) return;

        for (const a of this.annotations) {
            if (a.id !== this.editor?.id) this._paintAnnotation(a);
        }
        if (this.draft) this._paintAnnotation(this.draft);
        this.editor?.position();

        const accent = getComputedStyle(this.container).getPropertyValue('--dmp-accent-color');
        if (this.selected && !this.editor) this._paintSelection(this.selected, accent);
        if (this.snapped) {
            ctx.beginPath();
            ctx.arc(...this._toScreen(this.snapped), 7, 0, 2 * Math.PI);
            ctx.strokeStyle = accent;
            ctx.lineWidth = 2;
            ctx.stroke();
        }
    }

    _paintAnnotation(a) {
        const { ctx } = this;
        ctx.save();
        if (a.type === 'text') {
            const { x, y, w, h, size, font, lines } = this._textBox(a);
            if (a.backgroundColor) {
                ctx.fillStyle = a.backgroundColor;
                ctx.fillRect(x - a.padding, y - a.padding, w + 2 * a.padding, h + 2 * a.padding);
            }
            ctx.font = font;
            ctx.fillStyle = a.color;
            ctx.textBaseline = 'middle';
            ctx.textAlign = a.align === 'center' ? 'center' : 'left';
            const textX = a.align === 'center' ? x + w / 2 : x;
            lines.forEach((line, i) => ctx.fillText(line, textX, y + size * 1.2 * (i + 0.5)));
        } else if (a.type === 'arrow') {
            this._paintArrow(a);
        } else {
            ctx.beginPath();
            if (a.type === 'circle') {
                ctx.arc(...this._toScreen(a.center), a.radius * this._pixelsPerUnit(a.center), 0, 2 * Math.PI);
            } else {
                const [x1, y1] = this._toScreen(a.topLeft);
                const [x2, y2] = this._toScreen(a.bottomRight);
                ctx.rect(Math.min(x1, x2), Math.min(y1, y2), Math.abs(x2 - x1), Math.abs(y2 - y1));
            }
            ctx.globalAlpha = a.fillOpacity;
            ctx.fillStyle = a.fillColor;
            ctx.fill();
            ctx.globalAlpha = 1;
            if (a.strokeWidth > 0) {
                ctx.strokeStyle = a.strokeColor;
                ctx.lineWidth = a.strokeWidth;
                ctx.stroke();
            }
        }
        ctx.restore();
    }

    _paintArrow(a) {
        const { ctx } = this;
        const [x1, y1] = this._toScreen(a.start);
        const [x2, y2] = this._toScreen(a.end);
        const angle = Math.atan2(y2 - y1, x2 - x1);
        const head = Math.max(a.arrowheadSize, 3 * a.width);
        const at = (distance, turn) => [
            x2 - distance * Math.cos(angle + turn), y2 - distance * Math.sin(angle + turn),
        ];
        ctx.strokeStyle = a.color;
        ctx.fillStyle = a.color;
        ctx.lineWidth = a.width;
        ctx.lineCap = 'round';
        // The line ends within the head, so that the tip is sharp
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(...at(Math.min(head * 0.7, Math.hypot(x2 - x1, y2 - y1)), 0));
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(x2, y2);
        ctx.lineTo(...at(head, Math.PI / 7));
        ctx.lineTo(...at(head, -Math.PI / 7));
        ctx.closePath();
        ctx.fill();
    }

    _paintSelection(a, accent) {
        const { ctx } = this;
        ctx.save();
        ctx.strokeStyle = accent;
        ctx.lineWidth = 1;
        if (a.type === 'text') {
            const { x, y, w, h } = this._textBox(a);
            ctx.strokeRect(x - a.padding, y - a.padding, w + 2 * a.padding, h + 2 * a.padding);
        }
        ctx.fillStyle = getComputedStyle(this.container).getPropertyValue('--dmp-panel-background-opaque') || accent;
        ctx.lineWidth = 1.5;
        for (const [, x, y] of this._handles(a)) {
            ctx.beginPath();
            ctx.arc(x, y, 4.5, 0, 2 * Math.PI);
            ctx.fill();
            ctx.stroke();
        }
        ctx.restore();
    }
}
