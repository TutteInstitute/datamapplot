
LAYER_ORDER = ['imageLayer', 'densityOverviewLayer', 'dataPointLayer', 'markedPointsLayer', 'hexagonLayer', 'boundaryLayer', 'labelLayer'];

function getLayerIndex(object) {
  // Exact match first
  const idx = LAYER_ORDER.indexOf(object.id);
  if (idx !== -1) return idx;
  // Prefix match for multi-tile layers (e.g. 'densityOverviewLayer_L0_R0_C0')
  for (let i = 0; i < LAYER_ORDER.length; i++) {
    if (object.id.startsWith(LAYER_ORDER[i])) return i;
  }
  return -1;
}

/** Escape text for use in HTML, including attribute values. */
function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, c => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  })[c]);
}

/**
 * WidgetRegistry - A simple pub/sub system for widget communication
 * 
 * This registry allows widgets to:
 * - Register themselves with the datamap
 * - Subscribe to events from other widgets
 * - Publish events for other widgets to consume
 * - Access other registered widgets
 */
class WidgetRegistry {
  constructor() {
    this.widgets = new Map();
    this.eventHandlers = new Map();
  }

  /**
   * Register a widget with the registry
   * @param {string} widgetId - Unique identifier for the widget
   * @param {Object} widget - The widget instance or object
   */
  register(widgetId, widget) {
    this.widgets.set(widgetId, widget);
    this.emit('widget-registered', { widgetId, widget });
  }

  /**
   * Unregister a widget from the registry
   * @param {string} widgetId - The widget ID to remove
   */
  unregister(widgetId) {
    const widget = this.widgets.get(widgetId);
    if (widget) {
      this.widgets.delete(widgetId);
      this.emit('widget-unregistered', { widgetId, widget });
    }
  }

  /**
   * Get a registered widget by ID
   * @param {string} widgetId - The widget ID to retrieve
   * @returns {Object|undefined} The widget instance or undefined
   */
  get(widgetId) {
    return this.widgets.get(widgetId);
  }

  /**
   * Check if a widget is registered
   * @param {string} widgetId - The widget ID to check
   * @returns {boolean} True if the widget is registered
   */
  has(widgetId) {
    return this.widgets.has(widgetId);
  }

  /**
   * Get all registered widget IDs
   * @returns {Array<string>} Array of widget IDs
   */
  getWidgetIds() {
    return Array.from(this.widgets.keys());
  }

  /**
   * Subscribe to an event
   * @param {string} eventName - Name of the event to subscribe to
   * @param {Function} handler - Handler function to call when event occurs
   * @returns {Function} Unsubscribe function
   */
  on(eventName, handler) {
    if (!this.eventHandlers.has(eventName)) {
      this.eventHandlers.set(eventName, new Set());
    }
    this.eventHandlers.get(eventName).add(handler);

    // Return unsubscribe function
    return () => {
      const handlers = this.eventHandlers.get(eventName);
      if (handlers) {
        handlers.delete(handler);
      }
    };
  }

  /**
   * Subscribe to an event once
   * @param {string} eventName - Name of the event to subscribe to
   * @param {Function} handler - Handler function to call when event occurs
   */
  once(eventName, handler) {
    const wrappedHandler = (data) => {
      this.off(eventName, wrappedHandler);
      handler(data);
    };
    this.on(eventName, wrappedHandler);
  }

  /**
   * Unsubscribe from an event
   * @param {string} eventName - Name of the event
   * @param {Function} handler - Handler function to remove
   */
  off(eventName, handler) {
    const handlers = this.eventHandlers.get(eventName);
    if (handlers) {
      handlers.delete(handler);
    }
  }

  /**
   * Emit an event to all subscribers
   * @param {string} eventName - Name of the event to emit
   * @param {Object} data - Data to pass to event handlers
   */
  emit(eventName, data = {}) {
    const handlers = this.eventHandlers.get(eventName);
    if (handlers) {
      handlers.forEach(handler => {
        try {
          handler(data);
        } catch (error) {
          console.error(`Error in widget event handler for "${eventName}":`, error);
        }
      });
    }
  }

  /**
   * Clear all event handlers for a specific event
   * @param {string} eventName - Name of the event to clear
   */
  clearEvent(eventName) {
    this.eventHandlers.delete(eventName);
  }

  /**
   * Clear all registered widgets and events
   */
  clear() {
    this.widgets.clear();
    this.eventHandlers.clear();
  }
}

async function loadLabelFonts(fontFamily, charactersByWeight) {
  // Supply the actual characters so unicode-range subsets load before deck.gl
  // rasterizes and caches the glyphs. Never block the map on a failed font.
  const loads = Array.from(charactersByWeight, async ([weight, characters]) => {
    try {
      await document.fonts.load(`${weight} 64px ${fontFamily}`, [...characters].join(''));
    } catch (err) {
      console.warn('Could not load label font', fontFamily, weight, err);
    }
  });
  let timer;
  try {
    await Promise.race([
      Promise.all(loads),
      new Promise(resolve => {
        timer = setTimeout(() => {
          console.warn('Timed out loading label fonts, using available fonts.');
          resolve();
        }, 5000);
      })
    ]);
  } finally {
    clearTimeout(timer);
  }
}

function getInitialViewportSize() {
  const width = document.documentElement.clientWidth;
  const height = document.documentElement.clientHeight;

  return { viewportWidth: width, viewportHeight: height };
}

function calculateZoomLevel(bounds, viewportWidth, viewportHeight, padding = 0.5) {
  // Calculate the range of the bounds
  const lngRange = bounds[1] - bounds[0];
  const latRange = bounds[3] - bounds[2];

  // Calculate the center of the bounds
  const centerLng = (bounds[0] + bounds[1]) / 2;
  const centerLat = (bounds[2] + bounds[3]) / 2;

  // Calculate the zoom level for both dimensions
  const zoomX = Math.log2(360 / (lngRange / (viewportWidth / 256)));
  const zoomY = Math.log2(180 / (latRange / (viewportHeight / 256)));

  const zoom = Math.min(zoomX, zoomY) - padding;

  return { zoomLevel: zoom, dataCenter: [centerLng, centerLat] };
}

class DataMap {
  constructor({
    container,
    bounds,
    searchItemId = "text-search",
    lassoSelectionItemId = "lasso-selection",
    scrollZoomSpeed = 0.01,
  }) {
    this.container = container;
    this.searchItemId = searchItemId;
    this.lassoSelectionItemId = lassoSelectionItemId;
    this.scrollZoomSpeed = scrollZoomSpeed;
    this.filterLabelsOnSearch = false;
    this.pointData = null;
    this.labelData = null;
    this.metaData = null;
    this.layers = [];
    const { viewportWidth, viewportHeight } = getInitialViewportSize();
    const { zoomLevel, dataCenter } = calculateZoomLevel(bounds, viewportWidth, viewportHeight);
    this.deckgl = new deck.DeckGL({
      container: container,
      initialViewState: {
        latitude: dataCenter[1],
        longitude: dataCenter[0],
        zoom: zoomLevel
      },
      controller: { scrollZoom: { speed: this.scrollZoomSpeed, smooth: true } },
    });
    this.updateTriggerCounter = 0;
    this.dataSelectionManager = new DataSelectionManager(lassoSelectionItemId);

    // Widget registry for inter-widget communication
    this.widgetRegistry = new WidgetRegistry();

    // Centralised view-state-change and pointer-event dispatch.
    // A single permanent handler on deck.gl fans out to all registered
    // listeners, replacing the fragile capture-and-wrap chain pattern.
    this._viewStateListeners = new Map();
    this._inputModes = new Map();
    this._hoverListeners = new Map();
    this._clickListeners = new Map();
    this._selectionListeners = new Map();
    this._pendingLassoHandlers = [];
    this._pointColorsListeners = new Map();
    // Points marked with a ring, and what else can be done with a point, by who asks for it
    this._markedPoints = new Map();
    this._pointActions = new Map();

    // Histograms showing the selection, by the id of their own selection.
    this._histograms = new Map();
    // Search boxes: lower-cased values by field, whether each also filters the
    // labels, and searches to run once the metadata is there.
    this._searchArrays = new Map();
    this._searchFiltersLabels = new Map();
    this._pendingSearches = new Map();
    // Resolved once addMetaData has been called
    this.metaDataLoaded = new Promise(resolve => { this._resolveMetaDataLoaded = resolve; });
    // Resolves once all data is loaded, so that points can be selected and recolored.
    this.loaded = new Promise(resolve => {
      document.addEventListener('datamapDataLoaded', () => resolve(), { once: true });
    });
    // Opacities chosen by the user for layers whose own opacity depends on the
    // zoom (with a density overview).
    this._layerOpacityScale = {};
    this.deckgl.setProps({
      onViewStateChange: (params) => {
        for (const handler of this._viewStateListeners.values()) {
          try { handler(params); } catch (e) {
            console.error('Error in viewStateChange listener:', e);
          }
        }
        return params.viewState;
      },
      onHover: (info, event) => {
        for (const handler of this._hoverListeners.values()) {
          try { handler(info, event); } catch (e) {
            console.error('Error in hover listener:', e);
          }
        }
      },
      onClick: (info, event) => {
        for (const handler of this._clickListeners.values()) {
          try { handler(info, event); } catch (e) {
            console.error('Error in click listener:', e);
          }
        }
      },
    });
  }

