/** Dates from Python have no time zone; browsers take those without a time as UTC. */
const parseLegendDate = text => new Date(text.includes('T') ? text : `${text}T00:00:00`);

class Colorbar {
    constructor(container, options = {}) {
        this.container = container;
        this.options = {
            width: options.width || 40,
            height: options.height || 300,
            min: options.min ?? 0,
            max: options.max ?? 100,
            numTicks: options.numTicks || 5,
            colormap: options.colormap || ['blue', 'red'],
            label: options.label || '',
            dateFormat: options.dateFormat || 'short',
            integerData: options.integerData,
            format: options.format || null,
            // Called with the start and end of the selected values, or null
            onSelectRange: options.onSelectRange || null
        };

        this.isDateScale = this.options.min instanceof Date ||
            typeof this.options.min === 'string' && !isNaN(Date.parse(this.options.min));

        if (this.isDateScale) {
            this.options.min = this.ensureDate(this.options.min);
            this.options.max = this.ensureDate(this.options.max);
            this.analyzeDateTimeRange();
        } else {
            // Analyze numeric data range
            this.analyzeNumericRange();
        }

        this.render();
    }

    analyzeDateTimeRange() {
        const { min, max } = this.options;
        const rangeMs = max.getTime() - min.getTime();
        const rangeHours = rangeMs / (1000 * 60 * 60);
        const rangeDays = rangeHours / 24;
        const rangeMonths = rangeDays / 30.44; // Average month length
        const rangeYears = rangeMonths / 12;

        // Determine the appropriate format based on the range
        if (rangeYears >= 2) {
            this.dateTimeFormat = { year: 'numeric', month: 'short' };
        } else if (rangeMonths >= 2) {
            this.dateTimeFormat = { month: 'short', day: 'numeric' };
        } else if (rangeDays >= 2) {
            this.dateTimeFormat = { month: 'short', day: 'numeric', hour: '2-digit' };
        } else if (rangeHours >= 2) {
            this.dateTimeFormat = { hour: '2-digit', minute: '2-digit' };
        } else {
            this.dateTimeFormat = { hour: '2-digit', minute: '2-digit', second: '2-digit' };
        }
    }

    analyzeNumericRange() {
        const { min, max } = this.options;
        // Prefer the flag computed in Python from all values: whole-number
        // floats like 0.0 and 1.0 look like integers in JavaScript.
        if (typeof this.options.integerData === 'boolean') {
            this.isIntegerData = this.options.integerData;
        } else {
            this.isIntegerData = Number.isInteger(min) && Number.isInteger(max);
        }

        // Determine the scale of the data
        const maxAbs = Math.max(Math.abs(min), Math.abs(max));
        const minAbs = Math.min(Math.abs(min), Math.abs(max));

        // Check if we need scientific notation
        this.useScientific = maxAbs >= 1e5 || (minAbs > 0 && minAbs <= 1e-4);

        // Determine decimal places for floating point numbers
        if (!this.isIntegerData && !this.useScientific) {
            const range = max - min;
            if (range < 1) {
                this.decimals = 3;
            } else if (range < 10) {
                this.decimals = 2;
            } else {
                this.decimals = 1;
            }
        }
    }

    ensureDate(value) {
        if (value instanceof Date) return value;
        return new Date(value);
    }

    formatNumber(value) {
        if (this.isIntegerData) {
            return Math.round(value).toString();
        }

        if (this.useScientific) {
            return value.toExponential(2);
        }

        if (Number.isInteger(value)) {
            return value.toString();
        }

        return value.toFixed(this.decimals);
    }

    formatValue(value) {
        const { format } = this.options;
        if (format) return this.isDateScale ? d3.timeFormat(format)(value) : d3.format(format)(value);
        if (this.isDateScale) {
            const date = value instanceof Date ? value : new Date(value);
            if (this.options.dateFormat) {
                // Use specified format if provided
                return date.toLocaleDateString(undefined, this.options.dateFormat);
            } else {
                // Use auto-detected format
                return date.toLocaleString(undefined, this.dateTimeFormat);
            }
        }

        return this.formatNumber(value);
    }

