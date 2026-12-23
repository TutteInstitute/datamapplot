// Helper to get the next nested list out of the topic tree.
var getNextSibling = function (elem, selector) {
    // Get the next sibling element
    var sibling = elem.nextElementSibling;

    // If there's no selector, return the first sibling
    if (!selector) return sibling;

    // If the sibling matches our selector, use it
    // If not, jump to the next sibling and continue the loop
    while (sibling) {
        if (sibling.matches(selector)) return sibling;
        sibling = sibling.nextElementSibling
    }
};

function formatTopicTreeButtonHtml(icon, labelId) {
    return `<button class="topic-tree-btn" data-label-id="${labelId}">${icon}</button>`;
}

class TopicTree {
    constructor(
        topicTreeContainer,
        datamap,
        buttons,
        icon,
        options = {
            title: "Topic Tree",
            maxWidth: "30vw",
            maxHeight: "42vh",
            fontSize: "12pt",
            colorBullets: false,
            resizable: true,
        }
    ) {
        this.container = topicTreeContainer;
        this.datamap = datamap;
        this.colorBullets = options.colorBullets;
        this.maxWidth = options.maxWidth;
        this.maxHeight = options.maxHeight;
        this.title = options.title;
        this.fontSize = options.fontSize;
        this.resizable = options.resizable !== false;
        this.initialDepth = options.initialDepth ?? 1;
        this.maxDepth = options.maxDepth ?? Infinity;
        this.sortBy = options.sortBy ?? null;
        this.showCounts = options.showCounts ?? false;
        this.hideUnlabelled = options.hideUnlabelled ?? false;
        this.onLabelClick = options.onLabelClick ?? 'zoom';
        // The key of the selection made by clicking on labels
        this.selectionKind = `topic-tree${options.idSuffix || ''}`;
        this.selectedLabelId = null;
        this.elements = datamap.labelData;
        this.rootLayerNo = Math.max(...datamap.labelData.map(e => e.layer_no));
        this.parentChildMap = this.buildParentChildMap();

        this.container.style.fontSize = this.fontSize;

        this.showHideButton = document.createElement('button');
        this.showHideButton.classList.add('topic-tree-close-btn');
        this.showHideButton.innerHTML = '<span class="dmp-chevron"></span>';
        this.container.appendChild(this.showHideButton);

        this.topicTreeContainer = document.createElement('div');
        this.header = document.createElement('div');
        this.header.classList.add('topic-tree-header');
        this.heading = document.createElement('h3');
        this.heading.textContent = this.title;
        this.expandAllBtn = document.createElement('button');
        this.expandAllBtn.classList.add('expand-all-btn');
        this.expandAllBtn.dataset.expanded = 'false';
        this.expandAllBtn.textContent = 'Expand All';

        this.header.appendChild(this.heading);
        this.header.appendChild(this.expandAllBtn);
        this.topicTreeContainer.appendChild(this.header);

        this.topicTreeBody = document.createElement('div');
        this.topicTreeBody.id = `topic-tree-body${options.idSuffix || ''}`;
        this.topicTreeBody.classList.add('topic-tree-body');
        this.topicTreeBody.style.maxWidth = this.maxWidth;
        this.topicTreeBody.style.maxHeight = this.maxHeight;
        this.topicTreeBody.innerHTML = this.buildTreeHtml(buttons, icon);
        this.topicTreeBody.style.textWrap = 'nowrap';
        this.topicTreeBody.style.overflowX = 'auto';
        this.topicTreeContainer.appendChild(this.topicTreeBody);

        this.container.appendChild(this.topicTreeContainer);

        this.spanCache = new Map();
        this.parentChainCache = new Map();
        this.setupCaretHandlers();
        this.setupLabelHandlers();
        this.setupExpandAllHandler();
        if (this.resizable) {
            this.setupResizeHandle();
        }
        this.setupShowHideHandler();
        this.initializeSpanCache();
        this.initializeParentChainCache();
        this.highlightElements(this.elements);
        datamap.onSelectionChange(this.selectionKind, () => {
            if (this.selectedLabelId && !datamap.dataSelectionManager.hasItem(this.selectionKind)) {
                this.markSelectedLabel(null);
            }
        });
    }

