/**
 * MiniMap - Overview map showing entire dataset with viewport indicator
 */
class MiniMap {
    constructor(container, datamap, options = {}) {
        this.container = container;
        this.datamap = datamap;

        // Unset colours follow the widget theme.
        const theme = getComputedStyle(document.documentElement);
        const token = (name, fallback) => theme.getPropertyValue(name).trim() || fallback;
        this.options = {
            width: options.width || 200,
            height: options.height || 150,
            updateThrottle: options.updateThrottle || 200,
            borderColor: options.borderColor || token('--dmp-accent-color', '#3ba5e7'),
            borderWidth: options.borderWidth || 2,
            backgroundColor: options.backgroundColor || null,
            pointColor: options.pointColor || token('--dmp-text-muted-color', '#666666'),
            pointSize: options.pointSize || 2,
            mirrorY: options.mirrorY || false,
            resizable: options.resizable || false,
            mapColors: options.mapColors || false,
            highlightSelection: options.highlightSelection || false,
            maxPoints: options.maxPoints || Infinity,
        };
        this.selectionColor = token('--dmp-accent-color', '#3ba5e7');
        // The canvas has a pixel for each one of the screen
        this.pixelRatio = window.devicePixelRatio || 1;

        this.canvas = null;
        this.ctx = null;
        this.viewportOverlay = null;
        this.bounds = null;
        this.scale = 1;
        this.offset = { x: 0, y: 0 };

        this.throttledUpdate = this.throttle(this.updateViewport.bind(this), this.options.updateThrottle);

        this.render();
        if (this.options.resizable && typeof makeResizable === 'function') {
            this.resizer = makeResizable(this.container, {
                minWidth: 100,
                minHeight: 75,
                label: 'Resize minimap',
                onResize: () => this.resizeToContainer(),
            });
        }
        this.attachEventListeners();
        this.initialize();
    }

    render() {
        this.container.innerHTML = '';
        this.container.className = 'container-box minimap-container';
        this.container.style.width = `${this.options.width}px`;
        this.container.style.height = `${this.options.height}px`;
        this.container.style.position = 'relative';
        if (this.options.backgroundColor) {
            this.container.style.background = this.options.backgroundColor;
        }
        this.container.style.overflow = 'hidden';

        // Create canvas for rendering points
        this.canvas = document.createElement('canvas');
        this.setCanvasSize();
        this.canvas.style.position = 'absolute';
        this.canvas.style.top = '0';
        this.canvas.style.left = '0';
        this.canvas.className = 'minimap-canvas';
        this.container.appendChild(this.canvas);

        this.ctx = this.canvas.getContext('2d');
        this.ctx.scale(this.pixelRatio, this.pixelRatio);

        // Create viewport indicator overlay
        this.viewportOverlay = document.createElement('div');
        this.viewportOverlay.className = 'minimap-viewport-indicator';
        this.viewportOverlay.style.position = 'absolute';
        this.viewportOverlay.style.border = `${this.options.borderWidth}px solid ${this.options.borderColor}`;
        this.viewportOverlay.style.pointerEvents = 'auto';
        this.viewportOverlay.style.boxSizing = 'border-box';
        this.viewportOverlay.style.cursor = 'move';
        this.container.appendChild(this.viewportOverlay);
    }

    setCanvasSize() {
        const { width, height } = this.options;
        this.canvas.width = Math.round(width * this.pixelRatio);
        this.canvas.height = Math.round(height * this.pixelRatio);
        this.canvas.style.width = `${width}px`;
        this.canvas.style.height = `${height}px`;
        // Setting the size resets the context
        if (this.ctx) this.ctx.scale(this.pixelRatio, this.pixelRatio);
    }

    async initialize() {
        const waitFor = async isReady => {
            while (!isReady()) await new Promise(resolve => setTimeout(resolve, 100));
        };
        await waitFor(() => this.datamap.pointData);
        this.calculateBounds();
        this.renderPoints();
        // deck.gl has no viewports until it has loaded
        await waitFor(() => this.datamap.deckgl?.viewManager);
        this.updateViewport();
        this.currentViewState = this.datamap.deckgl ? (this.datamap.deckgl.viewState || this.datamap.deckgl.props.initialViewState) : null;
    }

    calculateBounds() {
        const data = this.datamap.pointData;
        if (!data || !data.x || !data.y) return;

        let minX = Infinity, maxX = -Infinity;
        let minY = Infinity, maxY = -Infinity;

        for (let i = 0; i < data.x.length; i++) {
            minX = Math.min(minX, data.x[i]);
            maxX = Math.max(maxX, data.x[i]);
            minY = Math.min(minY, data.y[i]);
            maxY = Math.max(maxY, data.y[i]);
        }

        this.bounds = { minX, maxX, minY, maxY };

        // Calculate scale and offset to fit points in canvas
        const dataWidth = maxX - minX;
        const dataHeight = maxY - minY;
        const padding = 10;

        const scaleX = (this.options.width - 2 * padding) / dataWidth;
        const scaleY = (this.options.height - 2 * padding) / dataHeight;
        this.scale = Math.min(scaleX, scaleY);

        this.offset = {
            x: padding + (this.options.width - 2 * padding - dataWidth * this.scale) / 2,
            y: padding + (this.options.height - 2 * padding - dataHeight * this.scale) / 2
        };
    }