  /**
   * Take over the pointer on the map, or give it back. The map can be panned
   * again once all who took it over have given it back.
   * @param {string} id  Who takes over.
   * @param {Object|null} mode  { cursor, pan }, where pan leaves panning on (for
   *   a cursor only); null to give it back.
   */
  setInputMode(id, mode) {
    if (mode) this._inputModes.set(id, mode);
    else if (!this._inputModes.delete(id)) return;
    const canPan = [...this._inputModes.values()].every((m) => m.pan);
    this.deckgl.setProps({
      controller: {
        scrollZoom: { speed: this.scrollZoomSpeed, smooth: true },
        dragPan: canPan,
        dragRotate: canPan,
      },
      getCursor: ({ isDragging }) => (
        [...this._inputModes.values()].sort((a, b) => !!a.pan - !!b.pan)[0]?.cursor
        ?? (isDragging ? 'grabbing' : 'grab')
      ),
    });
  }

  /** Whether another than `id` has taken over the pointer on the map. */
  isInputTaken(id) {
    return [...this._inputModes].some(([other, mode]) => other !== id && !mode.pan);
  }

  /**
   * Register a named view-state-change listener.
   * @param {string} id   Unique key (e.g. 'hexZoom', 'annotation').
   * @param {Function} handler  Called with the deck.gl onViewStateChange params.
   */
  onViewStateChange(id, handler) {
    this._viewStateListeners.set(id, handler);
  }

  /**
   * Remove a previously registered view-state-change listener by id.
   * @param {string} id  The key used when registering.
   */
  offViewStateChange(id) {
    this._viewStateListeners.delete(id);
  }

  /**
   * Programmatically trigger all view-state-change listeners.
   * deck.gl only fires onViewStateChange for user interactions, so call
   * this after setting initialViewState via setProps to keep every
   * subsystem (annotation overlay, minimap, hex zoom, etc.) in sync.
   * @param {Object} viewState  The new view state object.
   * @param {Object} options
   * @param {boolean} options.force  Update the density overview even if the
   *   zoom has not changed.
   */
  notifyViewStateChange(viewState, { force = false } = {}) {
    if (force) this._densityOverviewLastT = null;
    for (const handler of this._viewStateListeners.values()) {
      try { handler({ viewState }); } catch (e) {
        console.error('Error in viewStateChange listener:', e);
      }
    }
  }

  /**
   * Register a named hover listener, called on every deck.gl hover event.
   * @param {string} id   Unique key (e.g. 'dynamicTooltip', 'tapToInspect').
   * @param {Function} handler  Called with the deck.gl (info, event) pair.
   */
  onHover(id, handler) {
    this._hoverListeners.set(id, handler);
  }

  /**
   * Remove a previously registered hover listener by id.
   * @param {string} id  The key used when registering.
   */
  offHover(id) {
    this._hoverListeners.delete(id);
  }

  /**
   * Register a named click listener, called on every deck.gl click event.
   * @param {string} id   Unique key (e.g. 'metaDataOnClick', 'tapToInspect').
   * @param {Function} handler  Called with the deck.gl (info, event) pair.
   */
  onClick(id, handler) {
    this._clickListeners.set(id, handler);
  }

  /**
   * Remove a previously registered click listener by id.
   * @param {string} id  The key used when registering.
   */
  offClick(id) {
    this._clickListeners.delete(id);
  }

  /**
   * Register a named listener called after the selection changes.
   * @param {string} id   Unique key.
   * @param {Function} handler  Called with no arguments.
   */
  onSelectionChange(id, handler) {
    this._selectionListeners.set(id, handler);
  }

  /** Remove a selection-change listener by id. */
  offSelectionChange(id) {
    this._selectionListeners.delete(id);
  }

  /**
   * Register a named listener called after the point colours change (e.g. a
   * different colormap).
   * @param {string} id   Unique key.
   * @param {Function} handler  Called with no arguments.
   */
  onPointColorsChange(id, handler) {
    this._pointColorsListeners.set(id, handler);
  }

  /** Remove a point-colours-change listener by id. */
  offPointColorsChange(id) {
    this._pointColorsListeners.delete(id);
  }

  /**
   * Something readers can do with a point, offered in the card that touch
   * screens show for a tap.
   * @param {string} id   Unique key.
   * @param {Object} action  { label, run }, where run gets the index of the point.
   */
  addPointAction(id, action) {
    this._pointActions.set(id, action);
  }

  /** The actions added with addPointAction. */
  getPointActions() {
    return [...this._pointActions.values()];
  }