    buildParentChildMap() {
        const parentChildMap = new Map();

        // First, handle elements with actual parents
        this.elements.forEach(element => {
            const parentId = element.parent;
            if (!parentChildMap.has(parentId)) {
                parentChildMap.set(parentId, []);
            }
            parentChildMap.get(parentId).push(element);
        });

        const isUnlabelled = label => label.id.endsWith('-1');
        if (this.hideUnlabelled) {
            // One with labelled topics below it has to stay
            const hasLabel = label => !isUnlabelled(label) || (parentChildMap.get(label.id) || []).some(hasLabel);
            parentChildMap.forEach((children, id) => parentChildMap.set(id, children.filter(hasLabel)));
        }
        if (this.sortBy) {
            const compare = this.sortBy === 'size'
                ? (a, b) => this.getSize(b) - this.getSize(a)
                : (a, b) => String(a.label).localeCompare(String(b.label), undefined, { numeric: true });
            parentChildMap.forEach(children => children.sort(
                (a, b) => isUnlabelled(a) - isUnlabelled(b) || compare(a, b)
            ));
        }
        return parentChildMap;
    }

    /** The number of points of a topic. */
    getSize(label) {
        return (label.relatedPoints || []).length;
    }

    buildTreeHtml(buttons, icon, parentId = 'base', depth = 1) {
        const children = this.parentChildMap.get(parentId) || [];
        if (children.length === 0 || depth > this.maxDepth) return '';

        // The first level is always shown
        const isOpen = level => level > 1 && level <= this.initialDepth;
        const items = children.map(label => {
            const below = this.buildTreeHtml(buttons, icon, label.id, depth + 1);
            const marker = [
                label.lowest_layer || !below ? 'bullet' : 'caret',
                below && isOpen(depth + 1) ? 'caret-down' : '',
                label.id.endsWith('-1') ? 'unlabeled' : '',
            ].join(' ');
            const color = this.colorBullets ? ` style="color: rgb(${label.r}, ${label.g}, ${label.b});"` : '';
            const count = this.showCounts
                ? ` <span class="dmp-muted topic-tree-count">${this.getSize(label).toLocaleString()}</span>` : '';
            return `
                <li>
                    <span class="${marker}" data-element-id="${label.id}"${color}>
                    </span>${buttons ? formatTopicTreeButtonHtml(icon, label.id) : ''}
                    <span class="topic-tree-label" data-bounds="${JSON.stringify(label.bounds)}" data-label-id="${label.id}">
                        ${escapeHtml(label.label || label.id)}
                    </span>${count}
                    ${below}
                </li>`;
        });
        return `<ul class="nested${isOpen(depth) ? ' active' : ''}">${items.join('')}</ul>`;
    }

    setupLabelHandlers() {
        this.container.querySelectorAll('.topic-tree-label').forEach(label => {
            label.addEventListener('click', () => {
                const { bounds, labelId } = label.dataset;
                if (this.onLabelClick !== 'zoom') {
                    // Clicking on the selected topic again deselects it
                    const deselect = this.selectedLabelId === labelId;
                    this.selectLabel(deselect ? null : labelId);
                    if (deselect) return;
                }
                if (this.onLabelClick !== 'select') this.zoomToLabelBounds(JSON.parse(bounds), labelId);
            });
        });
    }

    zoomToLabelBounds(bounds, labelId) {
        this.datamap.zoomToBounds(bounds);
    }

    /** Select the points of a topic; null for none. */
    selectLabel(labelId) {
        const label = labelId && this.elements.find(element => element.id === labelId);
        this.markSelectedLabel(label ? labelId : null);
        if (label) {
            this.datamap.addSelection(label.relatedPoints || [], this.selectionKind, { mode: 'replace' });
        } else {
            this.datamap.removeSelection(this.selectionKind);
        }
    }

    markSelectedLabel(labelId) {
        this.selectedLabelId = labelId;
        this.container.querySelectorAll('.topic-tree-label').forEach(label => {
            label.classList.toggle('selected', label.dataset.labelId === labelId);
        });
    }

    /** The topics that are open, the selected one, and whether the tree is hidden. */
    getState() {
        return {
            expanded: [...this.container.querySelectorAll('.caret.caret-down')].map(caret => caret.dataset.elementId),
            selected: this.selectedLabelId,
            hidden: this.topicTreeContainer.hidden,
        };
    }

    setState({ expanded = [], selected = null, hidden = false } = {}) {
        // Hiding the tree also closes its topics
        if (hidden !== this.topicTreeContainer.hidden) this.showHideButton.click();
        this.container.querySelectorAll('.caret').forEach(caret => {
            this.setExpanded(caret, expanded.includes(caret.dataset.elementId));
        });
        this.updateExpandAllButton();
        if (selected !== this.selectedLabelId) this.selectLabel(selected);
    }

    setExpanded(caret, isExpanded) {
        caret.classList.toggle('caret-down', isExpanded);
        const nestedList = getNextSibling(caret, '.nested');
        if (nestedList) nestedList.classList.toggle('active', isExpanded);
    }

