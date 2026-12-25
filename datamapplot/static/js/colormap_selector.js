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
            integerData: options.integerData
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
            label: options.label || ''
        };
        this.datamap = datamap;
        this.colorData = colorData;
        this.colorField = colorField;
        this.selectedItems = new Set();
        this.legendItems = [];
        this.render();
    }

    render() {
        for (const [label, color] of Object.entries(this.options.colormap)) {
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
            this.container.appendChild(legendItem);
            this.legendItems.push(legendItem);
        }
        this.container.addEventListener('click', (event) => {
            const swatch = event.target.closest('.color-swatch-box');
            if (!swatch) return;
            const { label } = swatch.parentElement.dataset;
            if (!this.selectedItems.delete(label)) {
                this.selectedItems.add(label);
            }
            if (this.selectedItems.size > 0) {
                const selectedIndices = [];
                this.selectedItems.forEach((item) => {
                    for (const i of this.getIndices(item)) selectedIndices.push(i);
                });
                this.datamap.addSelection(selectedIndices, "legend", { mode: 'replace' });
            } else {
                this.datamap.removeSelection("legend");
            }
            this.legendItems.forEach((item) => {
                const isActive = this.selectedItems.size === 0 || this.selectedItems.has(item.dataset.label);
                item.style.opacity = isActive ? 1 : 0.25;
            });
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
        const swatch = this.legendItems.find(item => item.dataset.label === label).children[0];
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

    constructor(colorMaps, colorMapContainer, colorData, legendContainer, datamap, nColors = 5, idSuffix = '') {
        this.colorMaps = colorMaps;
        this.colorMapContainer = colorMapContainer;
        this.colorData = colorData;
        this.datamap = datamap;
        this.nColors = nColors;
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
            if (((colorMap.kind === "categorical") && ((colorMap.colors.length <= 20) || colorMap.showLegend) && Object.hasOwn(colorMap, "colorMapping")) || (colorMap.kind === "continuous") || (colorMap.kind === "datetime")) {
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
        for (const colorMap of this.colorMaps) {
            if (colorMap.field === 'none') {
                continue;
            }
            this.legends[colorMap.field] = document.createElement("div");
            this.legends[colorMap.field].className = "color-legend-container";
            this.legends[colorMap.field].style.display = 'none';
            if ((colorMap.kind === "categorical") && ((colorMap.colors.length <= 20) || colorMap.showLegend) && Object.hasOwn(colorMap, "colorMapping")) {
                new ColorLegend(this.legends[colorMap.field], this.datamap, this.colorData, colorMap.field, { colormap: colorMap.colorMapping, categories: colorMap.categories });
            } else if (colorMap.kind === "continuous") {
                new Colorbar(this.legends[colorMap.field], { colormap: colorMap.colors, label: colorMap.description, min: colorMap.valueRange[0], max: colorMap.valueRange[1], integerData: colorMap.integerData });
            } else if (colorMap.kind === "datetime") {
                new Colorbar(this.legends[colorMap.field], { colormap: colorMap.colors, label: colorMap.description, min: new Date(colorMap.valueRange[0]), max: new Date(colorMap.valueRange[1]), dateFormat: colorMap.dateFormat });
            }
            this.legendContainer.appendChild(this.legends[colorMap.field]);
        }
    }
}