  /**
   * Mark points with a ring, instead of those marked before with the same id.
   * @param {string} id   Unique key.
   * @param {Iterable<number>} indices  Empty to remove the marks.
   */
  markPoints(id, indices) {
    this._markedPoints.set(id, [...indices]);
    const points = [...new Set([...this._markedPoints.values()].flat())];
    const others = this.layers.filter(({ id }) => id !== 'markedPointsLayer');
    if (points.length === 0 && others.length === this.layers.length) return;
    this.layers = others;
    if (points.length > 0) {
      const probe = document.createElement('span');
      probe.style.color = 'var(--dmp-accent-color)';
      document.body.append(probe);
      const color = getComputedStyle(probe).color.match(/[\d.]+/g).slice(0, 3).map(Number);
      probe.remove();
      this.layers.push(new deck.ScatterplotLayer({
        id: 'markedPointsLayer',
        data: points,
        getPosition: (i) => [this.pointData.x[i], this.pointData.y[i]],
        getRadius: 9,
        radiusUnits: 'pixels',
        filled: false,
        stroked: true,
        getLineColor: color,
        getLineWidth: 3,
        lineWidthUnits: 'pixels',
        pickable: false,
        parameters: { depthTest: false },
      }));
      this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    }
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  _emit(listeners, name) {
    for (const handler of listeners.values()) {
      try { handler(); } catch (e) {
        console.error(`Error in ${name} listener:`, e);
      }
    }
  }

  /** The current deck.gl viewport, or null before the first render. */
  getViewport() {
    const { viewManager } = this.deckgl;
    return (viewManager && viewManager.getViewports()[0]) || null;
  }

  /** The current { longitude, latitude, zoom }. */
  getViewState() {
    const v = this.getViewport() || this.deckgl.props.initialViewState;
    return { longitude: v.longitude, latitude: v.latitude, zoom: v.zoom };
  }

  /**
   * Move the map.
   * @param {Object} viewState  { longitude, latitude, zoom }, and any deck.gl
   *   transition options.
   * @param {Object} options
   * @param {boolean} options.notify  Whether to call the view-state listeners.
   */
  setViewState(viewState, { notify = true } = {}) {
    // deck.gl does nothing if it gets the same state again, even if readers have
    // moved the map since; the number makes it a different one.
    this._viewStateNumber = (this._viewStateNumber ?? 0) + 1;
    this.deckgl.setProps({
      initialViewState: { pitch: 0, bearing: 0, ...viewState, number: this._viewStateNumber },
    });
    if (notify) this.notifyViewStateChange(viewState, { force: true });
  }

  /**
   * Move the map so that some bounds fill the view.
   * @param {Array<number>} bounds  [xmin, xmax, ymin, ymax]
   * @param {Object} options
   * @param {number} options.duration  How long this takes, in milliseconds.
   */
  zoomToBounds(bounds, { duration = 1000 } = {}) {
    const { viewportWidth, viewportHeight } = getInitialViewportSize();
    const { zoomLevel, dataCenter } = calculateZoomLevel(bounds, viewportWidth, viewportHeight);
    this.setViewState({
      latitude: dataCenter[1],
      longitude: dataCenter[0],
      zoom: zoomLevel,
      transitionDuration: duration,
    });
  }

  /** Move the map so that the given points fill the view. */
  zoomToPoints(indices) {
    const { x, y } = this.pointData;
    const extent = (values, subset) => {
      let [min, max] = [Infinity, -Infinity];
      for (const i of subset) {
        min = Math.min(min, values[i]);
        max = Math.max(max, values[i]);
      }
      return [min, max];
    };
    const points = [...indices];
    if (points.length === 0) return;
    this._mapExtent ??= [x, y].map(values => extent(values, values.keys()));
    // Around a single point, show 5% of the map
    this.zoomToBounds([x, y].flatMap((values, axis) => {
      const [min, max] = extent(values, points);
      const [mapMin, mapMax] = this._mapExtent[axis];
      const pad = Math.max(0, 0.05 * (mapMax - mapMin) - (max - min)) / 2;
      return [min - pad, max + pad];
    }));
  }

  /** What readers have set in each widget that has a state, by widget id. */
  getWidgetStates() {
    return Object.fromEntries(
      Object.entries(this.widgets || {})
        .filter(([, widget]) => typeof widget.getState === 'function')
        .map(([id, widget]) => [id, widget.getState()])
    );
  }

  /** Set the state of widgets, as given by getWidgetStates; others stay as they are. */
  setWidgetStates(states) {
    for (const [id, state] of Object.entries(states)) {
      const widget = this.widgets && this.widgets[id];
      if (widget && typeof widget.setState === 'function') widget.setState(state);
    }
  }

  addPoints(pointData, {
    pointSize,
    pointOutlineColor = [250, 250, 250, 128],
    pointLineWidth = 0.001,
    pointHoverColor = [170, 0, 0, 187],
    pointLineWidthMaxPixels = 3,
    pointLineWidthMinPixels = 0.001,
    pointRadiusMaxPixels = 16,
    pointRadiusMinPixels = 0.2,
  }) {
    // Store point data for widget access
    this.pointData = pointData;

    // Parse out and reformat data for deck.gl
    const numPoints = pointData.x.length;
    const positions = new Float32Array(numPoints * 2);
    const colors = new Uint8Array(numPoints * 4);
    const variableSize = pointSize < 0;
    let sizes;
    if (variableSize) {
      sizes = new Float32Array(numPoints);
    } else {
      sizes = null;
    }

    // Populate the arrays
    for (let i = 0; i < numPoints; i++) {
      positions[i * 2] = pointData.x[i];
      positions[i * 2 + 1] = pointData.y[i];
      colors[i * 4] = pointData.r[i];
      colors[i * 4 + 1] = pointData.g[i];
      colors[i * 4 + 2] = pointData.b[i];
      colors[i * 4 + 3] = pointData.a[i];
      if (variableSize) {
        sizes[i] = pointData.size[i];
      }
    }
    this.originalColors = colors;
    this.selected = new Float32Array(numPoints).fill(1.0);
    this.pointSize = pointSize;
    this.pointOutlineColor = pointOutlineColor;
    this.pointLineWidth = pointLineWidth;
    this.pointHoverColor = pointHoverColor;
    this.pointLineWidthMaxPixels = pointLineWidthMaxPixels;
    this.pointLineWidthMinPixels = pointLineWidthMinPixels;
    this.pointRadiusMaxPixels = pointRadiusMaxPixels;
    this.pointRadiusMinPixels = pointRadiusMinPixels;

    let scatterAttributes = {
      getPosition: { value: positions, size: 2 },
      getFillColor: { value: colors, size: 4 },
      getFilterValue: { value: this.selected, size: 1 }
    };
    if (variableSize) {
      scatterAttributes.getRadius = { value: sizes, size: 1 };
    }

    this.pointLayer = new deck.ScatterplotLayer({
      id: 'dataPointLayer',
      data: {
        length: numPoints,
        attributes: scatterAttributes
      },
      getRadius: this.pointSize,
      getLineColor: this.pointOutlineColor,
      getLineWidth: this.pointLineWidth,
      highlightColor: this.pointHoverColor,
      lineWidthMaxPixels: this.pointLineWidthMaxPixels,
      lineWidthMinPixels: this.pointLineWidthMinPixels,
      radiusMaxPixels: this.pointRadiusMaxPixels,
      radiusMinPixels: this.pointRadiusMinPixels,
      radiusUnits: "common",
      lineWidthUnits: "common",
      autoHighlight: true,
      pickable: true,
      stroked: true,
      extensions: [new deck.DataFilterExtension({ filterSize: 1 })],
      filterRange: [-0.5, 1.5],
      filterSoftRange: [0.75, 1.25],
      updateTriggers: {
        getFilterValue: this.updateTriggerCounter  // We'll increment this to trigger updates
      },
      instanceCount: numPoints,
      parameters: {
        depthTest: false
      }
    });

    this.layers.push(this.pointLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  /**
   * Add a HexagonLayer for density heatmap visualization.
   *
   * The layer aggregates point positions into hexagonal bins and colors them
   * by count. Re-aggregation only occurs when the zoom crosses one of a fixed
   * number of threshold levels (not on every zoom event) for performance.
   *
   * @param {Object} pointData - The point data object (must have .x and .y arrays)
   * @param {Object} options
   * @param {number}   options.numZoomLevels   - Number of discrete zoom buckets (default 4)
   * @param {number}   options.minCount        - Minimum points in a hex before it is drawn (default 5)
   * @param {Array}    options.colorRange      - Array of [R,G,B] or [R,G,B,A] arrays for the color scale
   * @param {number}   options.baseRadius      - Hex radius in meters at the finest zoom bucket
   * @param {number}   options.coverage        - Hex coverage 0-1 (default 0.8)
   * @param {number}   options.opacity         - Layer opacity 0-1 (default 0.6)
   * @param {Array|null} options.zoomThresholds - Explicit zoom breakpoints (auto-computed if null)
   */
  addHexagonLayer(pointData, {
    numZoomLevels = 4,
    minCount = 5,
    colorRange = [[255, 255, 255, 0], [239, 243, 255], [189, 215, 231], [107, 174, 214], [49, 130, 189], [8, 81, 156]],
    baseRadius = 1000,
    coverage = 1.0,
    opacity = 0.6,
    zoomThresholds = null,
  }) {
    const numPoints = pointData.x.length;

    // Use a lightweight index range as data and read positions from the
    // existing typed arrays via getPosition, avoiding a full copy of all
    // point coordinates into N new [x,y] tuple arrays.
    const indexRange = { length: numPoints };
    this._hexPointData = indexRange;
    this._hexPositionX = pointData.x;
    this._hexPositionY = pointData.y;

    // Compute zoom thresholds
    const initialZoom = this.deckgl.props.initialViewState.zoom;
    if (zoomThresholds && zoomThresholds.length > 0) {
      this._hexZoomThresholds = zoomThresholds.slice().sort((a, b) => a - b);
    } else {
      // Auto-distribute thresholds across a reasonable zoom range
      const zoomMin = Math.max(initialZoom - 1, 0);
      const zoomMax = initialZoom + 4;
      const step = (zoomMax - zoomMin) / numZoomLevels;
      this._hexZoomThresholds = [];
      for (let i = 1; i <= numZoomLevels; i++) {
        this._hexZoomThresholds.push(zoomMin + step * i);
      }
    }

    // Compute radius for each zoom bucket.
    // baseRadius is the coarsest (top-level / most zoomed-out) hex size.
    // Each zoom level subdivides by a fixed factor ofsqrt(2), so more zoom
    // levels produce ever-finer hexagons at the bottom without changing
    // the top-level granularity.
    const HEX_STEP_FACTOR = Math.SQRT2; // sqrt(2) gives a nice visual progression of hex sizes across zoom levels
    const nBuckets = this._hexZoomThresholds.length + 1;
    this._hexRadii = new Array(nBuckets);
    for (let i = 0; i < nBuckets; i++) {
      // Bucket 0 = coarsest (baseRadius), each step down divides by HEX_STEP_FACTOR
      this._hexRadii[i] = baseRadius / Math.pow(HEX_STEP_FACTOR, i);
    }

    // Determine which zoom bucket we start in
    this._currentHexZoomBucket = this._getHexZoomBucket(initialZoom);
    const startRadius = this._hexRadii[this._currentHexZoomBucket];

    // Store hex config for later use
    this._hexMinCount = minCount;
    this._hexColorRange = colorRange;
    this._hexCoverage = coverage;
    this._hexBaseRadius = baseRadius;

    // Build the HexagonLayer
    // When minCount > 0 we need CPU aggregation with getColorValue to filter
    // sparse bins. We prepend a transparent entry to colorRange so bins with
    // value 0 are invisible.
    let hexLayerProps = {
      id: 'hexagonLayer',
      data: this._hexPointData,
      getPosition: (_, { index }) => [this._hexPositionX[index], this._hexPositionY[index]],
      radius: startRadius,
      coverage: coverage,
      opacity: opacity,
      extruded: false,
      colorScaleType: 'quantile',
      pickable: false,
    };

    if (minCount > 0) {
      // CPU aggregation path: return undefined for bins below threshold so
      // they are excluded from rendering entirely
      hexLayerProps.colorRange = colorRange;
      hexLayerProps.getColorValue = (points) => {
        return points.length >= minCount ? points.length : undefined;
      };
      hexLayerProps.gpuAggregation = false;
    } else {
      hexLayerProps.colorRange = colorRange;
      hexLayerProps.getColorWeight = 1;
      hexLayerProps.colorAggregation = 'COUNT';
      hexLayerProps.gpuAggregation = true;
    }

    this.hexagonLayer = new deck.HexagonLayer(hexLayerProps);

    // Store full props for recreation on zoom transitions (ensures
    // color domain is recomputed from scratch at each zoom level)
    this._hexLayerProps = hexLayerProps;

    this.layers.push(this.hexagonLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });

    // Set up zoom-bucketed re-aggregation listener
    this._setupHexZoomListener();
  }

  /**
   * Determine which zoom bucket a given zoom level falls into.
   * Bucket 0 = below first threshold (most zoomed out),
   * Bucket N = above last threshold (most zoomed in).
   */
  _getHexZoomBucket(zoom) {
    for (let i = 0; i < this._hexZoomThresholds.length; i++) {
      if (zoom < this._hexZoomThresholds[i]) return i;
    }
    return this._hexZoomThresholds.length;
  }

  /**
   * Register a view-state-change listener that re-aggregates the hex layer
   * only when the zoom crosses a bucket boundary.
   */
  _setupHexZoomListener() {
    let debounceTimer = null;
    const DEBOUNCE_MS = 150;

    this.onViewStateChange('hexZoom', (params) => {
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        const zoom = params.viewState.zoom;
        const newBucket = this._getHexZoomBucket(zoom);
        if (newBucket !== this._currentHexZoomBucket) {
          this._currentHexZoomBucket = newBucket;
          this._updateHexRadius(this._hexRadii[newBucket]);
        }
      }, DEBOUNCE_MS);
    });
  }

