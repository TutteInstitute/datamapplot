/**
 * Selects the points whose metadata pass a filter for each of several fields.
 *
 * Numbers and dates have a slider with two handles, categories a list to tick,
 * and text a search box. A field without a filter lets all points pass.
 */
class FilterWidget {
    /**
     * @param {HTMLElement} container
     * @param {Object} options
     * @param {string} options.key  The key of the selection.
     * @param {string} options.title
     * @param {Array<Object>} options.fields  From Python; see FilterWidget.prepare.
     * @param {Object} options.initial  Filters by field name, as in getState.
     * @param {boolean} options.showCounts
     */
    constructor(container, { key, title, fields, initial, showCounts }, datamap) {
        this.container = container;
        this.key = key;
        this.showCounts = showCounts;
        this.datamap = datamap;
        this.controls = fields.map((field) => this._createControl(field));
        this._render(title);
        this._show(initial);

        // Points cannot be selected before all data is there
        this.isReady = false;
        this.isApplied = false;
        datamap.loaded.then(() => {
            this.isReady = true;
            if (this.controls.some((control) => control.filter !== null)) this._apply();
        });
        // Cleared elsewhere, e.g. by Selection Control
        datamap.onSelectionChange(this.key, () => {
            if (!this.isApplied || datamap.dataSelectionManager.hasItem(this.key)) return;
            this.isApplied = false;
            this._show({});
            this._updateCounts();
        });
    }

    // ------------------------------------------------------------------
    //  State
    // ------------------------------------------------------------------

    /**
     * The filters by field name: a list of categories (null: missing), [from, to]
     * with null for an open end, or a text to find.
     */
    getState() {
        return {
            filters: Object.fromEntries(this.controls
                .filter((control) => control.filter !== null)
                .map((control) => [control.field.name, structuredClone(control.filter)])),
        };
    }

    setState({ filters = {} } = {}) {
        this._show(filters);
        if (this.isReady) this._apply();
    }

    /** Set all controls; those without a (valid) filter let everything pass. */
    _show(filters) {
        for (const control of this.controls) {
            const { name } = control.field;
            this._setFilter(control, control.read(Object.hasOwn(filters, name) ? filters[name] : null));
            control.show();
        }
    }

    _setFilter(control, filter) {
        control.filter = filter;
        control.excluded = undefined;
    }

    // ------------------------------------------------------------------
    //  Filtering
    // ------------------------------------------------------------------

    /** Which points the filter of a control leaves out (1), or null without one. */
    _excluded(control) {
        if (control.excluded === undefined) {
            control.excluded = control.filter === null ? null : control.exclude(control.filter);
        }
        return control.excluded;
    }

    /** Select what passes all filters. It replaces the previous result in any selection mode. */
    _apply() {
        const active = this.controls.map((control) => this._excluded(control)).filter(Boolean);
        if (active.length === 0) {
            const wasApplied = this.isApplied;
            this.isApplied = false;
            if (wasApplied) this.datamap.removeSelection(this.key);
        } else {
            const points = [];
            for (let i = 0; i < active[0].length; i++) {
                if (active.every((excluded) => !excluded[i])) points.push(i);
            }
            this.isApplied = true;
            this.nPassed = points.length;
            this.datamap.addSelection(points, this.key, { mode: 'replace' });
        }
        this._updateCounts();
    }

    _changed(control, filter) {
        this._setFilter(control, filter);
        if (this.isReady) this._apply();
    }

    /** The number of points that pass, and of each category, given the other filters. */
    _updateCounts() {
        this.clearButton.disabled = this.controls.every((control) => control.filter === null);
        this.status.hidden = !this.isApplied;
        if (this.isApplied) {
            const total = this.datamap.pointData.x.length;
            this.status.textContent = `${this.nPassed.toLocaleString()} of ${total.toLocaleString()} points`;
        }
        if (!this.showCounts || !this.isReady) return;
        for (const control of this.controls) {
            if (!control.showCounts) continue;
            const others = this.controls
                .filter((other) => other !== control)
                .map((other) => this._excluded(other))
                .filter(Boolean);
            const counts = new Array(control.field.values.length).fill(0);
            control.codes().forEach((code, i) => {
                if (code >= 0 && others.every((excluded) => !excluded[i])) counts[code]++;
            });
            control.showCounts(counts);
        }
    }

    // ------------------------------------------------------------------
    //  Controls
    // ------------------------------------------------------------------

