/**
 * An interactive histogram: hovering over a bin selects its points on the map,
 * shift-dragging selects a range of bins, and the wheel zooms. What is selected
 * elsewhere is drawn in front of the distribution of all points.
 */
const D3Histogram = (() => {
    const DATA_TYPE_E = Object.freeze({
        NUMERICAL: 'number',
        CATEGORICAL: 'string',
        TEMPORAL: 'date'
    });

    const CLIP_BOUNDS_ID = 'd3histogram-clipBounds';
    const BIN_RECT_CLASS_ID = 'd3histogram-bin';
    const BIN_FOCUS_GROUP_ID = 'd3histogram-focuscontainer';
    const BIN_FOCUS_RECT_CLASS_ID = 'd3histogram-binFocus';
    const BIN_MAX_WIDTH = 30;
    const AXIS_CLASS_ID = 'd3histogram-axis';
    const XAXIS_GROUP_ID = 'd3histogram-xaxis';
    const YAXIS_GROUP_ID = 'd3histogram-yaxis';
    const XAXIS_TICKS_NB = 4;
    const YAXIS_TICKS_NB = 2;
    const INTERACTION_CONTAINER_ID = 'd3histogram-interactioncontainer';
    const MARGIN = { top: 20, right: 5, bottom: 20, left: 28 };
    const TRANSITION_MS = 250;

    // Only ISO dates, as written by Python: browsers also parse text like "Topic 1".
    const isValidDateStr = value => /^\d{4}-\d{2}-\d{2}(T|$)/.test(value) && !isNaN(toDate(value));

    /** Python writes times without a zone, which browsers would take as local. */
    const toDate = value => new Date(
        typeof value === 'string' && value.includes('T') && !/(Z|[+-]\d\d:?\d\d)$/.test(value) ? `${value}Z` : value
    );

    class D3Histogram {
        static DATA_TYPE_E = DATA_TYPE_E;

        /**
         * Create a histogram; returns null if that fails.
         *
         * @param {Object} options
         * @param {Object} options.data  From Python: rawBinData (the bins), rawIndexData (the bin of
         *   each point), and optionally series ({names, colors, codes}) to stack the bins by.
         * @param {string} options.chartContainerId  The id of the element to draw in.
         * @param {number} [options.chartWidth=300]
         * @param {number} [options.chartHeight=70]
         * @param {string} [options.title='']  May contain HTML.
         * @param {string} [options.binDefaultFillColor]  By default, all colors are those of the theme.
         * @param {string} [options.binSelectedFillColor]
         * @param {string} [options.binUnselectedFillColor]
         * @param {string} [options.binContextFillColor]
         * @param {boolean} [options.logScale=false]
         * @param {boolean} [options.percent=false]  Show the share of the points instead of their number.
         * @param {string|null} [options.tickFormat=null]  A d3 format, or d3 time format for dates.
         * @param {boolean} [options.resizable=false]
         * @param {boolean} [options.enableClickPersistence=false]  Whether clicking a bin keeps it selected.
         * @param {function} [options.chartSelectionCallback]  Called with the points selected here, or null.
         */
        static create(options) {
            if (!options.chartContainerId) {
                console.error('Error: chart container ID was not provided.');
                return null;
            }
            try {
                return new D3Histogram(options);
            } catch (error) {
                console.error('Error creating D3Histogram:', error);
                return null;
            }
        }

        #bins = [];              // {id, min, max, mean, label, indices}
        #binIds = null;          // the bin of each point; -1 for none
        #dataType = null;
        #series = null;          // {names, colors, codes} when stacked
        #counts = [];            // of all points, by series and bin
        #focusCounts = null;     // of the points selected elsewhere, if any
        #selectedBinIds = null;  // the bins selected here, by hovering or otherwise
        #pin = null;             // how they stay selected: 'click', 'brush' or 'set'
        #justUnpinned = false;
        #transform = d3.zoomIdentity;
        #panFrom = null;
        #format = null;

        constructor({
            data,
            chartContainerId,
            chartWidth = 300,
            chartHeight = 70,
            title = '',
            binDefaultFillColor = 'var(--dmp-accent-color)',
            binSelectedFillColor = 'var(--dmp-accent-color)',
            binUnselectedFillColor = 'var(--dmp-text-muted-color)',
            binContextFillColor = 'var(--dmp-hover-background)',
            logScale = false,
            percent = false,
            tickFormat = null,
            resizable = false,
            enableClickPersistence = false,
            chartSelectionCallback = () => { }
        }) {
            this.state = {
                chart: {
                    chartContainerId, logScale, percent, resizable, enableClickPersistence, chartSelectionCallback,
                    fills: {
                        whole: binDefaultFillColor,
                        selected: binSelectedFillColor,
                        unselected: binUnselectedFillColor,
                        context: binContextFillColor
                    }
                }
            };
            this.container = document.getElementById(chartContainerId);
            this.#parseData(data);
            this.#format = this.#getFormatter(tickFormat);
            this.#counts = this.#count(null);
            this.#build(title);
            this.resize(chartWidth, chartHeight);
            if (resizable) this.#makeResizable();
        }

        // **********************************************************************************
        //#region Public methods
        // **********************************************************************************

        /** Show the distribution of points selected elsewhere. */
        drawChartWithSelection(selectedIndices, { keepInteraction = false } = {}) {
            this.#focusCounts = this.#count(selectedIndices);
            this.#afterExternalChange(keepInteraction);
        }

        /** Show all points again. */
        removeChartWithSelection({ keepInteraction = false } = {}) {
            this.#focusCounts = null;
            this.#afterExternalChange(keepInteraction);
        }

        /** Set the size of the chart, in pixels. */
        resize(width, height) {
            const { top, right, bottom, left } = MARGIN;
            const oldWidth = this.width;
            this.width = Math.max(10, width - left - right);
            this.height = Math.max(10, height - top - bottom);
            this.svg.attr('width', width).attr('height', height);
            this.clip.attr('width', this.width).attr('height', this.height);

            const extent = [[0, 0], [this.width, this.height]];
            this.brush.extent(extent);
            this.interaction.call(this.brush);
            this.zoom
                .scaleExtent([1, Math.max(1, this.#bins.length * BIN_MAX_WIDTH / this.width)])
                .translateExtent(extent)
                .extent(extent);
            const { k, x } = this.#transform;
            const transform = d3.zoomIdentity.translate(x * this.width / (oldWidth || this.width), 0).scale(k);
            this.interaction.call(this.zoom.transform, transform);  // draws
        }

        /**
         * Keep a range of values, or a list of categories, selected.
         *
         * @param {Array|null} values  The start and end of the range, or the categories; null for none.
         */
        setSelection(values) {
            if (!values) {
                this.#reset();
                return;
            }
            let bins;
            if (this.#dataType === DATA_TYPE_E.CATEGORICAL) {
                const names = values.map(String);
                bins = this.#bins.filter(bin => names.includes(String(bin.label)));
            } else {
                const [from, to] = this.#dataType === DATA_TYPE_E.TEMPORAL ? values.map(toDate) : values;
                bins = this.#bins.filter(({ mean }) => mean >= from && mean <= to);
            }
            if (bins.length === 0) return;
            this.#pin = this.#dataType === DATA_TYPE_E.CATEGORICAL ? 'set' : 'brush';
            this.#select(bins.map(bin => bin.id));
            this.#placeBrush();
        }

        /** What is kept selected here, for setState. */
        getState() {
            if (!this.#pin) return { selection: null };
            const bins = this.#bins.filter(bin => this.#selectedBinIds.includes(bin.id));
            return {
                selection: this.#dataType === DATA_TYPE_E.CATEGORICAL
                    ? bins.map(bin => bin.label)
                    : [bins[0].min, bins[bins.length - 1].max]
            };
        }

        setState({ selection = null } = {}) {
            this.setSelection(selection);
        }

        //#endregion Public methods

        // **********************************************************************************
        //#region Data
        // **********************************************************************************

        #parseData({ rawBinData, rawIndexData, series = null }) {
            const value = rawBinData[0].mean_value;
            // Only the bins of categories have labels, which may be numbers
            if ('label' in rawBinData[0]) this.#dataType = DATA_TYPE_E.CATEGORICAL;
            else if (typeof value === 'number') this.#dataType = DATA_TYPE_E.NUMERICAL;
            else if (isValidDateStr(value)) this.#dataType = DATA_TYPE_E.TEMPORAL;
            else this.#dataType = DATA_TYPE_E.CATEGORICAL;

            const parse = this.#dataType === DATA_TYPE_E.TEMPORAL ? toDate : x => x;
            this.#bins = rawBinData.map(bin => ({
                id: bin.id,
                min: parse(bin.min_value),
                max: parse(bin.max_value),
                mean: parse(bin.mean_value),
                label: bin.mean_value,
                indices: bin.indices
            }));
            // A table when read from a file, else a list
            this.#binIds = Int16Array.from(rawIndexData.bin_id ?? rawIndexData);
            this.#series = series;
        }

        /** Count points by series and bin: those given, or all of them. */
        #count(indices) {
            const counts = (this.#series ? this.#series.names : [null]).map(() => new Float64Array(this.#bins.length));
            const add = index => {
                // Points with a missing value are in no bin
                const bin = this.#binIds[index];
                if (bin >= 0) counts[this.#series ? this.#series.codes[index] : 0][bin] += 1;
            };
            if (indices === null) this.#binIds.forEach((_, index) => add(index));
            else for (const index of indices) add(index);
            return counts;
        }

        /** The parts of the bins, one on top of the other, in the unit of the y axis. */
        #getSegments(counts) {
            let unit = 1;
            if (this.state.chart.percent) {
                const total = d3.sum(counts, count => d3.sum(count));
                unit = total > 0 ? 100 / total : 0;
            }
            return this.#bins.flatMap((bin, b) => {
                let top = 0;
                return counts.map((count, series) => {
                    const bottom = top;
                    top += count[b] * unit;
                    return { bin, series, bottom, top };
                });
            });
        }

        //#endregion Data

        // **********************************************************************************
        //#region Chart
        // **********************************************************************************

        /**
         * The id of an element of this histogram. The first one on a page has the
         * plain ids, for custom CSS and JavaScript.
         */
        #id(name) {
            const { chartContainerId } = this.state.chart;
            return chartContainerId === 'd3histogram-container' ? name : `${chartContainerId}-${name}`;
        }

        /** Create the elements, without a size or data. */
        #build(title) {
            const { logScale } = this.state.chart;
            this.container.classList.add('d3histogram-container');
            this.svg = d3.select(this.container).append('svg');
            this.bounds = this.svg.append('g')
                .style('transform', `translate(${MARGIN.left}px, ${MARGIN.top}px)`);
            this.clip = this.bounds.append('defs')
                .append('clipPath')
                .attr('id', this.#id(CLIP_BOUNDS_ID))
                .append('rect');
            const clipPath = `url(#${this.#id(CLIP_BOUNDS_ID)})`;
            this.binsGroup = this.bounds.append('g').attr('clip-path', clipPath);
            this.focusGroup = this.bounds.append('g')
                .attr('id', this.#id(BIN_FOCUS_GROUP_ID))
                .attr('clip-path', clipPath);
            this.xAxisGroup = this.bounds.append('g')
                .attr('id', this.#id(XAXIS_GROUP_ID))
                .attr('class', AXIS_CLASS_ID);
            this.yAxisGroup = this.bounds.append('g')
                .attr('id', this.#id(YAXIS_GROUP_ID))
                .attr('class', AXIS_CLASS_ID)
                .style('transform', `translate(-${MARGIN.left}px, 0px)`);
            this.interaction = this.bounds.append('g')
                .attr('id', this.#id(INTERACTION_CONTAINER_ID))
                .attr('class', INTERACTION_CONTAINER_ID);

            this.xScale = d3.scaleBand().domain(this.#bins.map(bin => bin.id)).padding(0.1);
            this.yScale = logScale ? d3.scaleSymlog() : d3.scaleLinear();

            const addText = (name, html) => {
                const element = document.createElement('div');
                element.id = this.#id(`d3histogram-${name}`);
                element.className = `d3histogram-${name}`;
                element.innerHTML = html;
                this.container.appendChild(element);
                return element;
            };
            addText('title', `<b>${title}</b>`);
            this.subtitle = addText('subtitle', '');
            if (this.#series) {
                this.seriesLegend = addText('legend', this.#series.names.map((name, i) => `
                    <span class="dmp-row"><span class="dmp-swatch" style="background: ${this.#series.colors[i]}"></span><span class="dmp-grow">${escapeHtml(name)}</span></span>`).join(''));
            }
            this.#updateSubtitle();
            this.#initInteractions();
        }

        #draw({ animate = false } = {}) {
            const { logScale, percent } = this.state.chart;
            const { xScale, yScale } = this;
            const whole = this.#getSegments(this.#counts);
            const focus = this.#focusCounts ? this.#getSegments(this.#focusCounts) : [];

            // The bins in view set the scale. A share of the selection may be larger than of all points.
            xScale.range([0, this.width].map(x => this.#transform.applyX(x)));
            const inView = ({ bin }) => xScale(bin.id) + xScale.bandwidth() > 0 && xScale(bin.id) < this.width;
            const top = d3.max((percent ? [...whole, ...focus] : whole).filter(inView), segment => segment.top);
            yScale.domain([0, top || 1]).range([this.height, 0]);

            // Narrower bins let the share of all points show behind them
            const inset = percent ? xScale.bandwidth() * 0.2 : 0;
            this.#drawBins(this.binsGroup, whole, BIN_RECT_CLASS_ID, 0, animate);
            this.#drawBins(this.focusGroup, focus, BIN_FOCUS_RECT_CLASS_ID, inset, animate);
            this.#paint();

            const tickValues = this.#getTickValues(XAXIS_TICKS_NB * this.#transform.k);
            this.xAxisGroup
                .attr('transform', `translate(0,${this.height})`)
                .call(d3.axisBottom(xScale).tickValues(tickValues).tickFormat(id => this.#getTickLabel(id)));
            this.#fitTickLabels();

            const format = percent ? d => `${d3.format('.2~r')(d)}%` : d3.format('.1s');
            this.yAxisGroup.call(
                d3.axisRight(yScale)
                    .ticks(logScale ? 2 * YAXIS_TICKS_NB : YAXIS_TICKS_NB)
                    .tickFormat(d => d === 0 ? '' : format(d))
            );
        }

        #drawBins(group, segments, className, inset, animate) {
            const { xScale, yScale } = this;
            const rects = group.selectAll('rect')
                .data(segments, ({ bin, series }) => `${series}-${bin.id}`)
                .join('rect')
                .attr('id', (_, i) => `${this.#id(className)}${i}`)
                .attr('class', className);
            (animate ? rects.transition().duration(TRANSITION_MS) : rects.interrupt())
                .attr('x', ({ bin }) => xScale(bin.id) + inset)
                .attr('width', xScale.bandwidth() - 2 * inset)
                .attr('y', ({ top }) => yScale(top))
                .attr('height', ({ bottom, top }) => yScale(bottom) - yScale(top));
        }

        /** Color the bins by whether they are selected here. */
        #paint() {
            const { fills } = this.state.chart;
            const isSelected = bin => this.#selectedBinIds === null || this.#selectedBinIds.includes(bin.id);
            const paint = rects => {
                if (this.#series) {
                    rects.style('fill', ({ series }) => this.#series.colors[series])
                        .style('fill-opacity', ({ bin }) => isSelected(bin) ? null : 0.25);
                } else {
                    rects.style('fill', ({ bin }) => {
                        if (this.#selectedBinIds === null) return fills.whole;
                        return isSelected(bin) ? fills.selected : fills.unselected;
                    });
                }
            };
            const rects = this.binsGroup.selectAll('rect');
            if (this.#focusCounts) rects.style('fill', fills.context).style('fill-opacity', null);
            else paint(rects);
            paint(this.focusGroup.selectAll('rect'));
        }

        /**
         * Updates the look after a change of the selection made elsewhere. This must not
         * change the selection in turn, or several histograms would do so forever.
         */
        #afterExternalChange(keepInteraction) {
            if (!keepInteraction) this.#reset({ notify: false });
            this.#draw();
        }

        /** Select bins, and their points on the map. */
        #select(binIds) {
            this.#selectedBinIds = binIds;
            this.#paint();
            this.#updateSubtitle();
            // All points of the bins: the map combines them with what is selected elsewhere
            const bins = this.#bins.filter(bin => binIds.includes(bin.id));
            this.state.chart.chartSelectionCallback(new Set(bins.flatMap(bin => bin.indices)));
        }

        /** Select nothing here. */
        #reset({ notify = true } = {}) {
            const hadSelection = this.#selectedBinIds !== null;
            this.#selectedBinIds = null;
            this.#pin = null;
            this.#paint();
            this.#updateSubtitle();
            this.#placeBrush();
            if (notify && hadSelection) this.state.chart.chartSelectionCallback(null);
        }

        #makeResizable() {
            const { container } = this;
            const style = getComputedStyle(container);
            const [width, height] = ['width', 'height'].map(name => Number(this.svg.attr(name)));
            if (!parseFloat(style.width)) {
                // Not displayed, so that there is no size to go by
                container.style.width = `${width}px`;
                container.style.height = `${height}px`;
            }
            const content = { width: parseFloat(style.width), height: parseFloat(style.height) };
            // What the chart does not take: padding, and the names of the series
            const around = { width: content.width - width, height: content.height - height };
            container.style.width = style.width;
            container.style.height = style.height;
            container.style.overflow = 'hidden';
            const fit = () => {
                const now = getComputedStyle(container);
                this.resize(parseFloat(now.width) - around.width, parseFloat(now.height) - around.height);
            };
            makeResizable(container, { minWidth: 160, minHeight: 80, label: 'Resize histogram', onResize: fit });
        }

        //#endregion Chart

        // **********************************************************************************
        //#region Interactions
        // **********************************************************************************

        #initInteractions() {
            this.brush = d3.brushX()
                // Brush only with Shift+click or drag, not with simple clicks
                .filter(event => event.shiftKey || event.type === 'mousedown' && event.detail > 1)
                .on('brush', event => this.#handleBrush(event))
                .on('end', event => {
                    if (event.sourceEvent && !event.selection && this.#dataType !== DATA_TYPE_E.CATEGORICAL) {
                        this.#reset();
                    }
                });
            this.zoom = d3.zoom()
                .filter(event => event.type === 'wheel')
                .on('zoom', ({ transform, sourceEvent }) => {
                    const animate = Boolean(sourceEvent) && transform.k !== this.#transform.k;
                    this.#transform = transform;
                    this.#draw({ animate });
                    this.#placeBrush();
                });
            this.interaction
                .call(this.brush)
                .call(this.zoom)
                .on('mousedown', event => {
                    event.stopPropagation();  // Prevent lasso selection from intercepting histogram events
                    if (event.button === 1) this.#panFrom = event.clientX;
                })
                .on('mouseup', () => { this.#panFrom = null; })
                .on('mousemove', event => this.#handleMouseMove(event))
                .on('mouseleave', () => {
                    this.#panFrom = null;
                    if (!this.#pin) this.#reset();
                })
                .on('click', event => this.#handleClick(event));
        }

        /** The position in the bins of an x coordinate, which may be between two of them. */
        #getBinPosition(x) {
            const position = Math.floor((x - this.xScale.range()[0]) / this.xScale.step());
            return Math.max(0, Math.min(this.#bins.length - 1, position));
        }

        #getBinAt(event) {
            const x = d3.pointer(event)[0];
            const bin = this.#bins[this.#getBinPosition(x)];
            const start = this.xScale(bin.id);
            return x > start && x <= start + this.xScale.bandwidth() ? bin : null;
        }

        #handleBrush(event) {
            if (this.#dataType === DATA_TYPE_E.CATEGORICAL) {
                // Categories have no order to select a range of
                this.interaction.selectAll('.handle, .selection').style('display', 'none');
                return;
            }
            if (!event.sourceEvent || !event.selection) return;
            const [from, to] = event.selection.map(x => this.#getBinPosition(x));
            const binIds = this.#bins.slice(from, to + 1).map(bin => bin.id);
            const isSame = this.#pin === 'brush' && this.#selectedBinIds.join() === binIds.join();
            this.#pin = 'brush';
            if (!isSame) this.#select(binIds);
        }

        /** Put the brush where the selected bins are, e.g. after zooming. */
        #placeBrush() {
            // A programmatic move has no source event, so that it changes nothing else
            if (this.#pin !== 'brush') {
                if (d3.brushSelection(this.interaction.node())) this.interaction.call(this.brush.move, null);
                return;
            }
            const first = this.xScale(this.#selectedBinIds[0]);
            const last = this.xScale(this.#selectedBinIds[this.#selectedBinIds.length - 1]) + this.xScale.bandwidth();
            const inside = [first, last].map(x => Math.max(0, Math.min(this.width, x)));
            this.interaction.call(this.brush.move, inside[0] < inside[1] ? inside : null);
        }

        #handleMouseMove(event) {
            if (this.#panFrom !== null) {
                const moved = event.clientX - this.#panFrom;
                this.#panFrom = event.clientX;
                this.interaction.call(this.zoom.translateBy, moved / this.#transform.k, 0);
                return;
            }
            if (this.#pin || this.#justUnpinned) return;
            const bin = this.#getBinAt(event);
            if (bin && !(this.#selectedBinIds && this.#selectedBinIds[0] === bin.id)) this.#select([bin.id]);
        }

        /** Keep a bin selected, or no longer. */
        #handleClick(event) {
            if (this.#pin !== 'set' && !this.state.chart.enableClickPersistence) return;
            const bin = this.#getBinAt(event);
            if (!bin) return;
            const isPinned = this.#pin !== null && this.#pin !== 'brush' && this.#selectedBinIds.includes(bin.id);
            if (isPinned || !this.state.chart.enableClickPersistence) {
                this.#reset();
                // Do not select it again at once, as the pointer is still there
                this.#justUnpinned = true;
                setTimeout(() => { this.#justUnpinned = false; }, 100);
            } else {
                this.#pin = 'click';
                this.#select([bin.id]);
                this.#placeBrush();
            }
        }

        //#endregion Interactions

        // **********************************************************************************
        //#region Text
        // **********************************************************************************

        #getTickValues(numTicks) {
            const ids = this.xScale.domain();
            if (ids.length <= numTicks) return ids;
            const interval = Math.max(1, Math.floor(ids.length / numTicks));
            return ids.filter((_, i) => i % interval === 0);
        }

        /** Shortens the labels of the x axis that would run into each other. */
        #fitTickLabels() {
            const labels = this.xAxisGroup.selectAll('.tick text');
            const positions = labels.data().map(id => this.xScale(id));
            const space = d3.min(d3.pairs(positions), ([a, b]) => Math.abs(b - a)) - 4;
            labels.each(function () {
                const full = this.textContent;
                let length = full.length;
                while (length > 1 && this.getComputedTextLength() > space) {
                    length -= 1;
                    this.textContent = `${full.slice(0, length).trimEnd()}…`;
                }
                if (length < full.length) d3.select(this).append('title').text(full);
            });
        }

        #getTickLabel(id) {
            const bin = this.#bins.find(b => b.id === id);
            // The first word of a category; its full name is shown on hovering
            if (this.#dataType === DATA_TYPE_E.CATEGORICAL) return String(bin.label).split(' ')[0];
            return this.#format(bin.mean);
        }

        /** Show the range of the bins selected here, else of all of them. */
        #updateSubtitle() {
            const ids = this.#selectedBinIds;
            const bins = ids === null ? this.#bins : this.#bins.filter(bin => ids.includes(bin.id));
            let text;
            if (this.#dataType === DATA_TYPE_E.CATEGORICAL) {
                text = ids === null ? '' : bins.map(bin => bin.label).join(', ');
            } else {
                text = `${this.#format(bins[0].min)} — ${this.#format(bins[bins.length - 1].max)}`;
            }
            this.subtitle.innerHTML = text ? `<b>${escapeHtml(text)}</b>` : '';
        }

        #getFormatter(format) {
            if (this.#dataType === DATA_TYPE_E.TEMPORAL) return d3.utcFormat(format ?? '%b %Y');
            if (format) return d3.format(format);
            // With SI prefixes, and without trailing zeros
            const formatSI = d3.format('.4s');
            return value => formatSI(value)
                .replace('µ', 'u')
                .replace(/(\.[0-9]*[1-9])0+|\.0*([a-zA-Z]*)$/, '$1$2');
        }

        //#endregion Text
    }

    return D3Histogram;
})();
