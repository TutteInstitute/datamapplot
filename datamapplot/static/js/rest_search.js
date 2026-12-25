/**
 * RESTSearchWidget - Server-side search with configurable REST endpoint
 */
class RESTSearchWidget {
    constructor(containerId, config, datamap) {
        this.containerId = containerId;
        this.config = config;
        this.datamap = datamap;
        // Results are a selection of their own, combined with any others as usual.
        this.selectionKind = `rest-search-${containerId}`;
        
        // Debounce timer
        this.debounceTimer = null;
        
        // Current request controller for cancellation
        this.currentRequest = null;
        
        // Search state
        this.lastQuery = '';
        this.lastResults = [];
        
        this.initialize();
    }

    initialize() {
        const container = document.getElementById(this.containerId);
        if (!container) {
            console.error(`RESTSearchWidget: Container ${this.containerId} not found`);
            return;
        }

        this.render(container);
        this.attachEventListeners();
    }

    render(container) {
        container.innerHTML = `
            <div class="rest-search-widget">
                <div class="dmp-search">
                    <input
                        type="text"
                        class="rest-search-input"
                        placeholder="${escapeHtml(this.config.placeholder)}"
                        autocomplete="off"
                    />
                    <div class="rest-search-loading" style="display: none;"></div>
                    <button class="dmp-button icon rest-search-clear" style="display: none;" title="Clear search">${widgetIcons.close}</button>
                </div>
                ${this.config.show_result_count ? `
                    <div class="dmp-empty rest-search-results-info" style="display: none;">
                        <span class="rest-search-result-count"></span>
                    </div>
                ` : ''}
                <div class="dmp-text rest-search-error" style="display: none;"></div>
                <div class="dmp-list dmp-scroll rest-search-results" hidden></div>
            </div>
        `;
    }