    renderPoints() {
        if (!this.ctx || !this.bounds) return;

        const data = this.datamap.pointData;
        if (!data) return;

        // Clear canvas
        this.ctx.clearRect(0, 0, this.options.width, this.options.height);

        const { pointSize, pointColor, mapColors, highlightSelection, maxPoints } = this.options;
        const colors = mapColors ? this.datamap.pointLayer?.props.data.attributes.getFillColor.value : null;
        const { dataSelectionManager } = this.datamap;
        const selected = highlightSelection && dataSelectionManager.hasSelection()
            ? dataSelectionManager.getSelectedIndices() : null;

        const draw = i => {
            if (colors) this.ctx.fillStyle = `rgb(${colors[4 * i]}, ${colors[4 * i + 1]}, ${colors[4 * i + 2]})`;
            this.ctx.fillRect(
                this.projectX(data.x[i]) - pointSize / 2,
                this.projectY(data.y[i]) - pointSize / 2,
                pointSize,
                pointSize
            );
        };
        // Every so many points, spread evenly over the data
        const step = Math.max(1, data.x.length / maxPoints);
        this.ctx.fillStyle = pointColor;
        this.ctx.globalAlpha = selected ? 0.2 : 1;
        for (let k = 0; k < data.x.length; k += step) draw(Math.floor(k));
        this.ctx.globalAlpha = 1;
        if (!selected) return;
        this.ctx.fillStyle = this.selectionColor;
        const points = [...selected];
        const selectedStep = Math.max(1, points.length / maxPoints);
        for (let k = 0; k < points.length; k += selectedStep) draw(points[Math.floor(k)]);
    }

    projectX(x) {
        return (x - this.bounds.minX) * this.scale + this.offset.x;
    }

    projectY(y) {
        if (this.options.mirrorY) {
            return (y - this.bounds.minY) * this.scale + this.offset.y;
        } else {
            return (this.bounds.maxY - y) * this.scale + this.offset.y;
        }
    }

    updateViewport() {
        if (!this.datamap.deckgl?.viewManager || !this.bounds) return;

        const viewState = this.datamap.deckgl.viewState || this.datamap.deckgl.props.initialViewState;
        if (!viewState) return;

        // Get viewport bounds from deck.gl
        const viewport = this.datamap.deckgl.getViewports()[0];
        if (!viewport) return;

        // Calculate viewport corners in data coordinates
        const topLeft = viewport.unproject([0, 0]);
        const bottomRight = viewport.unproject([viewport.width, viewport.height]);

        // Project to minimap coordinates
        const left = this.projectX(topLeft[0]);
        const right = this.projectX(bottomRight[0]);
        const top = this.projectY(topLeft[1]);
        const bottom = this.projectY(bottomRight[1]);

        // Update viewport indicator
        const width = Math.abs(right - left);
        const height = Math.abs(bottom - top);

        this.viewportOverlay.style.left = `${Math.min(left, right)}px`;
        this.viewportOverlay.style.top = `${Math.min(top, bottom)}px`;
        this.viewportOverlay.style.width = `${width}px`;
        this.viewportOverlay.style.height = `${height}px`;
    }