    createColorScale() {
        const { colormap } = this.options;
        if (colormap.length === 0) return 'none';
        if (colormap.length === 1) return colormap[0];

        return `linear-gradient(to top, ${colormap.join(', ')})`;
    }

    generateTicks() {
        const { min, max, numTicks } = this.options;
        const ticks = [];

        for (let i = numTicks - 1; i >= 0; i--) {
            let value;
            if (this.isDateScale) {
                const minTime = min.getTime();
                const maxTime = max.getTime();
                const timeRange = maxTime - minTime;
                value = new Date(minTime + (i / (numTicks - 1)) * timeRange);
            } else {
                value = min + (i / (numTicks - 1)) * (max - min);
            }

            const position = 100 - (i / (numTicks - 1) * 100);
            ticks.push({
                value: value,
                formattedValue: this.formatValue(value),
                position
            });
        }
        return ticks;
    }

    render() {
        // Create container
        const wrapper = document.createElement('div');
        wrapper.className = 'colorbar-container';

        // Create colorbar
        const colorbar = document.createElement('div');
        colorbar.className = 'colorbar';
        colorbar.style.background = this.createColorScale();

        // Create tick container
        const tickContainer = document.createElement('div');
        tickContainer.className = 'colorbar-tick-container';

        // Add ticks
        const ticks = this.generateTicks();
        ticks.forEach(tick => {
            const tickElement = document.createElement('div');
            tickElement.className = 'colorbar-tick';
            tickElement.style.top = `${tick.position}%`;

            const tickLine = document.createElement('div');
            tickLine.className = 'colorbar-tick-line';

            const tickLabel = document.createElement('div');
            tickLabel.className = 'colorbar-tick-label';
            tickLabel.textContent = tick.formattedValue;

            tickElement.appendChild(tickLine);
            tickElement.appendChild(tickLabel);
            tickContainer.appendChild(tickElement);
        });

        // Add label if provided
        if (this.options.label) {
            const label = document.createElement('div');
            label.style.writingMode = 'vertical-rl';
            label.style.transform = 'rotate(180deg)';
            label.style.marginRight = '8px';
            label.textContent = this.options.label;
            wrapper.appendChild(label);
        }

        wrapper.appendChild(colorbar);
        wrapper.appendChild(tickContainer);
        this.container.appendChild(wrapper);
        if (this.options.onSelectRange) this.setupRange(colorbar);
    }

    /** Let the reader select values by dragging along the colorbar. */
    setupRange(colorbar) {
        colorbar.classList.add('selectable');
        colorbar.title = 'Drag to select a range, click to clear';
        this.rangeBox = document.createElement('div');
        this.rangeBox.className = 'colorbar-range';
        this.rangeBox.hidden = true;
        colorbar.appendChild(this.rangeBox);
        this.rangeText = document.createElement('div');
        this.rangeText.className = 'dmp-empty colorbar-range-text';
        this.rangeText.textContent = 'All values';
        this.container.appendChild(this.rangeText);

        // 0 at the minimum, 1 at the maximum
        const getPosition = event => {
            const { top, height } = colorbar.getBoundingClientRect();
            return Math.max(0, Math.min(1, 1 - (event.clientY - top) / height));
        };
        let start = null;
        colorbar.addEventListener('pointerdown', event => {
            event.preventDefault();
            event.stopPropagation();
            colorbar.setPointerCapture(event.pointerId);
            start = getPosition(event);
            this.isDragged = false;
        });
        colorbar.addEventListener('pointermove', event => {
            if (start === null) return;
            const ends = [start, getPosition(event)].sort((a, b) => a - b);
            if (ends[1] - ends[0] > 0.02) this.showRange(ends.map(end => this.min + end * (this.max - this.min)));
        });
        const finish = () => {
            if (start === null) return;
            start = null;
            // A click, without a drag, clears the range
            if (!this.isDragged) this.showRange(null);
            this.options.onSelectRange(this.range);
        };
        colorbar.addEventListener('pointerup', finish);
        colorbar.addEventListener('pointercancel', finish);
    }

