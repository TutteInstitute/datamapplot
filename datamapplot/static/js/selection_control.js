/**
 * SelectionControl - UI for managing selection modes and selection groups
 */
class SelectionControl {
    constructor(container, datamap, options = {}) {
        this.container = container;
        this.datamap = datamap;
        this.selectionManager = datamap.dataSelectionManager;

        this.options = {
            showModes: options.showModes !== undefined ? options.showModes : true,
            showGroups: options.showGroups !== undefined ? options.showGroups : true,
            showClear: options.showClear !== undefined ? options.showClear : true,
            maxGroups: options.maxGroups || 10,
            modes: options.modes || ['replace', 'add', 'subtract', 'intersect'],
        };
        this.idSuffix = options.idSuffix || '';
        if (options.defaultMode) this.selectionManager.setSelectionMode(options.defaultMode);
        this.groupColors = new Map();
        for (const { name, indices, color } of options.groups || []) {
            this.selectionManager.selectionGroups.set(name, new Set(indices));
            if (color) this.groupColors.set(name, color);
        }

        this.render();
        this.attachEventListeners();
        datamap.onSelectionChange(`selectionControl${this.idSuffix}`, () => this.updateSaveButtonState());
    }

    render() {
        this.container.innerHTML = '';

        const { idSuffix } = this;
        const heading = document.createElement('div');
        heading.className = 'dmp-heading';
        heading.textContent = 'Selection Control';
        this.container.appendChild(heading);

        if (this.options.showClear) {
            const clearButton = document.createElement('button');
            clearButton.className = 'dmp-button selection-control-clear-button';
            clearButton.textContent = 'Clear';
            clearButton.title = 'Clear the selection';
            clearButton.id = `clear-selection-btn${idSuffix}`;
            heading.appendChild(clearButton);
        }

        if (this.options.showModes) {
            const modes = [
                { id: 'replace', label: 'Replace' },
                { id: 'add', label: 'Add' },
                { id: 'subtract', label: 'Remove' },
                { id: 'intersect', label: 'Intersect' }
            ].filter(({ id }) => this.options.modes.includes(id));
            const current = this.selectionManager.getSelectionMode();
            const section = document.createElement('div');
            section.className = 'dmp-section';
            section.innerHTML = `
                <div class="dmp-label">Mode</div>
                <div class="dmp-segments">${modes.map(({ id, label }) => `
                    <button class="dmp-button selection-mode-button${id === current ? ' active' : ''}"
                        data-mode="${id}" title="${label} selection mode">${widgetIcons[id]}${label}</button>`).join('')}
                </div>`;
            this.container.appendChild(section);
        }

        if (this.options.showGroups) {
            const section = document.createElement('div');
            section.className = 'dmp-section';
            section.innerHTML = `
                <div class="dmp-label">Groups</div>
                <div class="dmp-row">
                    <input type="text" id="group-name-input${idSuffix}" class="group-name-input"
                        placeholder="Name of the selection" maxlength="30">
                    <button id="save-group-btn${idSuffix}" class="dmp-button save-group-button" disabled>Save</button>
                </div>
                <div id="selection-groups-list${idSuffix}" class="dmp-list dmp-scroll selection-groups-list"></div>`;
            this.container.appendChild(section);
            this.renderGroupsList();
        }
    }

    renderGroupsList() {
        const groupsList = document.getElementById(`selection-groups-list${this.idSuffix}`);
        if (!groupsList) return;

        groupsList.innerHTML = '';

        const groups = this.selectionManager.getSelectionGroups();

        if (groups.length === 0) {
            groupsList.innerHTML = '<div class="dmp-empty">No saved groups</div>';
            return;
        }

        const colors = ['#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
            '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf'];
        groups.forEach((groupName, index) => {
            const row = document.createElement('div');
            row.className = 'dmp-row selection-group-item';
            row.classList.toggle('active', this.selectionManager.activeGroup === groupName);
            row.innerHTML = `
                <span class="dmp-swatch" style="background-color: ${escapeHtml(this.groupColors.get(groupName) || colors[index % colors.length])}"></span>
                <span class="dmp-grow group-label"></span>
                <span class="dmp-muted">${this.selectionManager.getGroupIndices(groupName).size}</span>
                <button class="dmp-button load-button" title="Load this selection group">Load</button>
                <button class="dmp-button icon danger delete-button" title="Delete this group">${widgetIcons.close}</button>`;
            row.querySelector('.group-label').textContent = groupName;
            row.querySelectorAll('button').forEach(button => { button.dataset.groupName = groupName; });
            groupsList.appendChild(row);
        });
    }