    _render(title) {
        const heading = document.createElement('div');
        heading.className = 'dmp-heading';
        const name = document.createElement('span');
        name.textContent = title;
        this.clearButton = document.createElement('button');
        this.clearButton.className = 'dmp-button';
        this.clearButton.textContent = 'Clear';
        this.clearButton.title = 'Remove all filters';
        this.clearButton.disabled = true;
        this.clearButton.addEventListener('click', () => this.setState({}));
        heading.append(name, this.clearButton);
        this.status = document.createElement('div');
        this.status.className = 'dmp-empty filter-status';
        this.status.setAttribute('role', 'status');
        this.status.hidden = true;
        this.container.append(heading, ...this.controls.map((control) => control.element), this.status);
    }

    /**
     * A control has an element, and methods to read a filter from a state (null if
     * it is not valid), show its filter, and find the points that it excludes.
     */
    _createControl(field) {
        const element = document.createElement('div');
        element.className = 'dmp-section';
        element.dataset.field = field.name;
        element.setAttribute('role', 'group');
        element.setAttribute('aria-label', field.label);
        const label = document.createElement('div');
        label.className = 'dmp-label filter-label';
        const name = document.createElement('span');
        name.textContent = field.label;
        label.append(name);
        element.append(label);
        const control = { field, element, label, filter: null };
        const create = { number: '_createRange', date: '_createRange', category: '_createList', text: '_createText' };
        this[create[field.kind]](control);
        return control;
    }

    /** The value of each point: from Python if it had to be converted, or the metadata. */
    _values(field) {
        return field.point_values ?? this.datamap.metaData[field.name];
    }

    _createList(control) {
        const { field, element } = control;
        const list = document.createElement('div');
        list.className = 'dmp-list dmp-scroll filter-list';
        const keyOf = (value) => (value === null || value === undefined ? null : String(value));
        const codeOf = new Map(field.values.map((value, code) => [keyOf(value), code]));
        const rows = field.values.map((value, code) => {
            const row = document.createElement('label');
            row.className = 'dmp-row';
            const box = document.createElement('input');
            box.type = 'checkbox';
            const text = document.createElement('span');
            text.className = 'dmp-grow';
            text.textContent = value === null ? '(missing)' : handlerTools.formatValue(value, field);
            text.title = text.textContent;
            text.classList.toggle('dmp-muted', value === null);
            const count = document.createElement('span');
            count.className = 'dmp-muted filter-count';
            count.hidden = !this.showCounts;
            count.textContent = field.counts[code].toLocaleString();
            row.append(box, text, count);
            return { row, box, count };
        });
        list.append(...rows.map(({ row }) => row));
        element.append(list);
        list.addEventListener('change', () => {
            const values = field.values.filter((_, code) => rows[code].box.checked);
            this._changed(control, values.length > 0 ? values : null);
        });

        let codes = null;
        control.codes = () => {
            codes ??= Int32Array.from(this._values(field), (value) => codeOf.get(keyOf(value)) ?? -1);
            return codes;
        };
        control.read = (filter) => {
            if (!Array.isArray(filter)) return null;
            const given = new Set(filter.map(keyOf));
            const values = field.values.filter((value) => given.has(keyOf(value)));
            return values.length > 0 ? values : null;
        };
        control.show = () => {
            const ticked = new Set((control.filter ?? []).map(keyOf));
            rows.forEach(({ box }, code) => { box.checked = ticked.has(keyOf(field.values[code])); });
        };
        control.exclude = (filter) => {
            const passing = new Set(filter.map((value) => codeOf.get(keyOf(value))));
            return Uint8Array.from(control.codes(), (code) => !passing.has(code));
        };
        control.showCounts = (counts) => rows.forEach(({ row, count }, code) => {
            count.textContent = counts[code].toLocaleString();
            row.classList.toggle('filter-none', counts[code] === 0);
        });
    }