    get min() { return Number(this.options.min); }
    get max() { return Number(this.options.max); }

    /** Mark a range of values (dates as milliseconds), or none. */
    showRange(range) {
        if (!this.rangeBox) return;
        this.range = range;
        this.isDragged = range !== null;
        this.rangeBox.hidden = range === null;
        this.rangeText.textContent = range === null
            ? 'All values'
            : range.map(end => this.formatValue(this.isDateScale ? new Date(end) : end)).join(' – ');
        if (range === null) return;
        const [bottom, top] = range.map(end => 100 * (end - this.min) / (this.max - this.min));
        this.rangeBox.style.bottom = `${bottom}%`;
        this.rangeBox.style.height = `${top - bottom}%`;
    }
}

function convertRGBtoObj(colorString) {
    const rgbKeys = ['r', 'g', 'b', 'a'];
    let rgbObj = {};
    let color = colorString.replace(/^rgba?\(|\s+|\)$/g, '').split(',');

    for (let i in rgbKeys)
        rgbObj[rgbKeys[i]] = parseInt(color[i]) || 0;

    return rgbObj;
}

class ColorLegend {
    constructor(container, datamap, colorData, colorField, options = {}) {
        this.container = container;
        this.options = {
            width: options.width || 400,
            colormap: options.colormap || { "High": "blue", "Low": "red" },
            // Codes in the color data are positions in this list, if given
            categories: options.categories || null,
            label: options.label || '',
            counts: options.counts || {},
            showCounts: options.showCounts || false,
            sortBy: options.sortBy || null,
            maxItems: options.maxItems || Infinity
        };
        this.datamap = datamap;
        this.colorData = colorData;
        this.colorField = colorField;
        this.selectedItems = new Set();
        this.legendItems = [];
        this.render();
    }

    render() {
        const { counts, showCounts, sortBy, maxItems } = this.options;
        const items = Object.entries(this.options.colormap);
        if (sortBy === 'count') items.sort(([a], [b]) => (counts[b] || 0) - (counts[a] || 0));
        if (sortBy === 'name') items.sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
        for (const [label, color] of items.slice(0, maxItems)) {
            const legendItem = document.createElement('div');
            legendItem.className = 'legend-item';
            legendItem.dataset.label = label;

            const colorBox = document.createElement('div');
            colorBox.className = 'color-swatch-box';
            colorBox.style.borderRadius = "2px";
            colorBox.style.backgroundColor = color;

            const labelElement = document.createElement('div');
            labelElement.className = 'legend-label';
            labelElement.textContent = label;

            legendItem.appendChild(colorBox);
            legendItem.appendChild(labelElement);
            if (showCounts) {
                const count = document.createElement('div');
                count.className = 'legend-label dmp-muted legend-count';
                count.textContent = (counts[label] || 0).toLocaleString();
                legendItem.appendChild(count);
            }
            this.container.appendChild(legendItem);
            this.legendItems.push(legendItem);
        }
        if (items.length > maxItems) {
            const rest = document.createElement('div');
            rest.className = 'dmp-empty legend-rest';
            rest.textContent = `and ${(items.length - maxItems).toLocaleString()} more`;
            this.container.appendChild(rest);
        }
        this.container.addEventListener('click', (event) => {
            const swatch = event.target.closest('.color-swatch-box');
            if (!swatch) return;
            const { label } = swatch.parentElement.dataset;
            const labels = new Set(this.selectedItems);
            if (!labels.delete(label)) labels.add(label);
            this.select([...labels]);
        });
    }

    /** Select the points of some categories. */
    select(labels) {
        this.show(labels);
        if (labels.length > 0) {
            const selectedIndices = labels.flatMap(label => this.getIndices(label));
            this.datamap.addSelection(selectedIndices, "legend", { mode: 'replace' });
        } else {
            this.datamap.removeSelection("legend");
        }
    }