    /** The button expands the tree unless it is fully open. */
    updateExpandAllButton() {
        const isExpanded = this.container.querySelector('.caret') !== null
            && this.container.querySelector('.caret:not(.caret-down)') === null;
        this.expandAllBtn.dataset.expanded = String(isExpanded);
        this.expandAllBtn.textContent = isExpanded ? 'Collapse All' : 'Expand All';
    }

    initializeSpanCache() {
        this.spanCache.clear();
        this.container.querySelectorAll('[data-element-id]').forEach(span => {
            this.spanCache.set(span.dataset.elementId, span);
        });
    }

    initializeParentChainCache() {
        this.parentChainCache.clear();
        this.elements.forEach(element => {
            const chain = [];
            let current = element;
            while (current.parent) {
                chain.push(current.parent);
                current = this.elements.find(e => e.id === current.parent);
                if (!current) break;
            }
            this.parentChainCache.set(element.id, chain);
        });
    }

    highlightElements(elements) {
        // Clear all existing highlights first
        const highlightedElements = Array.from(this.container.querySelectorAll('.highlighted'));
        highlightedElements.forEach(el => el.classList.remove('highlighted'));

        elements.forEach(element => {
            this.highlightElementAndParents(element);
        });
    }

    highlightElementAndParents(element) {
        const elementSpan = this.spanCache.get(element.id);
        if (!elementSpan) return;

        // If this element is already highlighted, we can skip it and its entire parent chain
        if (elementSpan.classList.contains('highlighted')) return;

        elementSpan.classList.add('highlighted');

        // Use cached parent chain, but abort as soon as we hit a highlighted element
        const parentChain = this.parentChainCache.get(element.id);
        if (parentChain) {
            for (const parentId of parentChain) {
                const parentSpan = this.spanCache.get(parentId);
                if (!parentSpan) continue;

                // If we hit a highlighted parent, we can stop - its parents are already done
                if (parentSpan.classList.contains('highlighted')) break;

                parentSpan.classList.add('highlighted');
            }
        }
    }

    setupCaretHandlers() {
        this.container.querySelectorAll('.caret').forEach(caret => {
            caret.addEventListener('click', function () {
                this.classList.toggle('caret-down');
                const nestedList = getNextSibling(this, '.nested');
                if (nestedList) {
                    nestedList.classList.toggle('active');
                }
            });
        });
    }

    setupExpandAllHandler() {
        this.updateExpandAllButton();
        this.expandAllBtn.addEventListener('click', () => {
            const expand = this.expandAllBtn.dataset.expanded !== 'true';
            this.container.querySelectorAll('.caret').forEach(caret => this.setExpanded(caret, expand));
            this.updateExpandAllButton();
        });
    }

    setupResizeHandle() {
        this.resizer = makeResizable(this.topicTreeBody, {
            handleParent: this.topicTreeContainer,
            label: 'Resize topic tree',
            handleClass: 'topic-tree-resize-handle',
        });
        this.resizeHandle = this.resizer.handle;
    }

    resetSize() {
        if (this.resizer) this.resizer.reset();
    }

    setupShowHideHandler() {
        const container = this.container;
        const topicTreeBody = this.topicTreeBody;
        const header = this.header;
        const heading = this.heading;
        const expandAllBtn = this.expandAllBtn;
        const topicTreeContainer = this.topicTreeContainer;
        const resizeHandle = this.resizeHandle;
        this.showHideButton.addEventListener('click', function () {
            const hidden = topicTreeContainer.hidden;
            if (hidden) {
                $(topicTreeContainer).animate({ height: 'show', width: 'show', opacity: 'show' }, 250);
                topicTreeContainer.hidden = false;
                topicTreeBody.style.overflowX = 'auto';
                if (resizeHandle) resizeHandle.classList.remove('hidden');
                this.classList.remove('closed');
            } else {
                topicTreeBody.style.overflowX = 'hidden';
                if (resizeHandle) resizeHandle.classList.add('hidden');
                const carets = container.querySelectorAll('.caret');
                carets.forEach(caret => {
                    const nestedList = getNextSibling(caret, '.nested');
                    // Collapse all
                    caret.classList.remove('caret-down');
                    if (nestedList) {
                        nestedList.classList.remove('active');
                    }
                });
                expandAllBtn.textContent = 'Expand All';
                expandAllBtn.dataset.expanded = 'false';
                $(topicTreeContainer).animate({ height: 'hide', width: 'hide', opacity: 'hide' }, 250);
                topicTreeContainer.hidden = true;
                this.classList.add('closed');
            }
        });
    }
}