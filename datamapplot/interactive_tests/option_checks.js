// Checks of widget options, run inside the page of widget_options.py by
// tests/widget_behaviour.spec.ts, after widget_checks.js, whose tools it uses.
window.widgetChecks = (({ tools }) => {
  const { wait, until, $, $$, same, ok, selected, where, type } = tools;
  const widget = (id) => {
    const found = datamap.widgets[id];
    ok(found, `no widget ${id}`);
    return found;
  };
  const text = (selector) => $(selector).textContent.replace(/\s+/g, ' ').trim();
  const clear = async () => {
    datamap.clearSelections();
    await type('#text-search', '');
    same(selected(), [], 'cleared');
  };
  const zoomed = (from, what) => until(
    () => datamap.getViewState().zoom > from,
    () => `${what}, from ${from} to ${datamap.getViewState().zoom}`,
  );
  // Its months: 100 points each, from January, but for 6 points without a date
  const cluster = (...numbers) => where((i) => numbers.includes(i % 6));
  const pointer = (element, kind, [x, y]) => {
    const r = element.getBoundingClientRect();
    element.dispatchEvent(new PointerEvent(kind, {
      bubbles: true, cancelable: true, pointerId: 1, clientX: r.left + x * r.width, clientY: r.top + y * r.height,
    }));
  };

  const checks = {
    'what is set in Python applies when the plot opens': async () => {
      const found = where((i) => i > 0 && `${i} ${i % 6} ${i + 1000}`.includes('3'));
      same(selected(), found.filter((i) => i >= 6 && [3, 4].includes(i % 6)), 'search, in April and May');
      same(text('#search-count'), `${found.length} results`, 'number of results');
      same(widget('colormap-selector').getState().colormap, 'kind', 'colormap');
      same(widget('d3histogram-2').getState().selection.map((d) => d.toISOString().slice(0, 10)), ['2020-04-01', '2020-06-01'], 'range');
      await clear();
    },

    'search finds words in several columns': async () => {
      await type('#text-search', '3 1003');
      same(selected(), [3], 'one word in each column');
      same(text('#search-count'), '1 result', 'number of results');
      await clear();
      ok($('#search-count').hidden, 'no number without a search');
    },

    'search takes regular expressions': async () => {
      const before = datamap.getViewState();
      await type('#text-search-2', '^Item (6|12) ');
      same(selected(), [6, 12], 'pattern');
      await zoomed(before.zoom + 1, 'zoomed to the results');
      await type('#text-search-2', '^item 6 ');
      same(selected(), [], 'case sensitive');
      same(text('#search-count-2'), 'No results', 'number of results');
      await type('#text-search-2', '^Item 6 (');
      same(text('#search-count-2'), 'Not a valid pattern', 'message');
      ok(!$('#text-search-2').validity.valid, 'marked as invalid');
      await type('#text-search-2', 'It');
      same(datamap.dataSelectionManager.hasSelection(), false, 'too short to search');
      ok($('#text-search-2').validity.valid, 'no longer invalid');
      datamap.setViewState(before);
      await clear();
    },

    'the topic tree opens, sorts, counts and selects': async () => {
      const tree = widget('topic-tree').container;
      same(tree.querySelectorAll('.unlabeled').length, 0, 'unlabelled topics');
      const counts = [...tree.querySelectorAll('.nested .nested .topic-tree-count')].map((e) => Number(e.textContent));
      same(counts, [90, 90, 90, 90, 90, 90], 'sizes');
      ok([...tree.querySelectorAll('.nested')].every((e) => e.offsetParent), 'both levels are open');
      same(tree.querySelector('.expand-all-btn').textContent, 'Collapse All', 'button');
      const label = [...tree.querySelectorAll('.topic-tree-label')].find((e) => e.textContent.trim() === 'Topic 2');
      const before = datamap.getViewState();
      label.click();
      same(selected(), cluster(2).filter((i) => i >= 60), 'points of the topic');
      ok(label.classList.contains('selected'), 'marked');
      same(datamap.getViewState(), before, 'does not zoom');
      label.click();
      same(selected(), [], 'deselected');
      label.click();
      datamap.clearSelections();
      ok(!label.classList.contains('selected'), 'unmarked when cleared elsewhere');
      const short = widget('topic-tree-2').container;
      same([...short.querySelectorAll('.topic-tree-label')].map((e) => e.textContent.trim()), ['Group A', 'Group B'], 'one level');
      same(short.querySelectorAll('.caret').length, 0, 'nothing to open');
    },

    'the histogram stacks categories': async () => {
      const chart = widget('d3histogram');
      const { container } = chart;
      same(container.querySelectorAll('.d3histogram-legend .dmp-swatch').length, 3, 'categories');
      ok(container.querySelector('.d3histogram-title').textContent === 'Score', 'title from the field');
      const total = [...container.querySelectorAll('.d3histogram-bin')]
        .reduce((sum, e) => sum + chart.yScale.invert(0) * e.getAttribute('height') / chart.height, 0);
      same(Math.round(total), 594, 'points with a score');
      const expected = cluster(3, 4).filter((i) => i >= 6);
      chart.setSelection([25, 45]);
      same(selected(), expected, 'range of values');
      const { selection } = chart.getState();
      chart.setState({});
      same(selected(), [], 'reset');
      chart.setState({ selection });
      same(selected(), expected, 'restored');
      await clear();
    },

    'the histogram can be resized': async () => {
      const { container, width } = widget('d3histogram');
      container.style.width = `${parseFloat(getComputedStyle(container).width) + 100}px`;
      const chart = widget('d3histogram');
      await until(() => Math.abs(chart.width - width - 100) < 20, () => `width: ${width}, then ${chart.width}`);
      same(Number(container.querySelector('svg').getAttribute('width')), chart.width + 33, 'drawing');
    },

    'the histogram compares percentages': async () => {
      const chart = widget('d3histogram-2');
      datamap.addSelection(cluster(1), 'check', { mode: 'replace' });
      const bars = [...chart.container.querySelectorAll('.d3histogram-binFocus')].map((e) => Number(e.getAttribute('height')));
      same(bars.filter((height) => height > 0).length, 1, 'bins');
      same(Math.round(Math.max(...bars)), Math.round(chart.height), 'all selected points are in one bin');
      ok(chart.container.textContent.includes('%'), 'unit');
      await clear();
    },

    'the legend lists and counts categories': async () => {
      const selector = widget('colormap-selector');
      selector.setState({ colormap: 'kind' });
      const items = $$('#legend-container .legend-item').filter((e) => e.offsetParent);
      same(items.map((e) => e.querySelector('.legend-count').textContent), ['300', '200'], 'numbers of points');
      ok(text('#legend-container').includes('and 1 more'), 'the rest');
      items[0].querySelector('.color-swatch-box').click();
      same(selected(), cluster(0, 2, 4), 'a category');
      const state = selector.getState();
      same(state.categories, ['kind-0'], 'state');
      selector.setState({ colormap: 'group', categories: ['B'] });
      same(selected(), cluster(3, 4, 5), 'given colours');
      ok(items.every((e) => e.style.opacity !== '0.25'), 'the other legend is reset');
      selector.setState(state);
      same(selected(), cluster(0, 2, 4), 'restored');
      selector.setState();
      same(selected(), [], 'reset');
    },

    'a range of the colorbar selects its points': async () => {
      const selector = widget('colormap-selector');
      const bar = () => $$('#legend-container .colorbar').find((e) => e.offsetParent);
      const drag = (from, to) => {
        // Synthetic pointers cannot be captured
        bar().setPointerCapture = () => { };
        pointer(bar(), 'pointerdown', [0.5, from]);
        pointer(bar(), 'pointermove', [0.5, to]);
        pointer(bar(), 'pointerup', [0.5, to]);
      };
      for (const name of ['Points', 'Added on', 'Row']) {
        selector.setState({ colormap: selector.colorMaps.find((c) => c.description === name).field });
        drag(0.5, 0);
        const expected = where((i) => (name === 'Row' ? i >= 300 : i >= 6 && i % 6 >= 3));
        const difference = expected.filter((i) => !datamap.getSelectedIndices().has(i)).length;
        // The middle of the bar is only exact to a pixel
        ok(difference <= 3 && Math.abs(selected().length - expected.length) <= 3, `${name}: ${selected().length} points`);
        drag(0.5, 0.5);
        same(selected(), [], `${name}: cleared by a click`);
      }
      const { range } = selector.getState();
      same(range, null, 'no range left');
      selector.setState();
    },

    'selection groups come from Python': async () => {
      const rows = $$('.selection-group-item');
      same(rows.length, 2, 'groups');
      same(rows[0].querySelector('.dmp-swatch').style.backgroundColor, 'rgb(18, 52, 86)', 'colour');
      same($$('.selection-mode-button').map((b) => [b.dataset.mode, b.classList.contains('active')]), [['add', true], ['subtract', false]], 'modes');
      rows[1].querySelector('.load-button').click();
      same(selected(), cluster(1), 'mask');
      const control = widget('selection-control');
      const state = JSON.parse(JSON.stringify(control.getState()));
      control.setState({ groups: { Other: [5] }, activeGroup: 'Other' });
      same(selected(), [5], 'other groups');
      control.setState(state);
      same(selected(), cluster(1), 'restored');
      same($$('.selection-group-item').length, 2, 'groups restored');
      await clear();
    },

    'layers have names and an order': async () => {
      const toggle = widget('layer-toggle');
      same($$('.layer-item label').map((e) => e.textContent), ['Names', 'Items'], 'names');
      ok(toggle.container.textContent.includes('Show'), 'heading');
      const state = toggle.getState();
      $('#layer-labelLayer-visible').click();
      same(datamap.getLayerVisibility('labelLayer'), false, 'hidden');
      toggle.setState(state);
      same(datamap.getLayerVisibility('labelLayer'), true, 'restored');
      ok($('#layer-labelLayer-visible').checked, 'the box is checked');
    },

    'the minimap shows the selection': async () => {
      const { canvas, ctx, viewportOverlay } = widget('minimap');
      ok(viewportOverlay.offsetWidth > 10, 'the part of the map in view');
      const ink = () => {
        const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
        let total = 0;
        for (let i = 3; i < data.length; i += 4) total += data[i];
        return total;
      };
      const before = ink();
      ok(before > 0, 'points');
      datamap.addSelection([1, 2, 3], 'check', { mode: 'replace' });
      await until(() => ink() < 0.5 * before, 'other points are faint');
      await clear();
      // Browsers may draw a canvas slightly differently once it has been read
      await until(() => Math.abs(ink() / before - 1) < 0.1, 'as before');
    },

    'the logo is a link': async () => {
      const link = $('#logo-container a');
      same([link.href, link.target, link.querySelector('img').alt], ['https://example.com/?a=1&b=2', '_blank', 'A "logo"'], 'link');
    },

    'REST search lists its results': async () => {
      const { fetch } = window;
      const search = widget('rest-search');
      try {
        window.fetch = async () => new Response(JSON.stringify({
          results: [5, 6, 7].map((id) => ({ id, title: `<b>${id}</b>`, author: { name: 'N' } })),
        }));
        await search.performSearch('query');
        same($$('.rest-search-results .dmp-row').map((e) => e.textContent), ['<b>5</b> by N', '<b>6</b> by N'], 'list');
        same(selected(), [5, 6, 7], 'points');
        window.fetch = async () => new Response('{"results": []}');
        await search.performSearch('query');
        same(text('.rest-search-error'), 'Nothing there', 'no results');
        ok($('.rest-search-results').hidden, 'no list');
      } finally {
        window.fetch = fetch;
        search.clearSearch();
      }
    },

    'samples have a template or several fields': async () => {
      // A selection as with the lasso, which the handlers follow
      tools.select([7]);
      await wait(200);
      same(text('#selection-display li'), '1007 kind-1 February 7', 'template');
      ok($('#selection-display li a[href="#7"]'), 'HTML in the metadata, where allowed');
      same(text('#selection-display-2 li'), '1007Points: 10.0', 'fields');
      const { zoom } = datamap.getViewState();
      $('#selection-display-2 li').click();
      await zoomed(zoom, 'zoomed to the point');
      tools.select([3]);
      await wait(200);
      same(text('#selection-display-2 li'), '1003', 'without missing values');
      await clear();
    },

    'the data table has labels, formats and an order': async () => {
      tools.select([7, 9, 5]);
      await wait(300);
      const cells = (row) => [...row.children].map((e) => e.textContent);
      same(cells($('#data-table-container .dataTables_scrollHead thead tr')), ['index', 'Code', 'Added on', 'link', 'kind'], 'headings');
      const rows = $$('#selection-table tbody tr').map(cells);
      same(rows.map((row) => row[1]), ['1009', '1007', '1005'], 'order');
      same(rows.map((row) => row[2]), ['17.04.2020', '15.02.2020', ''], 'dates');
      ok($('#selection-table a[href="#9"]'), 'links');
      await clear();
    },

    'statistics can be chosen': async () => {
      tools.select([1, 7, 9]);
      await wait(200);
      const content = text('#stats-content').replace(/ /g, '');
      ok(content.includes('PointsSelectionAllMedian20.00025.000Sum40.00014850.000Missing16'), content);
      ok(content.includes('Year(top2)PointsShare2020266.7%(missing)133.3%'), content);
      await clear();
    },

    'exports have the chosen columns': async () => {
      const { downloadTable } = handlerTools;
      let table = null;
      handlerTools.downloadTable = (contents, format) => { table = { ...contents, format }; };
      try {
        tools.select([6, 7]);
        await wait(200);
        $('#export-button').click();
      } finally {
        handlerTools.downloadTable = downloadTable;
      }
      same(table, { columns: ['index', 'Code', 'kind'], rows: [[6, 1006, 'kind-0'], [7, 1007, 'kind-1']], format: 'csv' }, 'table');
      await clear();
    },

    'tags can be given, loaded and restored': async () => {
      const tags = widget('tag');
      const state = JSON.parse(JSON.stringify(tags.getState()));
      same(state.tags.Start, [0, 1], 'indices');
      same(Object.values(state.tags)[1], cluster(2), 'mask');
      tags.importTags({ Start: [1, 5], More: [6] });
      same(tags.getState().tags.Start, [0, 1, 5], 'added to a tag');
      same($$('#tag-list > .dmp-row').length, 3, 'tags');
      let message = null;
      try { tags.importTags({ Bad: [600] }); } catch (error) { ({ message } = error); }
      ok(message, 'points that do not exist');
      same(Object.keys(tags.getState().tags).length, 3, 'nothing is added from such a file');
      tags.setState({ ...state, selected: ['Start'] });
      same(selected(), [0, 1], 'selected tag');
      tags.setState(state);
      same(tags.getState(), state, 'restored');
      same(selected(), [], 'no tag selected');
    },

    'the histogram handler has labels and formats': async () => {
      tools.select(cluster(1, 2, 3).filter((i) => i >= 6));
      await wait(200);
      same(text('.histogram-chips'), 'Month added', 'label');
      same($$('#histogram-field-select option').map((e) => e.textContent), ['Add a field…', 'Points'], 'fields to add');
      const labels = text('#histogram-svg-wrapper svg');
      ok(['Feb', 'Mar', 'Apr'].every((month) => labels.includes(month)), labels);
      const handler = widget('histogram');
      const state = handler.getState();
      handler.setState({ fields: ['score'], mode: 'overlaid' });
      ok(text('#histogram-svg-wrapper svg').includes('20.0'), 'number format');
      handler.setState(state);
      same(handler.getState(), state, 'restored');
      await clear();
    },

    'word clouds can use another column': async () => {
      tools.select(cluster(3));
      await wait(1500);
      same($$('#word-cloud-container svg text').map((e) => e.textContent), ['b'], 'words');
      await clear();
    },

    'the state of all widgets can be saved and restored': async () => {
      await type('#text-search', 'topic 4');
      widget('d3histogram').setSelection([35, 45]);
      widget('topic-tree').setState({ expanded: [] });
      const states = JSON.parse(JSON.stringify(datamap.getWidgetStates()));
      const points = selected();
      same(points, cluster(4).filter((i) => i >= 6), 'points');
      await clear();
      widget('topic-tree').setState({ expanded: states['topic-tree-2'].expanded });
      datamap.setWidgetStates(states);
      same(selected(), points, 'restored');
      same(JSON.parse(JSON.stringify(datamap.getWidgetStates())), states, 'same state');
      await clear();
    },

    'text is not interpreted as HTML': async () => {
      ok(!window.injected, 'injected HTML ran');
    },
  };

  return {
    names: Object.keys(checks),
    ready: () => !!(window.datamap && datamap.metaData && datamap.labelData && datamap.pointLayer
      && datamap.deckgl.viewManager && datamap.widgets && datamap.widgets['colormap-selector']
      && datamap.dataSelectionManager.hasSelection()),
    run: (name) => checks[name](),
    add: (more) => Object.assign(checks, more),
    tools,
  };
})(window.widgetChecks);