    /** Mark categories as selected. */
    show(labels) {
        this.selectedItems = new Set(labels);
        this.legendItems.forEach((item) => {
            const isActive = labels.length === 0 || this.selectedItems.has(item.dataset.label);
            item.style.opacity = isActive ? 1 : 0.25;
        });
    }

    /** The points of a category. */
    getIndices(label) {
        const indices = [];
        const codes = this.colorData[`${this.colorField}_category`];
        if (codes && this.options.categories) {
            const code = this.options.categories.indexOf(label);
            codes.forEach((c, i) => { if (c === code) indices.push(i); });
            return indices;
        }
        // Without codes, each category has a color of its own
        const swatch = document.createElement('div');
        swatch.style.backgroundColor = this.options.colormap[label];
        const color = convertRGBtoObj(swatch.style.backgroundColor);
        const [r, g, b] = ['r', 'g', 'b'].map(c => this.colorData[`${this.colorField}_${c}`]);
        for (let i = 0; i < r.length; i++) {
            if (Math.abs(r[i] - color.r) <= 1 && Math.abs(g[i] - color.g) <= 1 && Math.abs(b[i] - color.b) <= 1) {
                indices.push(i);
            }
        }
        return indices;
    }
}

class ColormapSelectorTool {

    constructor(colorMaps, colorMapContainer, colorData, legendContainer, datamap, nColors = 5, idSuffix = '', legendOptions = {}) {
        this.colorMaps = colorMaps;
        this.colorMapContainer = colorMapContainer;
        this.colorData = colorData;
        this.datamap = datamap;
        this.nColors = nColors;
        this.legendOptions = legendOptions;
        // Without a legend widget, the legends are not shown anywhere
        this.legendContainer = legendContainer || document.createElement('div');

        for (const colorMap of this.colorMaps) {
            if (Object.hasOwn(colorMap, "nColors")) {
                this.nColors = Math.max(this.nColors, colorMap.nColors);
            }
        }

        // Handle color map item selection
        this.selectedColorMap = colorMaps[0];

        // Create a temporary div to measure option widths
        this.measureDiv = document.createElement("div");
        this.measureDiv.style.position = "absolute";
        this.measureDiv.style.visibility = "hidden";
        this.measureDiv.style.whiteSpace = "nowrap";
        document.body.appendChild(this.measureDiv);

        // Calculate the maximum width before creating the dropdown
        const maxWidth = this.calculateMaxWidth();

        // Create the required DOM elements
        this.colorMapDropdown = document.createElement("div");
        this.colorMapDropdown.className = "color-map-dropdown";
        this.colorMapDropdown.style.width = `${maxWidth}px`;

        const colorMapSelected = document.createElement("div");
        colorMapSelected.className = "color-map-selected";
        this.selectedColorSwatch = document.createElement("span");
        this.selectedColorSwatch.className = "color-swatch";
        this.selectedColorSwatch.id = `selectedColorSwatch${idSuffix}`;
        colorMapSelected.appendChild(this.selectedColorSwatch);

        this.selectedColorMapText = document.createElement("span");
        this.selectedColorMapText.className = "color-map-text";
        this.selectedColorMapText.id = `selectedColorMapText${idSuffix}`;
        colorMapSelected.appendChild(this.selectedColorMapText);

        const downArrow = document.createElement("span");
        downArrow.className = "dropdown-arrow dmp-chevron down";
        colorMapSelected.appendChild(downArrow);
        this.colorMapDropdown.appendChild(colorMapSelected);

        this.colorMapOptions = document.createElement("div");
        this.colorMapOptions.className = "color-map-options";
        this.colorMapOptions.id = `colorMapOptions${idSuffix}`;
        this.colorMapOptions.style.display = 'none';
        this.colorMapOptions.style.width = `${maxWidth}px`;

        this.colorMapDropdown.appendChild(this.colorMapOptions);
        this.colorMapContainer.appendChild(this.colorMapDropdown);
        this.colorMapContainer.style.width = `${maxWidth + 20}px`;

        // Attach event listeners
        this.colorMapDropdown.addEventListener('click', (e) => { this.colorMapOptions.style.display = this.colorMapOptions.style.display === 'none' ? 'block' : 'none' });


        // Initial setup
        this.updateSelectedColorMap();
        this.populateColorMapOptions();
        this.populateLegends();
        datamap.onSelectionChange(`legend${idSuffix}`, () => {
            if (!datamap.dataSelectionManager.hasItem('legend')) this.clearOtherLegends(null);
        });

        // Clean up measurement div
        document.body.removeChild(this.measureDiv);
    }