    _createText(control) {
        const { field, element } = control;
        const box = document.createElement('div');
        box.className = 'dmp-search';
        const input = document.createElement('input');
        input.type = 'search';
        input.autocomplete = 'off';
        input.placeholder = 'Contains\u2026';
        input.setAttribute('aria-label', field.label);
        box.append(input);
        element.append(box);
        let timer;
        input.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => this._changed(control, input.value || null), 250);
        });

        control.read = (filter) => (typeof filter === 'string' && filter ? filter : null);
        control.show = () => {
            clearTimeout(timer);
            input.value = control.filter ?? '';
        };
        control.exclude = (filter) => {
            const excluded = new Uint8Array(this.datamap.metaData[field.name].length).fill(1);
            for (const i of this.datamap.findPoints(filter, { fields: [field.name] })) excluded[i] = 0;
            return excluded;
        };
    }

    /**
     * A slider in steps. The filter keeps numbers, or ISO dates; they need not be
     * on a step when they come from Python.
     */
    _createRange(control) {
        const { field, element, label } = control;
        if (field.min === null) {
            const message = document.createElement('div');
            message.className = 'dmp-empty';
            message.textContent = 'No values';
            element.append(message);
            Object.assign(control, { read: () => null, show: () => { } });
            return;
        }
        const isDate = field.kind === 'date';
        const day = 86400000;
        // Dates have no time zone, so they count as UTC here, where all days are as long
        const toNumber = (value) => (isDate ? Date.parse(value.includes('T') ? `${value}Z` : value) : value);
        const at = (step) => {
            const value = field.min + step * field.step;
            if (!isDate) return Number(value.toFixed(field.decimals));
            return new Date(value).toISOString().slice(0, field.step % day === 0 ? 10 : 19);
        };
        // A day as the end of a range includes all of that day
        const endOf = (value) => toNumber(value) + (isDate && !value.includes('T') ? day - 1 : 0);
        const format = (value) => {
            if (field.format) return handlerTools.formatValue(value, field);
            if (isDate) return value.replace('T', ' ').replace(/:00$/, '');
            // Numbers of four digits may be years: 2015, but 12,000
            return value.toLocaleString(undefined, {
                useGrouping: Math.abs(value) >= 10000,
                maximumFractionDigits: Math.min(Math.max(field.decimals, 3), 20),
            });
        };

        const shown = document.createElement('span');
        shown.className = 'filter-values';
        label.append(shown);
        const slider = document.createElement('div');
        slider.className = 'filter-range';
        const [low, high] = ['from', 'to'].map((end) => {
            const input = document.createElement('input');
            input.type = 'range';
            input.min = 0;
            input.max = field.n_steps;
            input.disabled = field.n_steps === 0;
            input.setAttribute('aria-label', `${field.label}: ${end}`);
            slider.append(input);
            return input;
        });
        element.append(slider);

        control.show = () => {
            const [from, to] = control.filter ?? [null, null];
            const stepOf = (value) => Math.round((toNumber(value) - field.min) / field.step);
            low.value = from === null ? 0 : stepOf(from);
            high.value = to === null ? field.n_steps : stepOf(to);
            showValues();
        };
        const showValues = () => {
            const values = [control.filter?.[0] ?? at(0), control.filter?.[1] ?? at(field.n_steps)].map(format);
            shown.textContent = values[0] === values[1] ? values[0] : `${values[0]} \u2013 ${values[1]}`;
            low.setAttribute('aria-valuetext', values[0]);
            high.setAttribute('aria-valuetext', values[1]);
            const percent = (input) => `${field.n_steps ? 100 * input.value / field.n_steps : 0}%`;
            slider.style.setProperty('--filter-from', percent(low));
            slider.style.setProperty('--filter-to', field.n_steps ? percent(high) : '100%');
            // Both handles may be at the right end; then the left one has to be on top
            low.style.zIndex = Number(low.value) > field.n_steps / 2 ? 1 : '';
        };
        let frame = null;
        slider.addEventListener('input', ({ target }) => {
            // A handle stops at the other one
            if (target === low) low.value = Math.min(low.value, high.value);
            else high.value = Math.max(low.value, high.value);
            const [from, to] = control.filter ?? [null, null];
            const filter = [
                target !== low ? from : Number(low.value) === 0 ? null : at(Number(low.value)),
                target !== high ? to : Number(high.value) === field.n_steps ? null : at(Number(high.value)),
            ];
            this._setFilter(control, filter.every((value) => value === null) ? null : filter);
            showValues();
            frame ??= requestAnimationFrame(() => {
                frame = null;
                if (this.isReady) this._apply();
            });
        });

        let numbers = null;
        control.exclude = ([from, to]) => {
            numbers ??= Float64Array.from(this._values(field), (value) => (
                value === null ? NaN : field.point_values ? value : toNumber(value)
            ));
            const min = from === null ? -Infinity : toNumber(from);
            const max = to === null ? Infinity : endOf(to);
            return Uint8Array.from(numbers, (value) => !(value >= min && value <= max));
        };
        control.read = (filter) => {
            if (!Array.isArray(filter) || filter.length !== 2) return null;
            const isValid = (value) => value === null || (
                typeof value === (isDate ? 'string' : 'number') && Number.isFinite(toNumber(value))
            );
            return filter.every(isValid) && filter.some((value) => value !== null) ? [...filter] : null;
        };
    }
}
