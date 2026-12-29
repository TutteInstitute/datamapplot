// Checks of widget behaviour, run inside the page of widget_behaviour.py by
// tests/widget_behaviour.spec.ts. Each check throws an error if it fails.
window.widgetChecks = (() => {
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => [...document.querySelectorAll(selector)];
  const same = (actual, expected, what) => {
    const [a, b] = [JSON.stringify(actual), JSON.stringify(expected)];
    if (a !== b) throw new Error(`${what}: got ${a.slice(0, 300)}, expected ${b.slice(0, 300)}`);
  };
  const ok = (value, what) => { if (!value) throw new Error(what); };
  // Wait for something that takes frames to happen: they are slow without a GPU
  const until = async (test, what) => {
    const start = performance.now();
    const map = datamap.deckgl.animationLoop;
    const mapStart = map.timeline.getTime();
    let frames = 0;
    let waiting = true;
    const count = () => { frames += 1; if (waiting) requestAnimationFrame(count); };
    requestAnimationFrame(count);
    try {
      while (!test()) {
        const time = performance.now() - start;
        // Whether the page gets frames, and whether the map still draws in them
        ok(time < 30000, `not in time: ${typeof what === 'function' ? what() : what} (${[
          `${frames} frames in ${Math.round(time)} ms`,
          `clock of the map: ${Math.round(map.timeline.getTime() - mapStart)} ms`,
          `WebGL context lost: ${Boolean(map.device?.isLost)}`,
          `error: ${map._error || 'none'}`,
        ].join(', ')})`);
        await wait(50);
      }
    } finally {
      waiting = false;
    }
  };
  const selected = () => [...datamap.getSelectedIndices()].map(Number).sort((a, b) => a - b);
  const where = (test) => [...Array(600).keys()].filter(test);
  const shown = () => {
    const values = [...datamap.selected];
    const top = Math.max(...values);
    return values.map((v, i) => [v, i]).filter(([v]) => v === top && v > 0).map(([, i]) => i);
  };
  const select = (indices, kind = datamap.lassoSelectionItemId) => {
    datamap.addSelection(indices, kind, { mode: 'replace' });
    if (kind === datamap.lassoSelectionItemId) datamap.lassoSelector.runSelectionCallbacks();
  };
  const type = async (selector, value) => {
    const input = $(selector);
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    await wait(400);
  };
  const button = (root, text) => {
    const found = [...$(root).querySelectorAll('button')].find((b) => b.textContent.trim().startsWith(text));
    ok(found, `no "${text}" button in ${root}`);
    return found;
  };

  // A drag of the pointer on the map, or a click for a single place
  const drag = (...places) => {
    const { canvas } = datamap.deckgl;
    const send = (type, [x, y], buttons) => canvas.dispatchEvent(new PointerEvent(type, {
      bubbles: true, cancelable: true, pointerId: 1, isPrimary: true, pointerType: 'mouse',
      button: type === 'pointermove' ? -1 : 0, buttons, clientX: x, clientY: y,
    }));
    send('pointerdown', places[0], 1);
    for (const place of places.slice(1)) send('pointermove', place, 1);
    send('pointerup', places[places.length - 1], 0);
  };
  const press = (key, options = {}, target = document.body) => (
    target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...options }))
  );
  const annotationWidget = () => {
    const widget = Object.values(datamap.widgets).find((w) => w.containerId === 'annotation-container');
    ok(widget, 'no annotation widget');
    return widget;
  };
  const write = (text, key) => {
    const field = $('.annotation-text-input');
    ok(field, 'no text field');
    field.value = text;
    press(key, {}, field);
    same($$('.annotation-text-input').length, 0, 'text fields left');
  };

  const checks = {
    'element ids are unique': async () => {
      const ids = $$('[id]').map((e) => e.id);
      same([...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))], [], 'duplicates');
    },

    'metadata is complete': async () => {
      const { metaData } = datamap;
      same(metaData.score[0], null, 'missing number');
      same(metaData.added[0], null, 'missing date');
      same(metaData.added[6], '2020-01-15', 'date');
    },

    'search selects matching points': async () => {
      await type('#text-search', 'topic 3');
      same(selected(), where((i) => i % 6 === 3), 'text search');
      await type('#text-search', '');
      same(selected(), [], 'cleared');
    },

    'a second search box has its own field, and combines with the first': async () => {
      await type('#text-search-2', '100');
      same(selected(), where((i) => String(i + 1000).includes('100')), 'number search');
      await type('#text-search', 'topic 3');
      same(selected(), where((i) => i % 6 === 3 && String(i + 1000).includes('100')), 'both');
      await type('#text-search', '');
      await type('#text-search-2', '');
      same(selected(), [], 'cleared');
    },

    'a search without results dims every point': async () => {
      await type('#text-search', 'no such text');
      same([...new Set(datamap.selected)], [0], 'selected');
      await type('#text-search', '');
      ok(datamap.selected.every((v) => v !== 0), 'nothing dimmed after clearing');
    },

    'search ignores the selection mode': async () => {
      datamap.dataSelectionManager.setSelectionMode('add');
      await type('#text-search', 'topic 3');
      await type('#text-search', 'topic 4');
      datamap.dataSelectionManager.setSelectionMode('replace');
      same(selected(), where((i) => i % 6 === 4), 'last search only');
      await type('#text-search', '');
    },

    'all selection handlers and listeners are called': async () => {
      const calls = [];
      datamap.addSelectionHandler((s) => calls.push(['a', s.length]), 'check');
      datamap.addSelectionHandler((s) => calls.push(['b', s.length]), 'check');
      datamap.onSelectionChange('check', () => calls.push(['changed']));
      select([1, 2, 3], 'check');
      datamap.removeSelection('check');
      datamap.offSelectionChange('check');
      select([1], 'check');
      datamap.removeSelection('check');
      same(calls.slice(0, 6), [['changed'], ['a', 3], ['b', 3], ['changed'], ['a', 0], ['b', 0]], 'calls');
      same(calls.length, 10, 'number of calls');
    },

    'the view state can be read and set': async () => {
      const before = datamap.getViewState();
      const seen = [];
      datamap.onViewStateChange('check', ({ viewState }) => seen.push(viewState.zoom));
      datamap.setViewState({ ...before, zoom: before.zoom + 1 });
      await wait(300);
      same(datamap.getViewState().zoom, before.zoom + 1, 'zoom');
      same(seen[0], before.zoom + 1, 'listener');
      datamap.setViewState(before, { notify: false });
      await wait(300);
      same(datamap.getViewState().zoom, before.zoom, 'restored');
    },

    'every histogram follows the selection': async () => {
      const histograms = $$('.d3histogram-container');
      same(histograms.length, 2, 'histograms');
      select(where((i) => i % 6 === 2));
      for (const h of histograms) {
        ok(h.querySelectorAll('.d3histogram-binFocus').length > 0, `${h.id} shows the selection`);
      }
      // With all points selected, the bars of the selection cover all others
      select(where(() => true));
      for (const h of histograms) {
        const [bins, selectedBins] = ['bin', 'binFocus'].map(
          (name) => [...h.querySelectorAll(`.d3histogram-${name}`)].map((e) => e.getAttribute('height'))
        );
        same(selectedBins, bins, `${h.id} heights`);
        ok(bins.some((height) => height > 0), `${h.id} has bars`);
      }
      datamap.clearSelections();
      for (const h of histograms) same(h.querySelectorAll('.d3histogram-binFocus').length, 0, `${h.id} cleared`);
    },

    'text is annotated once with Enter, and not with Escape': async () => {
      const widget = annotationWidget();
      const { length } = widget.annotations;
      widget.selectTool('text');
      drag([800, 500]);
      write('kept', 'Enter');
      same(widget.annotations.slice(length).map((a) => a.text), ['kept'], 'after Enter');
      widget.selectTool('text');
      drag([800, 600]);
      write('given up', 'Escape');
      same(widget.annotations.length, length + 1, 'after Escape');
      same(widget.tool, null, 'tool');
      widget.undo();
      same(widget.annotations.length, length, 'after undo');
    },

    'annotations are drawn, moved, resized, restyled and deleted': async () => {
      const widget = annotationWidget();
      const before = JSON.stringify(widget.annotations);
      const view = JSON.stringify(datamap.getViewState());
      widget.selectTool('rectangle');
      drag([700, 400], [750, 450], [800, 500]);
      const { selected } = widget;
      same(selected?.type, 'rectangle', 'drawn and selected');
      const corners = () => widget._handles(widget.annotations.at(-1)).slice(0, 2)
        .map(([, x, y]) => [Math.round(x), Math.round(y)]);
      same(corners(), [[700, 400], [800, 500]], 'drawn');
      drag([750, 400], [760, 420], [770, 430]);
      same(corners(), [[720, 430], [820, 530]], 'moved');
      drag([820, 530], [850, 560], [900, 600]);
      same(corners(), [[720, 430], [900, 600]], 'resized');
      same(JSON.stringify(datamap.getViewState()), view, 'view');
      $(`#${widget.containerId} .annotation-palette > :last-child`).click();
      same(widget.selected.strokeColor, widget.palette.at(-1), 'color');
      press('Delete');
      same(JSON.stringify(widget.annotations), before, 'deleted');
      for (let i = 0; i < 2; i++) press('z', { ctrlKey: true });
      same(corners(), [[720, 430], [900, 600]], 'undone');
      while (widget.undoStack.length) widget.undo();
      same(JSON.stringify(widget.annotations), before, 'all undone');
    },

    'annotation text is no HTML, and an opacity of 0 is kept': async () => {
      const widget = annotationWidget();
      const [note, circle] = widget.annotations;
      same($(`#${widget.containerId} .annotation-name`).textContent, note.text, 'name');
      same(circle.fillOpacity, 0, 'opacity');
      same(widget._read(JSON.parse(JSON.stringify(widget.annotations))), widget.annotations, 'read again');
    },

    'the map can be panned after a tool or the lasso was used': async () => {
      const widget = annotationWidget();
      const { controller } = datamap.deckgl.props;
      widget.selectTool('arrow');
      press('Shift');
      same(datamap.lassoSelector.selectionMode, false, 'lasso while drawing');
      same(datamap.deckgl.props.controller.dragPan, false, 'pan while drawing');
      press('Escape');
      datamap.lassoSelector.setSelectionMode(true);
      datamap.lassoSelector.setSelectionMode(false);
      const after = datamap.deckgl.props.controller;
      same([after.dragPan, after.scrollZoom], [true, controller.scrollZoom], 'controller');
    },

    'histogram bins select their points, and leave the other alone': async () => {
      const [first, second] = $$('.d3histogram-container');
      const bins = [...first.querySelectorAll('.d3histogram-bin')];
      const bar = bins[bins.length - 1].getBoundingClientRect();
      const target = first.querySelector('.d3histogram-interactioncontainer');
      const at = { bubbles: true, clientX: bar.x + bar.width / 2, clientY: bar.y + bar.height / 2 };
      target.dispatchEvent(new MouseEvent('mousemove', at));
      same(selected(), where((i) => i % 6 === 5 && i >= 6), 'points with the highest score');
      ok(second.querySelectorAll('.d3histogram-binFocus').length > 0, 'the other one follows');
      target.dispatchEvent(new MouseEvent('mouseleave', at));
      same(selected(), [], 'removed');
      same(datamap.dataSelectionManager.getItems(), [], 'no selection left');
    },

    'each topic tree expands on its own': async () => {
      const [first, second] = ['#topic-tree-body', '#topic-tree-body-2'].map((s) => $(s).parentElement);
      const open = (tree) => tree.querySelectorAll('.nested.active').length;
      const before = open(second);
      const expand = [...first.querySelectorAll('button')].find((b) => /expand/i.test(b.textContent + b.title + b.id + b.className));
      ok(expand, 'no expand button');
      const atFirst = open(first);
      expand.click();
      await wait(100);
      ok(open(first) !== atFirst, 'the first tree changes');
      same(open(second), before, 'the second does not');
    },

    'layer toggles leave layers as they are': async () => {
      const opacity = datamap.getLayerOpacity('dataPointLayer');
      for (const suffix of ['', '-2']) {
        const slider = $(`#layer-dataPointLayer-opacity${suffix}`);
        ok(slider, `slider${suffix}`);
        same(Math.round(slider.value), Math.round(Math.sqrt(opacity) * 100), `slider${suffix}`);
      }
    },

    'selection groups load in any mode, and can be deleted': async () => {
      const points = where((i) => i % 6 === 1);
      select(points);
      await type('#group-name-input', 'Ones');
      ok(!$('#save-group-btn').disabled, 'save is enabled');
      $('#save-group-btn').click();
      datamap.clearSelections();
      same(selected(), [], 'cleared');
      const control = Object.values(datamap.widgets).find((w) => w.loadGroup);
      datamap.dataSelectionManager.setSelectionMode('subtract');
      control.loadGroup('Ones');
      same(selected(), points, 'loaded');
      datamap.dataSelectionManager.setSelectionMode('replace');
      const confirmed = window.confirm;
      window.confirm = () => true;
      try { control.deleteGroup('Ones'); } finally { window.confirm = confirmed; }
      same(selected(), [], 'deleted');
    },

    'the legend tells categories of one colour apart': async () => {
      const options = $$('.color-map-option');
      options.find((o) => o.textContent.includes('Kind')).click();
      await wait(300);
      const legend = $$('.legend-item').filter((e) => e.offsetParent !== null || e.closest('[id*=legend]'));
      const swatch = $$('.legend-item').find((e) => e.dataset.label === 'two')?.querySelector('.color-swatch-box');
      if (swatch) {
        swatch.click();
        same(selected(), where((i) => i % 3 === 1), 'category "two"');
        swatch.click();
      } else {
        same(legend.length, 0, 'legend without items');
      }
      same(selected(), [], 'removed');
      options[0].click();
    },

    'samples show the selected text': async () => {
      const points = where((i) => i % 6 === 2);
      select(points);
      const texts = points.map((i) => `Item ${i} about topic 2`);
      for (const suffix of ['', '-2']) {
        const items = $$(`#selection-display${suffix} li`).map((e) => e.textContent);
        same(items.length, 5, `items${suffix}`);
        ok(items.every((t) => texts.includes(t)), `text${suffix}`);
      }
      $('#display-sample-clear-2').click();
      same(selected(), [], 'cleared');
    },

    'the word cloud keeps all words with an empty stop word list': async () => {
      select(where((i) => i % 6 === 2 && i < 30));
      await wait(1500);
      const words = $$('#word-cloud-container text').map((e) => e.textContent);
      ok(words.includes('about') && words.includes('topic'), `words: ${words}`);
      datamap.clearSelections();
      await wait(300);
      same(getComputedStyle($('#word-cloud-container')).display, 'none', 'hidden without selection');
    },

    'only the summary of the last selection is shown': async () => {
      const originalFetch = window.fetch;
      const requests = [];
      window.fetch = (url, options) => new Promise((resolve, reject) => {
        requests.push({ url: String(url), options, resolve });
        options.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')));
      });
      const reply = (request, json) => request.resolve(new Response(JSON.stringify(json), { status: 200 }));
      const claude = (text) => ({ content: [{ type: 'thinking', thinking: '' }, { type: 'text', text }] });
      try {
        $('#llm-api-key').value = 'test';
        $('#api-key').value = 'test';
        select([6, 7, 8]);
        same(requests.length, 2, 'a request each');
        select([12, 13]);
        same(requests.length, 4, 'and for the next selection');
        ok(requests[0].options.signal.aborted && requests[1].options.signal.aborted, 'first ones cancelled');
        for (const request of requests.slice(2)) {
          reply(request, request.url.includes('anthropic') ? claude('Second') : { text: 'Second' });
        }
        await wait(200);
        same([$('#llm-summary-output').textContent, $('#summary-container').textContent], ['Second', 'Second'], 'shown');
        const { messages } = JSON.parse(requests.find((r) => r.url.includes('anthropic')).options.body);
        ok(messages[0].content.includes('Item 7 about topic 1'), 'the prompt has the text');
        datamap.clearSelections();
        same(requests.length, 4, 'no request without selection');
      } finally {
        window.fetch = originalFetch;
        $('#llm-api-key').value = '';
        $('#api-key').value = '';
      }
    },

    'tags can have any name': async () => {
      const names = ['a-b', '<b>bold</b>'];
      for (const [k, name] of names.entries()) {
        select([10 * k, 10 * k + 1]);
        await type('#tag-input', name);
        $('#new-tag-button').click();
      }
      datamap.clearSelections();
      const items = $$('#tag-list .dmp-row');
      same(items.map((e) => e.querySelector('.dmp-grow').textContent), names, 'names');
      const colors = items.map((e) => getComputedStyle(e.querySelector('.dmp-swatch')).backgroundColor);
      same(colors, ['rgb(18, 52, 86)', 'rgb(18, 52, 86)'], 'colours repeat');
      items[0].querySelector('.dmp-swatch').click();
      same(selected(), [0, 1], 'tag selected');
      same(items.map((e) => e.style.opacity), ['1', '0.25'], 'other tag faded');
      items[0].querySelector('.dmp-swatch').click();
      same(datamap.dataSelectionManager.getItems(), [], 'no selection left');
      select([20, 21]);
      items[1].querySelector('.add-to-tag-button').click();
      datamap.clearSelections();
      items[1].querySelector('.dmp-swatch').click();
      same(selected(), [10, 11, 20, 21], 'points added to the tag');
      items[1].querySelector('.dmp-swatch').click();
    },

    'the table and the export download the selection': async () => {
      const originalDownload = handlerTools.download;
      const files = [];
      handlerTools.download = (content, type, name) => files.push({ content, type, name });
      const rowCount = () => $$('#data-table-container tbody tr').length;
      try {
        select([0, 1, 7]);
        for (let i = 0; i < 100 && rowCount() < 3; i++) await wait(100);
        same(rowCount(), 3, 'rows');
        button('#data-table-container', 'CSV').click();
        button('#data-table-container', 'JSON').click();
        $('#export-button').click();
      } finally {
        handlerTools.download = originalDownload;
      }
      same(files.map((f) => f.name), ['selection_data.csv', 'selection_data.json', 'selection_3_items.csv'], 'files');
      const rows = JSON.parse(files[1].content);
      same(rows.map((r) => [r.index, r.code, r.score, r.added]),
        [[0, 1000, null, null], [1, 1001, null, null], [7, 1007, 10, '2020-02-15']], 'JSON');
      ok(files[0].content.startsWith('index,'), 'CSV header');
      ok(files[0].content.includes('""window.injected = true""'), 'CSV quoting');
      datamap.clearSelections();
      await wait(200);
      same(rowCount(), 0, 'table emptied');
    },

    'statistics leave out missing values': async () => {
      select([0, 1, 7, 13]);
      const text = $('#stats-content').textContent.replace(/\s+/g, ' ');
      ok(/Number ?4 ?600/.test(text), `size: ${text.slice(0, 200)}`);
      ok(/score ?Selection ?All ?Mean ?10\.00/.test(text), `mean: ${text.slice(0, 600)}`);
      ok(/kind-1 ?3 ?75\.0%/.test(text), 'categories');
      datamap.clearSelections();
    },

    'the histogram handler compares with all points': async () => {
      select(where((i) => i % 6 === 2));
      const svg = '#histogram-svg-wrapper svg';
      same($$('#histogram-field-select option').map((o) => o.value), ['', 'code', 'added', 'kind'], 'fields to add');
      const mode = $('#histogram-mode-select');
      mode.value = 'small-multiples';
      mode.dispatchEvent(new Event('change'));
      const bars = $$(`${svg} rect.bar`).filter((e) => e.getAttribute('height') > 0);
      same(bars.length, 2, 'bars: one for each field, also for the constant one');
      ok($$(`${svg} rect.bar-global`).length > 1, 'overall distribution');
      select([1, 2, 3]);
      ok($(svg).textContent.includes('no values'), 'field without values in the selection');
      datamap.clearSelections();
    },

    'text is not interpreted as HTML': async () => {
      select(where((i) => i < 12));
      await wait(1500);
      datamap.clearSelections();
      await wait(200);
      ok(!window.injected, 'injected HTML ran');
    },

    // The browser's own look hides the text in dark mode (WebKit)
    'drop-downs are drawn in the colours of the theme': async () => {
      const selects = [...document.querySelectorAll('select')];
      ok(selects.length > 2, `${selects.length} drop-downs`);
      for (const select of selects) {
        const style = getComputedStyle(select);
        same(style.appearance, 'none', `appearance of ${select.id || select.name}`);
        ok(style.backgroundImage.includes('gradient'), `no arrow in ${select.id || select.name}`);
      }
    },
  };

  return {
    names: Object.keys(checks),
    ready: () => !!(window.datamap && datamap.metaData && datamap.labelData && datamap.lassoSelector
      && datamap.deckgl.viewManager && datamap.widgets && $('#topic-tree-body-2')),
    run: (name) => checks[name](),
    add: (more) => Object.assign(checks, more),
    tools: { wait, until, $, $$, same, ok, selected, where, select, type, button, shown },
  };
})();