    calculateMaxWidth() {
        let maxWidth = 0;

        // Create a sample option with the same styling
        this.measureDiv.className = "color-map-option";

        // Measure each option
        for (const colorMap of this.colorMaps) {
            this.measureDiv.innerHTML = `${this.createColorSwatch(colorMap.colors)} <span class="color-map-text">${escapeHtml(colorMap.description)}</span>`;
            const width = this.measureDiv.offsetWidth + 40; // Add padding for arrow and borders
            maxWidth = Math.max(maxWidth, width);
        }

        return maxWidth;
    }

    // Create a color swatch
    createColorSwatch(colors, categorical = false) {
        const n = Math.min(this.nColors, colors.length);
        var result = '<span class="color-swatch">'
        if (colors.length > 16 && !categorical) {
            // Long color maps are likely continuous so sample uniformly across the range
            const stepSize = (colors.length - 1) / (n - 1);
            for (let i = 0; i < colors.length; i += stepSize) {
                result += `<span class="color-swatch-box"; style="background: ${colors[Math.round(i)]}"></span>`
            }
        } else {
            // Short color maps are likely categorical and we can just take the first nColors elements
            for (let i = 0; i < n; i++) {
                result += `<span class="color-swatch-box"; style="background: ${colors[Math.round(i)]}"></span>`
            }
        }
        result += '</span>'
        return result;
    }


    handleColorMapSelection(colorMap) {
        this.selectedColorMap = colorMap;
        this.updateSelectedColorMap();

        // Dispatch recolor to the datamap
        if (colorMap.field === 'none') {
            this.datamap.resetPointColors();
            this.legendContainer.style.display = 'none';
        } else {
            this.datamap.recolorPoints(this.colorData, colorMap.field);
            if (this.hasCategoryLegend(colorMap) || (colorMap.kind === "continuous") || (colorMap.kind === "datetime")) {
                this.legendContainer.style.display = 'block';
                for (const key in this.legends) {
                    this.legends[key].style.display = 'none';
                }
                this.legends[colorMap.field].style.display = 'block';
            } else {
                this.legendContainer.style.display = 'none';
            }
        }
    }

    /** Whether there is a legend with the categories of a colormap: not for very many. */
    hasCategoryLegend(colorMap) {
        return colorMap.kind === "categorical" && Object.hasOwn(colorMap, "colorMapping")
            && (colorMap.colors.length <= 20 || colorMap.showLegend || Boolean(this.legendOptions.maxItems));
    }

    /** Select the points whose value is in a range. */
    selectRange(colorMap, range) {
        if (range === null) {
            this.datamap.removeSelection('legend');
            return;
        }
        if (!this.values.has(colorMap)) {
            const parse = colorMap.kind === 'datetime' ? text => Number(parseLegendDate(text)) : Number;
            const values = colorMap.values ?? this.datamap.metaData[colorMap.metadataField];
            this.values.set(colorMap, Array.from(values, value => value === null ? NaN : parse(value)));
        }
        const indices = [];
        this.values.get(colorMap).forEach((value, i) => {
            if (value >= range[0] && value <= range[1]) indices.push(i);
        });
        this.datamap.addSelection(indices, 'legend', { mode: 'replace' });
    }

    /** Called when the selection of a legend changes, as all of them share one. */
    clearOtherLegends(field) {
        for (const [key, control] of Object.entries(this.legendControls)) {
            if (key === field) continue;
            if (control instanceof Colorbar) control.showRange(null);
            else control.show([]);
        }
    }