    attachEventListeners() {
        // Listen to deck.gl view state changes via the centralised dispatcher.
        if (this.datamap.deckgl) {
            // Guard flag: when true we are inside a synthetic notification
            // triggered by notifyViewStateChange.  The minimap's own handler
            // must NOT update viewState or setProps (we already did that
            // before the notification).
            this._isNotifying = false;

            this.datamap.onViewStateChange(this.container.id, (params) => {
                if (!this._isNotifying) {
                    this.throttledUpdate();
                    this.currentViewState = params.viewState;
                    this.datamap.deckgl.setProps({
                        initialViewState: this.currentViewState
                    });
                }
            });
        }

        // Many changes in a row, e.g. on hovering over a histogram, are drawn once
        const redraw = () => {
            this.redrawRequest ??= requestAnimationFrame(() => {
                this.redrawRequest = null;
                this.renderPoints();
            });
        };
        if (this.options.highlightSelection) this.datamap.onSelectionChange(this.container.id, redraw);
        if (this.options.mapColors) this.datamap.onPointColorsChange(this.container.id, redraw);

        // Click to navigate
        this.canvas.addEventListener('click', (e) => {
            this.handleClick(e);
        });

        this.canvas.style.cursor = 'pointer';

        // Drag viewport indicator
        let isDragging = false;
        let dragStartX = 0;
        let dragStartY = 0;
        let viewportStartX = 0;
        let viewportStartY = 0;

        this.viewportOverlay.addEventListener('mousedown', (e) => {
            isDragging = true;
            dragStartX = e.clientX;
            dragStartY = e.clientY;

            // Read position from style (canvas-local coordinates) rather than
            // getBoundingClientRect (screen coordinates) so we stay in the same
            // coordinate system as the canvas and the unprojection math, even
            // when the parent stack has CSS transform: scaleY(-1).
            viewportStartX = parseFloat(this.viewportOverlay.style.left) || 0;
            viewportStartY = parseFloat(this.viewportOverlay.style.top) || 0;

            e.preventDefault();
            e.stopPropagation();
        });

        document.addEventListener('mousemove', (e) => {
            if (!isDragging) return;

            const dx = e.clientX - dragStartX;
            // When mirrorY is true the minimap sits inside a CSS scaleY(-1)
            // parent, so screen-space down corresponds to local-space up.
            // Negate the delta so dragging moves the viewport in the visually
            // correct direction.
            const dy = this.options.mirrorY
                ? -(e.clientY - dragStartY)
                : (e.clientY - dragStartY);

            const newX = viewportStartX + dx;
            const newY = viewportStartY + dy;

            // Unproject center of viewport box to data coordinates
            const viewportWidth = parseFloat(this.viewportOverlay.style.width);
            const viewportHeight = parseFloat(this.viewportOverlay.style.height);
            const centerX = newX + viewportWidth / 2;
            const centerY = newY + viewportHeight / 2;

            const dataX = (centerX - this.offset.x) / this.scale + this.bounds.minX;
            const dataY = this.options.mirrorY
                ? (centerY - this.offset.y) / this.scale + this.bounds.minY
                : this.bounds.maxY - (centerY - this.offset.y) / this.scale;
            const dataZoom = this.currentViewState.zoom;

            // Update deck.gl via initialViewState
            // When controller is enabled, changing initialViewState updates the view
            const currentViewState = this.datamap.deckgl.props.initialViewState;
            const newViewState = {
                ...currentViewState,
                longitude: dataX,
                latitude: dataY,
                zoom: dataZoom,
                transitionDuration: 0
            };
            this.datamap.deckgl.setProps({
                initialViewState: newViewState
            });
            // Notify all view-state listeners (annotation overlay,
            // hex zoom, etc.) — deck.gl does not fire onViewStateChange
            // for programmatic initialViewState updates.
            this._isNotifying = true;
            try { this.datamap.notifyViewStateChange(newViewState); }
            finally { this._isNotifying = false; }
            this.throttledUpdate();

            e.preventDefault();
        });

        document.addEventListener('mouseup', () => {
            isDragging = false;
        });
    }

    handleClick(e) {
        if (!this.bounds || !this.datamap.deckgl) return;

        const rect = this.canvas.getBoundingClientRect();
        const x = e.clientX - rect.left;
        // When mirrorY is true the minimap is inside a CSS scaleY(-1) parent,
        // so screen-space y is inverted relative to canvas-local y.
        let y = e.clientY - rect.top;
        if (this.options.mirrorY) {
            y = this.options.height - y;
        }

        // Unproject from minimap to data coordinates
        const dataX = (x - this.offset.x) / this.scale + this.bounds.minX;
        const dataY = this.options.mirrorY
            ? (y - this.offset.y) / this.scale + this.bounds.minY
            : this.bounds.maxY - (y - this.offset.y) / this.scale;

        // Get current view state
        const currentViewState = this.datamap.deckgl.viewState || this.datamap.deckgl.props.initialViewState;

        // Set new view state centered on clicked point with transition
        const newViewState = {
            ...currentViewState,
            longitude: dataX,
            latitude: dataY,
            transitionDuration: 500,
            transitionInterpolator: new deck.LinearInterpolator(['longitude', 'latitude'])
        };

        this.datamap.deckgl.setProps({
            initialViewState: newViewState
        });
        // Notify all view-state listeners (annotation overlay, hex zoom, etc.)
        this._isNotifying = true;
        try { this.datamap.notifyViewStateChange(newViewState); }
        finally { this._isNotifying = false; }
    }

    throttle(func, wait) {
        let timeout = null;
        let previous = 0;

        return function (...args) {
            const now = Date.now();
            const remaining = wait - (now - previous);

            if (remaining <= 0) {
                if (timeout) {
                    clearTimeout(timeout);
                    timeout = null;
                }
                previous = now;
                func.apply(this, args);
            } else if (!timeout) {
                timeout = setTimeout(() => {
                    previous = Date.now();
                    timeout = null;
                    func.apply(this, args);
                }, remaining);
            }
        };
    }

    // Match the canvas to the container after the user resizes it
    resizeToContainer() {
        const style = getComputedStyle(this.container);
        const width = Math.round(parseFloat(style.width));
        const height = Math.round(parseFloat(style.height));
        if (!width || !height) return;
        if (width === this.options.width && height === this.options.height) return;

        this.options.width = width;
        this.options.height = height;
        this.setCanvasSize();
        this.refresh();
    }

    // Public method to refresh the minimap
    refresh() {
        this.calculateBounds();
        this.renderPoints();
        this.updateViewport();
    }
}
