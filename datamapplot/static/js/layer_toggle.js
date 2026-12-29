/**
 * LayerToggle - UI for controlling visibility and opacity of map layers
 */
class LayerToggle {
    constructor(container, datamap, options = {}) {
        this.container = container;
        this.datamap = datamap;

        this.options = {
            layers: options.layers || [
                { id: 'imageLayer', label: 'Background' },
                { id: 'densityOverviewLayer', label: 'Density Overview' },
                { id: 'edgeLayer', label: 'Edges' },
                { id: 'dataPointLayer', label: 'Points' },
                { id: 'labelLayer', label: 'Labels' },
                { id: 'boundaryLayer', label: 'Cluster Boundaries' }
            ],
            showOpacity: options.showOpacity !== undefined ? options.showOpacity : true,
            heading: options.heading ?? 'Map Layers',
        };

        this.idSuffix = options.idSuffix || '';

        const layerIdsPresent = new Set((datamap.layers || []).map(
            // The density overview has a layer for each of its tiles
            layer => layer.id.startsWith('densityOverviewLayer') ? 'densityOverviewLayer' : layer.id
        ));
        const currentLayers = this.options.layers.filter((layer) => layerIdsPresent.has(layer.id))
        this.options.layers.forEach(layer => {
            if (!layerIdsPresent.has(layer.id) && options.warnMissing !== false) {
                console.warn(`LayerToggle: Layer with id "${layer.id}" not found in datamap. This layer will be ignored.`);
            }
        });
        this.options.layers = currentLayers;
        // What is not specified stays as it is in the map
        this.options.layers = this.options.layers.map(layer => ({
            ...layer,
            visible: layer.visible ?? datamap.getLayerVisibility(layer.id),
            opacity: layer.opacity ?? datamap.getLayerOpacity(layer.id),
        }));
        // Store layer states
        this.layerStates = new Map();
        this.options.layers.forEach(layer => {
            this.layerStates.set(layer.id, {
                visible: layer.visible,
                opacity: layer.opacity
            });
        });

        this.render();
        this.attachEventListeners();
        this.initializeLayers();
    }

    render() {
        this.container.innerHTML = '';

        const { idSuffix } = this;
        const slider = ({ id, label, opacity }) => `
            <input type="range" id="layer-${id}-opacity${idSuffix}" class="layer-opacity-slider"
                min="0" max="100" title="Opacity of ${escapeHtml(label)}" value="${
                    // Square root as setting it is quadratic
                    Math.sqrt(opacity) * 100}">
            <span id="layer-${id}-opacity-value${idSuffix}" class="dmp-muted opacity-value">${Math.round(opacity * 100)}%</span>`;
        this.container.innerHTML = `
            ${this.options.heading ? `<div class="dmp-heading">${escapeHtml(this.options.heading)}</div>` : ''}
            <div class="layers-list">${this.options.layers.map(layer => ({ ...layer, ...this.layerStates.get(layer.id) })).map(layer => `
                <div class="layer-item" data-layer-id="${layer.id}">
                    <input type="checkbox" id="layer-${layer.id}-visible${idSuffix}" ${layer.visible ? 'checked' : ''}>
                    <label for="layer-${layer.id}-visible${idSuffix}">${escapeHtml(layer.label)}</label>
                    ${layer.show_opacity ?? this.options.showOpacity ? slider(layer) : ''}
                </div>`).join('')}
            </div>`;
    }

    attachEventListeners() {
        this.options.layers.forEach(layer => {
            // Visibility checkbox
            const checkbox = document.getElementById(`layer-${layer.id}-visible${this.idSuffix}`);
            if (checkbox) {
                checkbox.addEventListener('change', (e) => {
                    this.setLayerVisibility(layer.id, e.target.checked);
                });
            }

            // Opacity slider
            const slider = document.getElementById(`layer-${layer.id}-opacity${this.idSuffix}`);
            const valueDisplay = document.getElementById(`layer-${layer.id}-opacity-value${this.idSuffix}`);

            if (slider && valueDisplay) {
                slider.addEventListener('input', (e) => {
                    const sliderValue = parseInt(e.target.value) / 100;
                    // Apply quadratic transform for better perceptual control
                    // This makes lower opacity values more responsive
                    const opacity = sliderValue * sliderValue;
                    valueDisplay.textContent = `${Math.round(opacity * 100)}%`;
                    this.setLayerOpacity(layer.id, opacity);
                });
            }
        });
    }

    initializeLayers() {
        // Apply the states that differ from the current ones to the datamap
        this.layerStates.forEach(({ visible, opacity }, layerId) => {
            if (visible !== this.datamap.getLayerVisibility(layerId)) {
                this.datamap.setLayerVisibility(layerId, visible);
            }
            if (opacity !== this.datamap.getLayerOpacity(layerId)) {
                this.datamap.setLayerOpacity(layerId, opacity);
            }
        });
    }

    setLayerVisibility(layerId, visible) {
        const state = this.layerStates.get(layerId);
        if (state) {
            state.visible = visible;
            this.datamap.setLayerVisibility(layerId, visible);
        }
    }

    setLayerOpacity(layerId, opacity) {
        const state = this.layerStates.get(layerId);
        if (state) {
            state.opacity = opacity;
            this.datamap.setLayerOpacity(layerId, opacity);
        }
    }

    getState() {
        return { layers: structuredClone(this.getAllLayerStates()) };
    }

    setState({ layers = {} } = {}) {
        for (const [layerId, { visible, opacity }] of Object.entries(layers)) {
            if (!this.layerStates.has(layerId)) continue;
            this.setLayerVisibility(layerId, visible);
            this.setLayerOpacity(layerId, opacity);
        }
        this.render();
        this.attachEventListeners();
    }

    getLayerState(layerId) {
        return this.layerStates.get(layerId);
    }

    getAllLayerStates() {
        return Object.fromEntries(this.layerStates);
    }
}