    /** The colormap, and what is selected in its legend. */
    getState() {
        const { field } = this.selectedColorMap;
        const control = this.legendControls[field];
        return {
            colormap: field,
            range: control instanceof Colorbar ? control.range ?? null : null,
            categories: control instanceof ColorLegend ? [...control.selectedItems] : [],
        };
    }

    setState({ colormap = 'none', range = null, categories = [] } = {}) {
        const colorMap = this.colorMaps.find(({ field }) => field === colormap);
        if (!colorMap) return;
        if (colorMap !== this.selectedColorMap) this.handleColorMapSelection(colorMap);
        const control = this.legendControls[colormap];
        this.clearOtherLegends(null);
        if (control instanceof Colorbar && range) {
            control.showRange(range);
            this.selectRange(colorMap, range);
        } else if (control instanceof ColorLegend && categories.length > 0) {
            control.select(categories);
        } else {
            this.datamap.removeSelection('legend');
        }
    }

    updateSelectedColorMap() {
        this.selectedColorSwatch.innerHTML = (this.createColorSwatch(this.selectedColorMap.swatchColors ?? this.selectedColorMap.colors, this.selectedColorMap.kind === "categorical"));
        this.selectedColorMapText.textContent = this.selectedColorMap.description;
    }

    populateColorMapOptions() {
        for (const colorMap of this.colorMaps) {
            const colorMapOption = document.createElement("div");
            colorMapOption.className = "color-map-option";
            colorMapOption.addEventListener('click', (event) => { this.handleColorMapSelection(colorMap) });
            colorMapOption.innerHTML = `${this.createColorSwatch(colorMap.swatchColors ?? colorMap.colors, colorMap.kind === "categorical")} <span class="color-map-text">${escapeHtml(colorMap.description)}</span>`;
            this.colorMapOptions.appendChild(colorMapOption);
        }
    }

    populateLegends() {
        this.legends = {};
        this.legendControls = {};
        this.values = new Map();
        const { title, rangeSelection, ...options } = this.legendOptions;
        for (const colorMap of this.colorMaps) {
            if (colorMap.field === 'none') {
                continue;
            }
            this.legends[colorMap.field] = document.createElement("div");
            this.legends[colorMap.field].className = "color-legend-container";
            this.legends[colorMap.field].style.display = 'none';
            const legend = this.legends[colorMap.field];
            const heading = title === true ? colorMap.description : title;
            if (heading) {
                const element = document.createElement('div');
                element.className = 'dmp-heading';
                element.textContent = heading;
                legend.appendChild(element);
            }
            const canSelect = rangeSelection && (colorMap.values || colorMap.metadataField);
            const colorbar = {
                colormap: colorMap.colors,
                label: title === true ? '' : colorMap.description,
                format: colorMap.format,
                onSelectRange: canSelect ? range => {
                    this.clearOtherLegends(colorMap.field);
                    this.selectRange(colorMap, range);
                } : null
            };
            const [min, max] = colorMap.valueRange || [];
            let control = null;
            if (this.hasCategoryLegend(colorMap)) {
                control = new ColorLegend(legend, this.datamap, this.colorData, colorMap.field, {
                    colormap: colorMap.colorMapping, categories: colorMap.categories, counts: colorMap.counts, ...options
                });
                legend.addEventListener('click', () => {
                    if (control.selectedItems.size > 0) this.clearOtherLegends(colorMap.field);
                });
            } else if (colorMap.kind === "continuous") {
                control = new Colorbar(legend, { ...colorbar, min, max, integerData: colorMap.integerData });
            } else if (colorMap.kind === "datetime") {
                control = new Colorbar(legend, { ...colorbar, min: parseLegendDate(min), max: parseLegendDate(max), dateFormat: colorMap.dateFormat });
            }
            if (control) this.legendControls[colorMap.field] = control;
            this.legendContainer.appendChild(this.legends[colorMap.field]);
        }
    }
}