    attachEventListeners() {
        const input = document.querySelector(`#${this.containerId} .rest-search-input`);
        const clearBtn = document.querySelector(`#${this.containerId} .rest-search-clear`);

        input.addEventListener('input', (e) => this.handleInput(e.target.value));
        clearBtn.addEventListener('click', () => this.clearSearch());
        
        const list = document.querySelector(`#${this.containerId} .rest-search-results`);
        list.addEventListener('click', (e) => {
            const row = e.target.closest('.dmp-row');
            if (row) this.datamap.zoomToPoints([Number(row.dataset.pointId)]);
        });

        // Enter key triggers immediate search (bypass debounce)
        input.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                clearTimeout(this.debounceTimer);
                this.performSearch(e.target.value);
            }
        });
    }

    handleInput(query) {
        // Clear previous timer
        clearTimeout(this.debounceTimer);
        
        // Show/hide clear button
        const clearBtn = document.querySelector(`#${this.containerId} .rest-search-clear`);
        clearBtn.style.display = query.length > 0 ? 'block' : 'none';

        // Clear search if query is empty
        if (query.length === 0) {
            this.clearResults();
            return;
        }

        // Check minimum length
        if (query.length < this.config.min_query_length) {
            this.hideLoading();
            this.hideError();
            return;
        }

        // Debounce the search
        this.debounceTimer = setTimeout(() => {
            this.performSearch(query);
        }, this.config.debounce_ms);
    }

    async performSearch(query) {
        this.cancelRequest();

        this.lastQuery = query;
        this.showLoading();
        this.hideError();

        const request = new AbortController();
        this.currentRequest = request;
        let timedOut = false;
        const timeoutId = setTimeout(() => {
            timedOut = true;
            request.abort();
        }, this.config.timeout_ms);

        try {
            const { url, options } = this.buildRequest(query);
            const response = await fetch(url, { ...options, signal: request.signal });

            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${response.statusText}`);
            }

            const data = await response.json();
            
            // Extract results using response_path
            const results = this.extractResults(data);
            
            // A newer search, or clearing it, makes these results stale
            if (this.currentRequest === request) this.handleResults(results);

        } catch (error) {
            if (this.currentRequest === request) {
                this.handleError(timedOut ? new Error('the request timed out') : error);
            }
        } finally {
            clearTimeout(timeoutId);
            if (this.currentRequest === request) {
                this.hideLoading();
                this.currentRequest = null;
            }
        }
    }

    cancelRequest() {
        const request = this.currentRequest;
        this.currentRequest = null;
        if (request) request.abort();
    }

    buildRequest(query) {
        const options = {
            method: this.config.http_method,
            headers: {
                'Content-Type': 'application/json',
                ...this.config.auth_headers
            }
        };

        const url = new URL(this.config.endpoint_url, window.location.href);
        if (this.config.http_method === 'POST') {
            options.body = JSON.stringify(this.fillTemplate(this.config.request_body_template, query));
        } else {
            // For GET, the template gives the URL parameters
            const params = this.fillTemplate(this.config.request_body_template, query);
            for (const [name, value] of Object.entries(params)) {
                url.searchParams.append(name, typeof value === 'object' ? JSON.stringify(value) : value);
            }
        }

        return { url: url.toString(), options };
    }

    /** Replace {query} in all strings of a (nested) template. */
    fillTemplate(template, query) {
        if (typeof template === 'string') return template.replaceAll('{query}', () => query);
        if (Array.isArray(template)) return template.map(item => this.fillTemplate(item, query));
        if (template && typeof template === 'object') {
            return Object.fromEntries(
                Object.entries(template).map(([key, value]) => [key, this.fillTemplate(value, query)])
            );
        }
        return template;
    }

    extractResults(data) {
        // Navigate through response_path to find results array
        const path = this.config.response_path.split('.');
        let current = data;
        
        for (const key of path) {
            if (current && typeof current === 'object' && key in current) {
                current = current[key];
            } else {
                console.warn(`Response path "${this.config.response_path}" not found in response`);
                return [];
            }
        }

        if (!Array.isArray(current)) {
            console.warn(`Response path "${this.config.response_path}" did not resolve to an array`);
            return [];
        }

        return current;
    }

    handleResults(results) {
        this.lastResults = results;

        this.showResults(results);

        // Extract point IDs from results
        const pointIds = results
            .map(result => result[this.config.id_field])
            .filter(id => id !== undefined && id !== null);

        if (pointIds.length === 0) {
            this.showError(this.config.no_results_text);
            this.updateResultCount(0);
            this.datamap.removeSelection(this.selectionKind);
            return;
        }

        // Update result count display
        this.updateResultCount(pointIds.length);

        this.datamap.addSelection(pointIds.map(Number), this.selectionKind, { mode: 'replace' });
        if (this.config.zoom_to_results) this.datamap.zoomToPoints(pointIds.map(Number));
    }

    /** List the first results, if there is a template for them. */
    showResults(results) {
        const list = document.querySelector(`#${this.containerId} .rest-search-results`);
        const { result_template: template, max_listed: maxListed, id_field: idField } = this.config;
        const rows = template ? results.filter(result => (result[idField] ?? null) !== null).slice(0, maxListed) : [];
        list.hidden = rows.length === 0;
        list.replaceChildren(...rows.map(result => {
            const row = document.createElement('div');
            row.className = 'dmp-row';
            row.dataset.pointId = result[idField];
            // Names may have dots, for values inside of others
            row.textContent = template.replace(/\{([^{}]+)\}/g, (_, path) => (
                path.split('.').reduce((value, key) => value?.[key], result) ?? ''
            ));
            return row;
        }));
    }

    getState() {
        return { query: document.querySelector(`#${this.containerId} .rest-search-input`).value };
    }

    setState({ query = '' } = {}) {
        document.querySelector(`#${this.containerId} .rest-search-input`).value = query;
        this.handleInput(query);
    }

    handleError(error) {
        console.error('REST Search error:', error);
        this.showError(this.config.error_text.replace('{error}', () => error.message));
        this.showResults([]);
        this.updateResultCount(0);
    }

    clearSearch() {
        const input = document.querySelector(`#${this.containerId} .rest-search-input`);
        input.value = '';
        this.clearResults();
        
        const clearBtn = document.querySelector(`#${this.containerId} .rest-search-clear`);
        clearBtn.style.display = 'none';
    }

    clearResults() {
        this.cancelRequest();
        this.lastQuery = '';
        this.lastResults = [];
        this.hideError();
        this.hideLoading();
        this.showResults([]);
        this.updateResultCount(0);
        this.datamap.removeSelection(this.selectionKind);
    }

    showLoading() {
        const loading = document.querySelector(`#${this.containerId} .rest-search-loading`);
        if (loading) loading.style.display = 'block';
    }

    hideLoading() {
        const loading = document.querySelector(`#${this.containerId} .rest-search-loading`);
        if (loading) loading.style.display = 'none';
    }

    showError(message) {
        const errorDiv = document.querySelector(`#${this.containerId} .rest-search-error`);
        if (errorDiv) {
            errorDiv.textContent = message;
            errorDiv.style.display = 'block';
        }
    }

    hideError() {
        const errorDiv = document.querySelector(`#${this.containerId} .rest-search-error`);
        if (errorDiv) {
            errorDiv.style.display = 'none';
        }
    }

    updateResultCount(count) {
        if (!this.config.show_result_count) return;
        
        const countSpan = document.querySelector(`#${this.containerId} .rest-search-result-count`);
        const infoDiv = document.querySelector(`#${this.containerId} .rest-search-results-info`);
        
        if (countSpan && infoDiv) {
            if (count > 0) {
                countSpan.textContent = `${count} result${count !== 1 ? 's' : ''} found`;
                infoDiv.style.display = 'block';
            } else if (this.lastQuery.length >= this.config.min_query_length) {
                // The message says so already
                infoDiv.style.display = 'none';
            } else {
                infoDiv.style.display = 'none';
            }
        }
    }
}