  /**
   * Recreate the hexagon layer with a new radius, forcing full
   * re-aggregation and color domain recomputation so the color scale
   * adapts to the count range at each zoom level.
   */
  _updateHexRadius(newRadius) {
    if (!this.hexagonLayer) return;

    const idx = this.layers.indexOf(this.hexagonLayer);
    if (idx === -1) return;

    // Build a brand-new layer so deck.gl recomputes aggregation
    // and color domain from scratch (clone may reuse cached state).
    const updatedLayer = new deck.HexagonLayer({
      ...this._hexLayerProps,
      radius: newRadius,
    });
    this.layers = [...this.layers.slice(0, idx), updatedLayer, ...this.layers.slice(idx + 1)];
    this.deckgl.setProps({ layers: this.layers });
    this.hexagonLayer = updatedLayer;
  }

  addEdges(edgeData, {
    edgeWidth = 0.05,
    edgeOpacity = 0.8,
  }) {
    const numEdges = edgeData.r.length;
    this.edgeWidth = edgeWidth;
    this.edgeOpacity = edgeOpacity;

    const sourcePosition = new Float32Array(numEdges * 2);
    const targetPosition = new Float32Array(numEdges * 2);
    const colors = new Uint8Array(numEdges * 4);

    let lineAttributes = {
      getSourcePosition: { value: sourcePosition, size: 2 },
      getTargetPosition: { value: targetPosition, size: 2 },
      getColor: { value: colors, size: 4 },
    };

    // Populate the arrays
    for (let i = 0; i < numEdges; i++) {
      sourcePosition[i * 2] = edgeData.x1[i];
      sourcePosition[i * 2 + 1] = edgeData.y1[i];
      targetPosition[i * 2] = edgeData.x2[i];
      targetPosition[i * 2 + 1] = edgeData.y2[i];
      colors[i * 4] = edgeData.r[i];
      colors[i * 4 + 1] = edgeData.g[i];
      colors[i * 4 + 2] = edgeData.b[i];
      colors[i * 4 + 3] = 180;
    }

    this.edgeLayer = new deck.LineLayer({
      id: 'edgeLayer',
      data: {
        length: numEdges,
        attributes: lineAttributes
      },
      getSourcePosition: d => [d.source.x, d.source.y],
      getTargetPosition: d => [d.target.x, d.target.y],
      getWidth: this.edgeWidth,
    });

    this.layers.push(this.edgeLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  async addLabels(labelData, {
    labelTextColor = d => [d.r, d.g, d.b],
    textMinPixelSize = 18,
    textMaxPixelSize = 36,
    textOutlineWidth = 8,
    textOutlineColor = [238, 238, 238, 221],
    textBackgroundColor = [255, 255, 255, 64],
    fontFamily = "Roboto",
    fontWeight = 900,
    labelFontWeights = null,
    lineSpacing = 0.95,
    textCollisionSizeScale = 3.0,
    noiseLabel = "Unlabelled",
    pickable = false,
  }) {

    const data = labelData.filter(d => d.label !== noiseLabel);
    this.labelTextColor = labelTextColor;
    this.textMinPixelSize = textMinPixelSize;
    this.textMaxPixelSize = textMaxPixelSize;
    this.textOutlineWidth = textOutlineWidth;
    this.textOutlineColor = textOutlineColor;
    this.textBackgroundColor = textBackgroundColor;
    this.fontFamily = fontFamily;
    this.fontWeight = fontWeight;
    this.lineSpacing = lineSpacing;
    this.textCollisionSizeScale = textCollisionSizeScale;

    const charactersByWeight = new Map();
    if (labelFontWeights) {
      for (const row of data) {
        const weight = labelFontWeights[row.layerIdx ?? 0];
        if (!charactersByWeight.has(weight)) charactersByWeight.set(weight, new Set());
        const chars = charactersByWeight.get(weight);
        for (const char of row.label || '') chars.add(char);
      }
      await loadLabelFonts(fontFamily, charactersByWeight);
      if (charactersByWeight.size === 1) {
        this.fontWeight = charactersByWeight.keys().next().value;
      }
    }

    const props = {
      id: 'labelLayer',
      data,
      pickable: pickable,
      getPosition: d => [d.x, d.y],
      getText: d => d.label,
      getColor: this.labelTextColor,
      getSize: d => d.size,
      sizeScale: 1,
      sizeMinPixels: this.textMinPixelSize,
      sizeMaxPixels: this.textMaxPixelSize,
      outlineWidth: this.textOutlineWidth,
      outlineColor: this.textOutlineColor,
      getBackgroundColor: this.textBackgroundColor,
      getBackgroundPadding: [15, 15, 15, 15],
      background: true,
      characterSet: "auto",
      fontFamily: this.fontFamily,
      fontWeight: this.fontWeight,
      lineHeight: this.lineSpacing,
      fontSettings: { "sdf": true },
      getTextAnchor: "middle",
      getAlignmentBaseline: "center",
      lineHeight: 0.95,
      elevation: 100,
      // CollideExtension options
      collisionEnabled: true,
      getCollisionPriority: d => d.collision_priority ?? d.size,
      collisionTestProps: {
        sizeScale: this.textCollisionSizeScale,
        sizeMaxPixels: this.textMaxPixelSize * 2,
        sizeMinPixels: this.textMinPixelSize * 2
      },
      extensions: [new deck.CollisionFilterExtension()],
      parameters: {
        depthTest: false
      }
    };
    this.labelLayer = charactersByWeight.size > 1
      ? MultiWeightTextLayer.create(props, labelFontWeights, charactersByWeight)
      : new deck.TextLayer(props);

    this.layers.push(this.labelLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  addBoundaries(boundaryData, { clusterBoundaryLineWidth = 0.5 }) {
    const numBoundaries = boundaryData.length;
    this.clusterBoundaryLineWidth = clusterBoundaryLineWidth;

    this.boundaryLayer = new deck.PolygonLayer({
      id: 'boundaryLayer',
      data: boundaryData,
      stroked: true,
      filled: false,
      getLineColor: d => [d.r, d.g, d.b, d.a],
      getPolygon: d => d.polygon,
      lineWidthUnits: "common",
      getLineWidth: d => d.size * d.size,
      lineWidthScale: this.clusterBoundaryLineWidth * 5e-5,
      lineJointRounded: true,
      lineWidthMaxPixels: 4,
      lineWidthMinPixels: 0.0,
      instanceCount: numBoundaries,
      parameters: {
        depthTest: false
      }
    });

    this.layers.push(this.boundaryLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  addMetaData(metaData, {
    tooltipFunction = ({ index }) => this.metaData.hover_text[index],
    onClickFunction = null,
    searchField = null,

  }) {
    this.metaData = metaData;
    this.tooltipFunction = tooltipFunction;
    this.onClickFunction = onClickFunction;
    this.searchField = searchField;

    // If hover_text is present, add a tooltip. With tap-to-inspect active
    // the hover tooltip stays mouse/pen-only; touch taps show the same
    // content in the tap-to-inspect card instead.
    if (this.metaData.hasOwnProperty('hover_text')) {
      this.deckgl.setProps({
        getTooltip: this._tapInspect
          ? this._tapInspect.wrapTooltip(this.tooltipFunction)
          : this.tooltipFunction,
      });
    }

    if (this.onClickFunction) {
      this.onClick('metaDataOnClick', (info, event) => {
        // With tap-to-inspect active, touch taps open the card and expose
        // on_click as its action button rather than firing it directly.
        if (this._tapInspect && this._tapInspect.shouldSuppressUserClick(info, event)) {
          return;
        }
        this.onClickFunction(info, event);
      });
    }

    //  if search is enabled, add search data array
    this._searchArrays.clear();
    if (this.searchField) {
      this.searchArray = this._getSearchArray(this.searchField);
    }
    const pendingSearches = [...this._pendingSearches.values()];
    this._pendingSearches.clear();
    pendingSearches.forEach(search => search());
    this._resolveMetaDataLoaded();
  }

  /** The values of a metadata column as text, in lower case unless caseSensitive. */
  _getSearchArray(field, caseSensitive = false) {
    const key = JSON.stringify([field, caseSensitive]);
    if (!this._searchArrays.has(key)) {
      const values = (this.metaData && this.metaData[field]) || [];
      this._searchArrays.set(key, Array.from(values, v => {
        const text = String(v ?? '');
        return caseSensitive ? text : text.toLowerCase();
      }));
    }
    return this._searchArrays.get(key);
  }

  /**
   * The points that match a search term.
   * @param {string} searchTerm
   * @param {Object} options
   * @param {Array<string>} options.fields  The metadata columns to search.
   * @param {string} options.match  "substring", "words" (each of them has to
   *   be in one of the columns) or "regex".
   * @param {boolean} options.caseSensitive
   * @throws {SyntaxError} If a regular expression is not valid.
   */
  findPoints(searchTerm, { fields, match = 'substring', caseSensitive = false }) {
    let matches;
    if (match === 'regex') {
      const pattern = new RegExp(searchTerm, caseSensitive ? '' : 'i');
      matches = texts => texts.some(text => pattern.test(text));
    } else {
      const term = caseSensitive ? searchTerm : searchTerm.toLowerCase();
      const parts = match === 'words' ? term.split(/\s+/).filter(Boolean) : [term];
      matches = texts => parts.every(part => texts.some(text => text.includes(part)));
    }
    // Regular expressions ignore the case themselves, as in \S and \s
    const arrays = fields.map(field => this._getSearchArray(field, caseSensitive || match === 'regex'));
    const indices = [];
    arrays[0].forEach((_, i) => {
      if (matches(arrays.map(array => array[i]))) indices.push(i);
    });
    return indices;
  }

  /**
   * Make a text input search the points. Does nothing if there is no such
   * input, or it is connected already.
   * @param {Object} options
   * @param {string} options.inputId  The id of the input; also the key of its
   *   selection, e.g. for addSelectionHandler.
   * @param {string} options.checkboxId  The id of the "Filter labels" checkbox,
   *   if any.
   * @param {string} options.countId  The id of an element that shows the
   *   number of results, if any.
   * @param {string} options.field  The metadata column to search.
   * @param {Array<string>} options.fields  Several columns to search, instead.
   * @param {string} options.match  How to search; see findPoints.
   * @param {boolean} options.caseSensitive
   * @param {number} options.minLength  Search only for texts this long.
   * @param {boolean} options.zoomToResults  Whether to move the map to them.
   * @returns {Object|undefined} Methods getState and setState.
   */
  connectSearch({
    inputId, checkboxId = null, countId = null, field = this.searchField, fields = [field],
    match = 'substring', caseSensitive = false, minLength = 1, zoomToResults = false,
  }) {
    const input = document.getElementById(inputId);
    if (!input || input.dataset.searchConnected) return;
    input.dataset.searchConnected = 'true';
    const checkbox = checkboxId && document.getElementById(checkboxId);
    const count = countId && document.getElementById(countId);
    const showResults = (indices, error) => {
      input.setCustomValidity(error || '');
      if (count) {
        const number = indices && indices.length;
        count.hidden = !indices && !error;
        count.textContent = error
          || `${number ? number.toLocaleString() : 'No'} result${number === 1 ? '' : 's'}`;
      }
      if (zoomToResults && indices) this.zoomToPoints(indices);
    };
    const search = () => this.searchText(input.value.length < minLength ? '' : input.value, {
      itemId: inputId,
      fields,
      match,
      caseSensitive,
      filterLabels: checkbox ? checkbox.checked : undefined,
      onResults: showResults,
    });
    if (input.value) this.loaded.then(search);
    let timer;
    input.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(search, 250);
    });
    if (checkbox) {
      checkbox.checked = false;
      checkbox.addEventListener('change', () => {
        if (inputId === this.searchItemId) this.filterLabelsOnSearch = checkbox.checked;
        search();
      });
    }
    return {
      getState: () => ({ query: input.value, filterLabels: Boolean(checkbox && checkbox.checked) }),
      setState: ({ query = '', filterLabels = false } = {}) => {
        clearTimeout(timer);
        input.value = query;
        if (checkbox) checkbox.checked = filterLabels;
        if (inputId === this.searchItemId) this.filterLabelsOnSearch = filterLabels;
        search();
      },
    };
  }

  /**
   * Let a histogram show the distribution of the selection. Each histogram
   * follows the selections made elsewhere, and keeps its own.
   */
  connectHistogram(histogramItem) {
    this.histogramItem = histogramItem;
    this.histogramItemId = histogramItem.state.chart.chartContainerId;
    this._histograms.set(this.histogramItemId, histogramItem);
  }

  addBackgroundImage(image, bounds) {
    this.imageLayer = new deck.BitmapLayer({
      id: 'imageLayer',
      bounds: bounds,
      image: image,
      parameters: {
        depthTest: false
      }
    });

    this.layers.push(this.imageLayer);
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  addDensityOverview(tilePyramids, fullBounds, crossfadeRange, pointSize, dataXRange, dataYRange, tileResolution, targetRadiusMin, targetLineWidthMin, fadeLevels = null) {
    // tilePyramids: { field: [ [level0_tiles], [level1_tiles], ... ] }
    //   each tile: { row, col, bounds: [left,bottom,right,top], image: uri }
    // fullBounds: [xmin, ymin, xmax, ymax] of the pyramid.
    // fadeLevels: [start, end] of the fade to points, in pyramid levels
    //   (level L is shown at native resolution at L), computed from how
    //   crowded the points are; null to time the fade by point size.
    this._densityTilePyramids = tilePyramids;
    this._densityFullBounds = fullBounds;
    this._densityTileResolution = tileResolution;
    this._densityOverviewTargetRadiusMin = targetRadiusMin;
    this._densityOverviewTargetLineWidthMin = targetLineWidthMin;
    this._densityOverviewLastT = null;
    this._densityOverviewSuppressed = false;
    this._densityCurrentField = "none";
    this._densityUserVisible = true;
    this._densityTileLayers = [];
    this._densityTileIndex = {};      // field -> [Map("row,col" -> tile) per level]
    this._densityImages = new Map();  // image uri -> { image, bytes, used, ready }
    this._densityClock = 0;
    this._densityImageBudget = 768 * 1024 * 1024;  // decoded bytes kept in memory
    this._densityLayerKey = null;
    this._densityRefreshQueued = false;

    const currentZoom = this.deckgl.viewManager
      ? this.deckgl.viewManager.getViewState().zoom
      : this.deckgl.props.initialViewState.zoom;

    // In deck.gl's MapView a degree of longitude spans 512 / 360 common
    // units, and one common unit is 2^zoom pixels.  Level L of the pyramid
    // has tileResolution * 2^L pixels across the longer data axis, so it is
    // shown at its native resolution at zoom levelZoom0 + L.
    const commonPerDegree = 512 / 360;
    const dataExtent = Math.max(dataXRange, dataYRange);
    this._densityLevelZoom0 = Math.log2(tileResolution / (commonPerDegree * dataExtent));

    // The overview stays fully opaque until the fade starts and is gone by
    // its end.  Without fadeLevels the fade ends when points (sized in common
    // units, so pointSize * 2^zoom pixels in radius) reach 2 pixels, and
    // lasts 2.5 zoom levels.  An explicit crossfadeRange sets its length.
    let fadeStart, fadeEnd;
    if (fadeLevels) {
      fadeStart = this._densityLevelZoom0 + fadeLevels[0];
      fadeEnd = this._densityLevelZoom0 + fadeLevels[1];
    } else {
      fadeEnd = Math.log2(2 / Math.max(pointSize, 1e-12));
      fadeStart = fadeEnd - 2.5;
    }
    if (crossfadeRange != null) fadeStart = fadeEnd - crossfadeRange;
    const crossfadeStart = Math.max(currentZoom, fadeStart);
    const crossfadeEnd = Math.max(fadeEnd, crossfadeStart + 0.5);
    this._densityOverviewConfig = { crossfadeStart, crossfadeEnd };

    const pyramid = tilePyramids["none"] || [];
    this._densityNumLevels = pyramid.length;
    // Width (in zoom levels) of the cross-dissolve between adjacent levels.
    this._densityLevelBlendWidth = this._densityNumLevels > 1 ? 0.3 : 0;
    this._densityCurrentLevel = 0;
    this._densityBlendLevel = null;

    // Keep the coarsest levels loaded: they are the fallback whenever the
    // tiles for the current zoom are still loading.
    for (const level of [0, 1]) {
      for (const tile of (pyramid[level] || [])) this._densityRequestImage(tile.image);
    }

    const viewState = this.deckgl.viewManager
      ? this.deckgl.viewManager.getViewState()
      : this.deckgl.props.initialViewState;
    this._updateDensityCrossfade(viewState);

    this.onViewStateChange('densityOverviewCrossfade', (params) => {
      this._updateDensityCrossfade(params.viewState);
    });
  }

  // The finest level whose tiles are not shown magnified at this zoom, and
  // the neighbouring level to blend with near a level change.
  _densityLevelsForZoom(zoom) {
    const n = this._densityNumLevels;
    const position = zoom - this._densityLevelZoom0;  // level L is native at L
    const clamp = (l) => Math.max(0, Math.min(n - 1, l));
    const level = clamp(Math.ceil(position));
    const halfBlend = this._densityLevelBlendWidth / 2;
    // Level k hands over to k + 1 at position k.
    const k = Math.round(position);
    if (halfBlend > 0 && k >= 0 && k < n - 1 && Math.abs(position - k) < halfBlend) {
      return { levelA: k, levelB: k + 1, blendT: 0.5 + (position - k) / this._densityLevelBlendWidth };
    }
    return { levelA: level, levelB: null, blendT: 0 };
  }

  _densityViewBounds(viewState) {
    const canvas = this.deckgl.canvas;
    const width = viewState.width || (canvas ? canvas.clientWidth : 1500);
    const height = viewState.height || (canvas ? canvas.clientHeight : 1000);
    const viewport = new deck.WebMercatorViewport({
      width, height,
      longitude: viewState.longitude,
      latitude: viewState.latitude,
      zoom: viewState.zoom,
      bearing: viewState.bearing || 0,
      pitch: viewState.pitch || 0,
    });
    const [x0, y0, x1, y1] = viewport.getBounds();
    // Include a margin so that panning shows already-loaded tiles.
    const mx = (x1 - x0) * 0.25, my = (y1 - y0) * 0.25;
    return [x0 - mx, y0 - my, x1 + mx, y1 + my];
  }

  // Tiles of the current field at *level* that intersect *bounds*.
  _densityVisibleTiles(level, bounds) {
    const field = this._densityTilePyramids[this._densityCurrentField]
      ? this._densityCurrentField : "none";
    const pyramid = this._densityTilePyramids[field] || [];
    if (!pyramid[level]) return [];
    let index = this._densityTileIndex[field];
    if (!index) index = this._densityTileIndex[field] = [];
    if (!index[level]) {
      index[level] = new Map(pyramid[level].map(t => [`${t.row},${t.col}`, t]));
    }
    const [xmin, ymin, xmax, ymax] = this._densityFullBounds;
    const n = 2 ** level;
    const tw = (xmax - xmin) / n, th = (ymax - ymin) / n;
    const clamp = (v) => Math.max(0, Math.min(n - 1, v));
    const c0 = clamp(Math.floor((bounds[0] - xmin) / tw));
    const c1 = clamp(Math.floor((bounds[2] - xmin) / tw));
    const r0 = clamp(Math.floor((bounds[1] - ymin) / th));
    const r1 = clamp(Math.floor((bounds[3] - ymin) / th));
    if (bounds[2] < xmin || bounds[0] > xmax || bounds[3] < ymin || bounds[1] > ymax) return [];
    const tiles = [];
    for (let r = r0; r <= r1; r++) {
      for (let c = c0; c <= c1; c++) {
        const tile = index[level].get(`${r},${c}`);
        if (tile) tiles.push(tile);
      }
    }
    return tiles;
  }

  // Start loading a tile image (if needed); returns its cache entry.
  _densityRequestImage(uri) {
    let entry = this._densityImages.get(uri);
    if (!entry) {
      entry = { image: null, bytes: 0, used: 0, ready: false };
      this._densityImages.set(uri, entry);
      const img = new Image();
      img.src = uri;
      img.decode().then(() => {
        entry.image = img;
        entry.bytes = img.naturalWidth * img.naturalHeight * 4;
        entry.ready = true;
        this._densityEvictImages();
        this._densityScheduleRefresh();
      }).catch((err) => {
        console.warn('Density overview tile failed to load:', uri, err);
        entry.ready = true;  // draw nothing for it rather than wait forever
        this._densityScheduleRefresh();
      });
    }
    entry.used = ++this._densityClock;
    return entry;
  }

  _densityTilesReady(tiles, load) {
    let ready = true;
    for (const tile of tiles) {
      const entry = load ? this._densityRequestImage(tile.image) : this._densityImages.get(tile.image);
      if (!entry || !entry.ready) ready = false;
    }
    return ready;
  }

  // Drop the least recently used decoded tiles beyond the memory budget,
  // keeping those currently drawn and the always-loaded coarse levels.
  _densityEvictImages() {
    let total = 0;
    for (const entry of this._densityImages.values()) total += entry.bytes;
    if (total <= this._densityImageBudget) return;
    const keep = new Set(this._densityTileLayers.map(l => l.props.image && l.props.image.src));
    for (const field of Object.keys(this._densityTilePyramids)) {
      for (const level of [0, 1]) {
        for (const tile of (this._densityTilePyramids[field][level] || [])) keep.add(tile.image);
      }
    }
    const entries = [...this._densityImages.entries()]
      .filter(([uri, e]) => e.ready && e.bytes > 0 && !keep.has(e.image.src) && !keep.has(uri))
      .sort((a, b) => a[1].used - b[1].used);
    for (const [uri, entry] of entries) {
      if (total <= this._densityImageBudget) break;
      total -= entry.bytes;
      this._densityImages.delete(uri);
    }
  }

  _densityScheduleRefresh() {
    if (this._densityRefreshQueued) return;
    this._densityRefreshQueued = true;
    requestAnimationFrame(() => {
      this._densityRefreshQueued = false;
      this._densityRefresh();
    });
  }

  // Choose and draw the overview tiles for the current view.  The tiles of
  // the level matching the zoom are drawn once all of those in view have
  // loaded; until then the finest level that is fully loaded stands in, so
  // the overview never disappears while tiles load.
  _densityRefresh() {
    const viewState = this._densityViewState;
    if (!viewState) return;
    const opacity = this._densityOpacity * (this._layerOpacityScale.densityOverviewLayer ?? 1);
    const plan = [];  // [level, tiles, opacity]

    if (!this._densityOverviewSuppressed && opacity > 0.003) {
      const bounds = this._densityViewBounds(viewState);
      const { levelA, levelB, blendT } = this._densityLevelsForZoom(viewState.zoom);
      const tilesA = this._densityVisibleTiles(levelA, bounds);
      const readyA = this._densityTilesReady(tilesA, true);
      let tilesB = [], readyB = false;
      if (levelB !== null) {
        tilesB = this._densityVisibleTiles(levelB, bounds);
        readyB = this._densityTilesReady(tilesB, true);
      }
      if (levelB !== null && readyA && readyB) {
        plan.push([levelA, tilesA, opacity * (1 - blendT)], [levelB, tilesB, opacity * blendT]);
      } else {
        const target = levelB !== null && blendT >= 0.5 ? levelB : levelA;
        const targetTiles = target === levelA ? tilesA : tilesB;
        if (this._densityTilesReady(targetTiles, false)) {
          plan.push([target, targetTiles, opacity]);
        } else {
          // Coarser levels first (they load quickly), then finer ones that
          // happen to be loaded already (e.g. just after zooming out).
          const order = [];
          for (let l = target - 1; l >= 0; l--) order.push(l);
          for (let l = target + 1; l < this._densityNumLevels; l++) order.push(l);
          for (const l of order) {
            const tiles = this._densityVisibleTiles(l, bounds);
            if (tiles.length && this._densityTilesReady(tiles, l < target)) {
              plan.push([l, tiles, opacity]);
              break;
            }
          }
        }
      }
    }

    const key = plan.map(([l, tiles, op]) =>
      `${l}:${op.toFixed(3)}:${tiles.map(t => t.image).join('|')}`).join(';')
      + `;${this._densityCurrentField};${this._densityUserVisible}`;
    if (key === this._densityLayerKey) return;
    this._densityLayerKey = key;

    const layers = [];
    for (const [level, tiles, op] of plan) {
      for (const tile of tiles) {
        const entry = this._densityImages.get(tile.image);
        if (!entry || !entry.image) continue;
        layers.push(new deck.BitmapLayer({
          id: `densityOverviewLayer_${this._densityCurrentField}_L${level}_R${tile.row}_C${tile.col}`,
          bounds: tile.bounds,
          image: entry.image,
          opacity: op,
          visible: this._densityUserVisible,
          parameters: { depthTest: false },
        }));
      }
    }
    this.layers = this.layers.filter(l => !l.id.startsWith('densityOverviewLayer_'));
    this.layers.push(...layers);
    this._densityTileLayers = layers;
    this._densityCurrentLevel = plan.length ? plan[0][0] : this._densityCurrentLevel;
    this._densityBlendLevel = plan.length > 1 ? plan[1][0] : null;
    this.layers.sort((a, b) => getLayerIndex(a) - getLayerIndex(b));
    this.deckgl.setProps({ layers: [...this.layers] });
  }

  // The view as the user has moved it.  viewManager.getViewState() without a
  // view id returns the initial view state, however far the map has moved.
  _currentViewState() {
    const manager = this.deckgl.viewManager;
    const viewport = manager && manager.getViewports()[0];
    return viewport
      ? manager.getViewState(viewport.id)
      : this.deckgl.props.initialViewState;
  }

  _updateDensityCrossfade(viewState) {
    if (!this._densityOverviewConfig) return;

    // While a selection (e.g. search results) is active the overview is
    // suppressed so that the selected points remain visible; skip crossfade
    // updates entirely until the selection is cleared.
    if (this._densityOverviewSuppressed) return;

    const { crossfadeStart, crossfadeEnd } = this._densityOverviewConfig;
    const zoom = viewState.zoom;
    const rawT = Math.max(0, Math.min(1, (zoom - crossfadeStart) / (crossfadeEnd - crossfadeStart)));
    // Apply easing (cubic in-out)
    const t = rawT < 0.5
      ? 4 * rawT * rawT * rawT
      : 1 - Math.pow(-2 * rawT + 2, 3) / 2;

    this._densityViewState = viewState;
    this._densityOpacity = 1 - t;
    // Tiles depend on the position as well as the zoom: refresh every time.
    this._densityRefresh();

    // Skip the point layer update if t hasn't changed meaningfully
    const quantized = Math.round(t * 200);
    if (quantized === this._densityOverviewLastT) return;
    this._densityOverviewLastT = quantized;

    // Update point layer opacity, radiusMinPixels, lineWidthMinPixels
    const origRadius = this._densityOverviewTargetRadiusMin;
    const origLineWidth = this._densityOverviewTargetLineWidthMin;
    const pointIdx = this.layers.indexOf(this.pointLayer);
    if (pointIdx !== -1) {
      const updatedPoints = this.pointLayer.clone({
        opacity: t * (this._layerOpacityScale.dataPointLayer ?? 1),
        radiusMinPixels: t * origRadius,
        lineWidthMinPixels: t * origLineWidth,
      });
      this.layers[pointIdx] = updatedPoints;
      this.pointLayer = updatedPoints;
    }

    this.deckgl.setProps({ layers: [...this.layers] });
  }

  _swapDensityOverviewImage(field) {
    if (!this._densityTilePyramids) return;
    this._densityCurrentField = field;
    this._densityLayerKey = null;
    this._densityRefresh();
  }

  async addSelectionHandler(callback, selectionKind = "lasso-selection") {
    if (selectionKind === "lasso-selection") {
      // The lasso selector is created once the points are loaded
      if (this.lassoSelector) {
        this.lassoSelector.registerSelectionHandler(callback);
      } else {
        this._pendingLassoHandlers.push(callback);
      }
    } else {
      if (!this.selectionCallbacks) {
        this.selectionCallbacks = {};
      }
      (this.selectionCallbacks[selectionKind] ??= []).push(callback);
    }
  }

  /** Call the handlers of one kind of selection with the points selected now. */
  _runSelectionCallbacks(selectionKind) {
    const callbacks = (this.selectionCallbacks && this.selectionCallbacks[selectionKind]) || [];
    if (callbacks.length === 0) return;
    const selectedIndices = Array.from(this.getSelectedIndices());
    for (const callback of callbacks) {
      callback(selectedIndices);
    }
  }

  highlightPoints(itemId) {
    const selectedIndices = this.dataSelectionManager.getSelectedIndices();
    const semiSelectedIndices = this.dataSelectionManager.getBasicSelectedIndices();
    const hasSelectedIndices = selectedIndices.size !== 0;
    const hasSemiSelectedIndices = semiSelectedIndices.size !== 0;
    const hasLassoSelection = this.dataSelectionManager.hasSpecialSelection();
    // There may be selections with no point in common, e.g. a search without
    // results. That is not the same as having no selection.
    const isEmptySelection = !hasSelectedIndices && this.dataSelectionManager.hasSelection();

    // Update selected array
    if (isEmptySelection) {
      this.selected.fill(0.0);  // all points dimmed
    } else if (hasLassoSelection) {
      if (hasSelectedIndices) {
        if (hasSemiSelectedIndices) {
          this.selected.fill(-1.0);
          for (let i of semiSelectedIndices) {
            this.selected[i] = 0.0;
          }
        } else {
          this.selected.fill(0.0);
        }
        for (let i of selectedIndices) {
          this.selected[i] = 1.0;
        }
      } else {
        this.selected.fill(1.0);
      }
    } else {
      if (hasSelectedIndices) {
        this.selected.fill(-1.0);
        for (let i of selectedIndices) {
          this.selected[i] = 1.0;
        }
      } else {
        this.selected.fill(1.0);
      }
    }
    // Increment update trigger
    this.updateTriggerCounter++;

    const sizeAdjust = 1 / (1 + (Math.sqrt(selectedIndices.size) / Math.log2(this.selected.length)));

    // When a density overview is active and there is an active selection
    // (e.g. search results) we must suppress the overview, which would
    // otherwise occlude the selected points when zoomed out, and force the
    // points to be fully visible regardless of the crossfade zoom state.
    const overviewActive = !!this._densityOverviewConfig;
    const suppressOverview = overviewActive && (hasSelectedIndices || isEmptySelection);
    const overviewSuppressionChanged =
      overviewActive && this._densityOverviewSuppressed !== suppressOverview;
    if (overviewActive) {
      this._densityOverviewSuppressed = suppressOverview;
    }

    const pointOpacityOverride = suppressOverview
      ? (this._layerOpacityScale.dataPointLayer ?? 1)
      : this.pointLayer.props.opacity;

    const updatedPointLayer = this.pointLayer.clone({
      data: {
        ...this.pointLayer.props.data,
        attributes: {
          ...this.pointLayer.props.data.attributes,
          getFilterValue: { value: this.selected, size: 1 }
        }
      },
      opacity: pointOpacityOverride,
      radiusMinPixels: hasSelectedIndices ? 2 * (this.pointRadiusMinPixels + sizeAdjust) : this.pointRadiusMinPixels,
      updateTriggers: {
        getFilterValue: this.updateTriggerCounter,
        radiusMinPixels: this.updateTriggerCounter,
      }
    });

    const idx = this.layers.indexOf(this.pointLayer);
    this.layers = [...this.layers.slice(0, idx), updatedPointLayer, ...this.layers.slice(idx + 1)];
    this.pointLayer = updatedPointLayer;

    // Hide or restore the density overview tile layers depending on whether
    // there is now an active selection to display.
    if (suppressOverview) {
      this._densityLayerKey = null;  // draw the tiles again afterwards, even in the same view
      for (let i = 0; i < this._densityTileLayers.length; i++) {
        const oldLayer = this._densityTileLayers[i];
        const layerIdx = this.layers.indexOf(oldLayer);
        if (layerIdx !== -1) {
          const updated = oldLayer.clone({ opacity: 0 });
          this.layers[layerIdx] = updated;
          this._densityTileLayers[i] = updated;
        }
      }
    }

    this.deckgl.setProps({
      layers: this.layers
    });

    // When the selection has just been cleared, restore the overview to the
    // appropriate crossfade state for the current zoom level.
    if (overviewActive && overviewSuppressionChanged && !suppressOverview) {
      this._densityOverviewLastT = null;
      this._updateDensityCrossfade(this._currentViewState());
    }

    // Update label visibility when search filter is active
    if (this.labelLayer) {
      const filteringSearch = this._searchFiltersLabels.get(itemId)
        && (hasSelectedIndices || isEmptySelection);
      if (!this._allLabelData) {
        this._allLabelData = this.labelLayer.props.data;
      }
      const filteredData = filteringSearch
        ? this._allLabelData.filter(d => d.relatedPoints && d.relatedPoints.some(i => selectedIndices.has(i)))
        : this._allLabelData;
      const updatedLabelLayer = this.labelLayer.clone({
        data: filteredData,
        updateTriggers: { data: this.updateTriggerCounter },
      });
      const labelIdx = this.layers.indexOf(this.labelLayer);
      if (labelIdx !== -1) {
        this.layers = [...this.layers.slice(0, labelIdx), updatedLabelLayer, ...this.layers.slice(labelIdx + 1)];
        this.deckgl.setProps({ layers: this.layers });
        this.labelLayer = updatedLabelLayer;
      }
    }

    // Update the histograms: each shows what is selected elsewhere.
    for (const [histogramId, histogram] of this._histograms) {
      if (itemId === histogramId) continue;
      const others = this.dataSelectionManager.getSelectedIndicesExcept(histogramId);
      const keepInteraction = this.dataSelectionManager.hasItem(histogramId);
      if (others !== null) {
        histogram.drawChartWithSelection(others, { keepInteraction });
      } else {
        histogram.removeChartWithSelection({ keepInteraction });
      }
    }

    this._emit(this._selectionListeners, 'selectionChange');
  }

  /**
   * Set the points selected by one control.
   * @param {Iterable<number>} selectedIndices
   * @param {string} selectionKind  The key of the control's selection.
   * @param {Object} options
   * @param {string|null} options.mode  How to combine with the control's
   *   previous selection; by default, the current selection mode.
   */
  addSelection(selectedIndices, selectionKind, { mode = null } = {}) {
    this.dataSelectionManager.addOrUpdateSelectedIndicesOfItem(selectedIndices, selectionKind, mode);
    this.highlightPoints(selectionKind);
    this._runSelectionCallbacks(selectionKind);
  }

  removeSelection(selectionKind) {
    this.dataSelectionManager.removeSelectedIndicesOfItem(selectionKind);
    this.highlightPoints(selectionKind);
    this._runSelectionCallbacks(selectionKind);
  }

  /** Remove every selection, and tell every selection handler. */
  clearSelections() {
    const kinds = new Set(this.dataSelectionManager.getItems());
    this.dataSelectionManager.clearAllSelections();
    this.highlightPoints();
    kinds.forEach(kind => this._runSelectionCallbacks(kind));
    if (this.lassoSelector && kinds.has(this.lassoSelectionItemId)) {
      this.lassoSelector.runSelectionCallbacks();
    }
  }

  getSelectedIndices() {
    return this.dataSelectionManager.getSelectedIndices();
  }

  refreshSelection() {
    this.highlightPoints();
  }

  /**
   * Select the points that match the search term.
   * @param {string} searchTerm  With an empty term, the selection is removed.
   * @param {Object} options
   * @param {string} options.itemId  The key of the selection.
   * @param {string} options.field  The metadata column to search.
   * @param {Array<string>} options.fields  Several columns to search, instead.
   * @param {string} options.match  How to search; see findPoints.
   * @param {boolean} options.caseSensitive
   * @param {boolean} options.filterLabels  Whether to hide the labels of
   *   clusters without results.
   * @param {function} options.onResults  Called with the points found, or null
   *   without a search term, or with null and a message if it is not valid.
   */
  searchText(searchTerm, {
    itemId = this.searchItemId,
    field = this.searchField,
    fields = [field],
    match = 'substring',
    caseSensitive = false,
    filterLabels = itemId === this.searchItemId && this.filterLabelsOnSearch,
    onResults = () => { },
  } = {}) {
    if (!this.metaData) {
      const options = { itemId, fields, match, caseSensitive, filterLabels, onResults };
      this._pendingSearches.set(itemId, () => this.searchText(searchTerm, options));
      return;
    }
    this._searchFiltersLabels.set(itemId, filterLabels);
    if (searchTerm === "") {
      this.removeSelection(itemId);
      onResults(null);
      return;
    }
    let selectedIndices;
    try {
      selectedIndices = this.findPoints(searchTerm, { fields, match, caseSensitive });
    } catch (error) {
      // While a regular expression is typed, the last results stay
      if (!(error instanceof SyntaxError)) throw error;
      onResults(null, 'Not a valid pattern');
      return;
    }
    // Results replace those of the previous keystrokes in any selection mode.
    this.addSelection(selectedIndices, itemId, { mode: 'replace' });
    onResults(selectedIndices);
  }

  recolorPoints(colorData, fieldName) {
    if (!this.hasOwnProperty(`${fieldName}Colors`)) {
      const numPoints = colorData[`${fieldName}_r`].length;
      const colors = new Uint8Array(numPoints * 4);
      for (let i = 0; i < numPoints; i++) {
        colors[i * 4] = colorData[`${fieldName}_r`][i];
        colors[i * 4 + 1] = colorData[`${fieldName}_g`][i];
        colors[i * 4 + 2] = colorData[`${fieldName}_b`][i];
        colors[i * 4 + 3] = colorData[`${fieldName}_a`][i];
      }
      this[`${fieldName}Colors`] = colors;
    }

    const updatedPointLayer = this.pointLayer.clone({
      data: {
        ...this.pointLayer.props.data,
        attributes: {
          ...this.pointLayer.props.data.attributes,
          getFillColor: { value: this[`${fieldName}Colors`], size: 4 }
        }
      },
      transitions: {
        getFillColor: {
          duration: 1500,
          easing: d3.easeCubicInOut
        }
      }
    });

    // Increment update trigger
    this.updateTriggerCounter++;

    const idx = this.layers.indexOf(this.pointLayer);
    this.layers = [...this.layers.slice(0, idx), updatedPointLayer, ...this.layers.slice(idx + 1)];
    this.deckgl.setProps({
      layers: this.layers
    });
    this.pointLayer = updatedPointLayer;
    this._swapDensityOverviewImage(fieldName);
    this._emit(this._pointColorsListeners, 'pointColorsChange');
  }

  resetPointColors() {
    const updatedPointLayer = this.pointLayer.clone({
      data: {
        ...this.pointLayer.props.data,
        attributes: {
          ...this.pointLayer.props.data.attributes,
          getFillColor: { value: this.originalColors, size: 4 }
        }
      },
      transitions: {
        getFillColor: {
          duration: 1500,
          easing: d3.easeCubicInOut
        }
      }
    });

    // Increment update trigger
    this.updateTriggerCounter++;

    const idx = this.layers.indexOf(this.pointLayer);
    this.layers = [...this.layers.slice(0, idx), updatedPointLayer, ...this.layers.slice(idx + 1)];
    this.deckgl.setProps({
      layers: this.layers
    });
    this.pointLayer = updatedPointLayer;
    this._swapDensityOverviewImage("none");
    this._emit(this._pointColorsListeners, 'pointColorsChange');
  }

  // Layer management methods for widgets
  setLayerVisibility(layerId, visible) {
    // Density overview tiles are controlled as a group; the flag also applies
    // to tiles created later as the view changes.
    if (layerId === 'densityOverviewLayer' && this._densityOverviewConfig) {
      this._densityUserVisible = visible;
      this._densityLayerKey = null;
      this._densityRefresh();
      return;
    }

    const layerMap = {
      'imageLayer': this.imageLayer,
      'dataPointLayer': this.pointLayer,
      'labelLayer': this.labelLayer,
      'boundaryLayer': this.boundaryLayer,
      'edgeLayer': this.edgeLayer,
      'hexagonLayer': this.hexagonLayer
    };

    const layer = layerMap[layerId];
    if (!layer) return;

    const idx = this.layers.indexOf(layer);
    if (idx === -1) return;

    const updatedLayer = layer.clone({ visible });
    this.layers = [...this.layers.slice(0, idx), updatedLayer, ...this.layers.slice(idx + 1)];
    this.deckgl.setProps({ layers: this.layers });

    // Update stored reference
    if (layerId === 'dataPointLayer') this.pointLayer = updatedLayer;
    else if (layerId === 'labelLayer') this.labelLayer = updatedLayer;
    else if (layerId === 'boundaryLayer') this.boundaryLayer = updatedLayer;
    else if (layerId === 'edgeLayer') this.edgeLayer = updatedLayer;
    else if (layerId === 'imageLayer') this.imageLayer = updatedLayer;
    else if (layerId === 'hexagonLayer') {
      this.hexagonLayer = updatedLayer;
      this._hexLayerProps = { ...this._hexLayerProps, visible }; // Update stored props for future radius-based re-creation
    }
  }

  setLayerOpacity(layerId, opacity) {
    // With a density overview, the opacity of these depends on the zoom
    if (this._densityOverviewConfig && ['densityOverviewLayer', 'dataPointLayer'].includes(layerId)) {
      this._layerOpacityScale[layerId] = opacity;
      if (this._densityOverviewSuppressed) {
        this.highlightPoints();
      } else {
        this._densityOverviewLastT = null;
        this._updateDensityCrossfade(this._currentViewState());
      }
      return;
    }

    const layerMap = {
      'imageLayer': this.imageLayer,
      'dataPointLayer': this.pointLayer,
      'labelLayer': this.labelLayer,
      'boundaryLayer': this.boundaryLayer,
      'edgeLayer': this.edgeLayer,
      'hexagonLayer': this.hexagonLayer
    };

    const layer = layerMap[layerId];
    if (!layer) return;

    const idx = this.layers.indexOf(layer);
    if (idx === -1) return;

    const updatedLayer = layer.clone({ opacity });
    this.layers = [...this.layers.slice(0, idx), updatedLayer, ...this.layers.slice(idx + 1)];
    this.deckgl.setProps({ layers: this.layers });

    // Update stored reference
    if (layerId === 'dataPointLayer') this.pointLayer = updatedLayer;
    else if (layerId === 'labelLayer') this.labelLayer = updatedLayer;
    else if (layerId === 'boundaryLayer') this.boundaryLayer = updatedLayer;
    else if (layerId === 'edgeLayer') this.edgeLayer = updatedLayer;
    else if (layerId === 'imageLayer') this.imageLayer = updatedLayer;
    else if (layerId === 'hexagonLayer') {
      this.hexagonLayer = updatedLayer;
      this._hexLayerProps = { ...this._hexLayerProps, opacity }; // Update stored props for future radius-based re-creation
    }
  }

  getLayerVisibility(layerId) {
    if (layerId === 'densityOverviewLayer' && this._densityOverviewConfig) {
      return this._densityUserVisible !== false;
    }
    const layerMap = {
      'imageLayer': this.imageLayer,
      'dataPointLayer': this.pointLayer,
      'labelLayer': this.labelLayer,
      'boundaryLayer': this.boundaryLayer,
      'edgeLayer': this.edgeLayer,
      'hexagonLayer': this.hexagonLayer
    };

    const layer = layerMap[layerId];
    return layer ? layer.props.visible !== false : true;
  }

  getLayerOpacity(layerId) {
    if (this._densityOverviewConfig && ['densityOverviewLayer', 'dataPointLayer'].includes(layerId)) {
      return this._layerOpacityScale[layerId] ?? 1.0;
    }
    const layerMap = {
      'imageLayer': this.imageLayer,
      'dataPointLayer': this.pointLayer,
      'labelLayer': this.labelLayer,
      'boundaryLayer': this.boundaryLayer,
      'edgeLayer': this.edgeLayer,
      'hexagonLayer': this.hexagonLayer
    };

    const layer = layerMap[layerId];
    return layer ? (layer.props.opacity !== undefined ? layer.props.opacity : 1.0) : 1.0;
  }
}