    attachEventListeners() {
        // Mode button clicks
        if (this.options.showModes) {
            const modeButtons = this.container.querySelectorAll('.selection-mode-button');
            modeButtons.forEach(button => {
                button.addEventListener('click', () => {
                    const mode = button.dataset.mode;
                    this.selectionManager.setSelectionMode(mode);

                    this.updateModeButtons();
                });
            });
        }

        // Clear button
        if (this.options.showClear) {
            const clearButton = document.getElementById(`clear-selection-btn${this.idSuffix}`);
            if (clearButton) {
                clearButton.addEventListener('click', () => {
                    this.datamap.clearSelections();
                    this.renderGroupsList();
                });
            }
        }

        // Group input and save button
        if (this.options.showGroups) {
            const groupInput = document.getElementById(`group-name-input${this.idSuffix}`);
            const saveButton = document.getElementById(`save-group-btn${this.idSuffix}`);

            if (groupInput && saveButton) {
                groupInput.addEventListener('input', () => this.updateSaveButtonState());

                groupInput.addEventListener('keypress', (e) => {
                    if (e.key === 'Enter' && !saveButton.disabled) {
                        this.saveGroup();
                    }
                });

                saveButton.addEventListener('click', () => {
                    this.saveGroup();
                });
            }

            // Delegate events for group actions
            const groupsList = document.getElementById(`selection-groups-list${this.idSuffix}`);
            if (groupsList) {
                groupsList.addEventListener('click', (e) => {
                    const loadButton = e.target.closest('.load-button');
                    const deleteButton = e.target.closest('.delete-button');

                    if (loadButton) {
                        const groupName = loadButton.dataset.groupName;
                        this.loadGroup(groupName);
                    } else if (deleteButton) {
                        const groupName = deleteButton.dataset.groupName;
                        this.deleteGroup(groupName);
                    }
                });
            }
        }
    }

    updateModeButtons() {
        const mode = this.selectionManager.getSelectionMode();
        this.container.querySelectorAll('.selection-mode-button').forEach(button => {
            button.classList.toggle('active', button.dataset.mode === mode);
        });
    }

    /** The mode, the groups with their points, and the group in use. */
    getState() {
        const { selectionManager } = this;
        return {
            mode: selectionManager.getSelectionMode(),
            groups: Object.fromEntries(selectionManager.getSelectionGroups().map(
                name => [name, [...selectionManager.getGroupIndices(name)]]
            )),
            activeGroup: selectionManager.activeGroup,
        };
    }

    setState({ mode, groups, activeGroup = null } = {}) {
        const { selectionManager } = this;
        if (mode) selectionManager.setSelectionMode(mode);
        this.updateModeButtons();
        if (groups) {
            selectionManager.selectionGroups = new Map(
                Object.entries(groups).map(([name, indices]) => [name, new Set(indices)])
            );
        }
        const previous = selectionManager.activeGroup;
        if (activeGroup) {
            this.loadGroup(activeGroup);
        } else if (previous !== null) {
            selectionManager.activeGroup = null;
            this.datamap.removeSelection(`group-${previous}`);
        }
        this.renderGroupsList();
    }

    saveGroup() {
        const groupInput = document.getElementById(`group-name-input${this.idSuffix}`);
        if (!groupInput) return;

        const groupName = groupInput.value.trim();
        if (!groupName) return;

        const currentSelection = this.selectionManager.getSelectedIndices();
        if (currentSelection.size === 0) {
            alert('No points selected to save as group');
            return;
        }

        const existingGroups = this.selectionManager.getSelectionGroups();
        if (existingGroups.includes(groupName)) {
            if (!confirm(`Group "${groupName}" already exists. Overwrite?`)) {
                return;
            }
        }

        if (existingGroups.length >= this.options.maxGroups && !existingGroups.includes(groupName)) {
            alert(`Maximum of ${this.options.maxGroups} groups allowed`);
            return;
        }

        this.selectionManager.saveSelectionAsGroup(groupName);
        groupInput.value = '';
        this.updateSaveButtonState();
        this.renderGroupsList();
    }

    loadGroup(groupName) {
        if (this.selectionManager.loadSelectionGroup(groupName)) {
            // The group replaces any selection, whatever the selection mode.
            this.datamap.addSelection(
                this.selectionManager.getGroupIndices(groupName), `group-${groupName}`, { mode: 'replace' }
            );
            this.renderGroupsList();
        }
    }

    deleteGroup(groupName) {
        if (confirm(`Delete group "${groupName}"?`)) {
            this.selectionManager.deleteSelectionGroup(groupName);
            if (this.selectionManager.hasItem(`group-${groupName}`)) {
                this.datamap.removeSelection(`group-${groupName}`);
            }
            this.renderGroupsList();
        }
    }

    // Allow external updates (e.g., when selection changes)
    updateSaveButtonState() {
        const saveButton = document.getElementById(`save-group-btn${this.idSuffix}`);
        const groupInput = document.getElementById(`group-name-input${this.idSuffix}`);
        if (saveButton && groupInput) {
            const hasSelection = this.selectionManager.getSelectedIndices().size > 0;
            const hasName = groupInput.value.trim().length > 0;
            saveButton.disabled = !(hasSelection && hasName);
        }
    }
}
