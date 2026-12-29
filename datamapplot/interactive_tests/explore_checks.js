// Checks of the filters, the details of points and stories, run inside the page
// of widget_explore.py by tests/widget_behaviour.spec.ts, after widget_checks.js,
// whose tools it uses.
window.widgetChecks = (({ tools }) => {
  const { wait, $, same, ok, selected, where, type, drag } = tools;
  const widget = (id) => {
    const found = datamap.widgets[id];
    ok(found, `no widget ${id}`);
    return found;
  };
  const text = (element) => element.textContent.replace(/\s+/g, ' ').trim();
  const [filter, more] = [() => widget('filter'), () => widget('filter-2')];
  const section = (panel, field) => panel.container.querySelector(`[data-field="${field}"]`);
  const clear = async () => {
    filter().setState({});
    more().setState({});
    datamap.clearSelections();
    await type('#text-search', '');
    same(selected(), [], 'cleared');
  };
  // Points of clusters 0 to 5; the first 6 points have no score and no date
  const cluster = (...numbers) => where((i) => numbers.includes(i % 6));
  const dated = (...numbers) => cluster(...numbers).filter((i) => i >= 6);
  const slide = async (panel, field, end, value) => {
    const input = section(panel, field).querySelectorAll('input[type="range"]')[end];
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    // Applied with the next frame, which may take a while without a GPU
    await new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve)));
  };
  const tick = (panel, field, label) => {
    const row = [...section(panel, field).querySelectorAll('.dmp-row')]
      .find((e) => text(e.querySelector('.dmp-grow')) === label);
    ok(row, `no ${label} in ${field}`);
    row.querySelector('input').click();
  };
  const values = (panel, field) => text(section(panel, field).querySelector('.filter-values'));
  const click = (index, { layer = 'dataPointLayer', pointerType = 'mouse' } = {}) => {
    const info = { picked: true, index, layer: { id: layer } };
    datamap.deckgl.props.onClick(info, { srcEvent: { pointerType, type: 'click' } });
  };
  const details = () => widget('point-detail');
  const story = () => widget('story');
  const near = (a, b, what, tolerance = 1e-3) => ok(Math.abs(a - b) < tolerance, `${what}: ${a}, not ${b}`);
  // The middle of the map as it is shown, in the coordinates of the page
  const middleOf = (points) => ['x', 'y'].map((axis) => (
    points.reduce((sum, i) => sum + datamap.pointData[axis][i], 0) / points.length
  ));

  const lasso = async (points) => {
    datamap.addSelection(points, datamap.lassoSelectionItemId, { mode: 'replace' });
    datamap.lassoSelector.runSelectionCallbacks();
    await wait(250);
  };
  const comparison = () => $('#compare-selection-container');
  const rows = () => [...comparison().querySelectorAll('tr')]
    .map((row) => [...row.children].map(text).join(' '));
  const compareWith = async (label) => {
    const select = comparison().querySelector('select');
    select.value = label;
    select.dispatchEvent(new Event('change'));
  };

  const checks = {
    'filters from Python apply when the plot opens': async () => {
      story().pause();
      same(selected(), dated(1, 2, 3, 4), 'from 10 to 45.5');
      same(filter().getState(), { filters: { score: [10, 45.5] } }, 'state');
      same(values(filter(), 'score'), '10 – 45.5', 'values');
      same(text(filter().status), '396 of 600 points', 'number of points');
      await clear();
      ok(filter().status.hidden && filter().clearButton.disabled, 'nothing to clear');
      same(values(filter(), 'score'), '0 – 50', 'whole range');
    },

    'sliders select a range': async () => {
      await slide(filter(), 'score', 0, 20 / filter().controls[0].field.step);
      same(selected(), dated(2, 3, 4, 5), 'from 20');
      same(filter().getState().filters.score, [20, null], 'open end');
      await slide(filter(), 'score', 1, 0);
      same(values(filter(), 'score'), '20', 'handles do not pass each other');
      same(selected(), dated(2), 'only 20');
      await clear();

      same(values(more(), 'year'), '2000 – 2005', 'years have no comma');
      same(values(more(), 'tiny'), '0 – 0.000005', 'small numbers have all digits');

      const days = filter().controls[1].field;
      same(days.n_steps, 155, 'a step for each day');
      await slide(filter(), 'added', 1, 31);
      same(values(filter(), 'added'), '15 Jan – 15 Feb', 'format');
      same(selected(), dated(0, 1), 'the last day counts');
      same(filter().getState().filters.added, [null, '2020-02-15'], 'dates');
      await clear();
    },

    'dates can be text, and have a time': async () => {
      same(values(more(), 'time'), '2020-03-01 10:30 – 2020-03-02 14:30', 'whole range');
      more().setState({ filters: { time: ['2020-03-01T12:30:00', '2020-03-02T10:30:00'] } });
      same(selected(), cluster(1, 2, 3), 'range');
      more().setState({ filters: { time: ['2020-03-02', null] } });
      same(selected(), cluster(3, 4, 5), 'from a day');
      await clear();
      ok(section(more(), 'constant').querySelector('input').disabled, 'nothing to choose');
      same(text(section(more(), 'empty')), 'emptyNo values', 'without values');
    },

    'categories can be ticked, and are counted': async () => {
      const counts = () => [...section(filter(), 'kind').querySelectorAll('.filter-count')].map(text);
      same(counts(), ['300', '200', '100'], 'all points');
      tick(filter(), 'kind', 'kind-0');
      same(selected(), cluster(0, 2, 4), 'one category');
      same(counts(), ['300', '200', '100'], 'not limited by the field itself');
      tick(filter(), 'kind', 'kind-1');
      same(selected(), cluster(0, 1, 2, 3, 4), 'two categories');
      filter().setState({ filters: { score: [25, null] } });
      same(counts(), ['99', '99', '99'], 'given the score');
      ok(section(more(), 'level').querySelector('.filter-count').hidden, 'no counts');
      tick(more(), 'level', '1');
      same(selected(), dated(4), 'together with the other widget');
      await clear();
    },

    'text can be searched for': async () => {
      await type('#filter-container [data-field="hover_text"] input', 'ITEM 59');
      same(selected(), [59, ...where((i) => i >= 590)], 'any case');
      datamap.addSelection(where((i) => i < 595), 'other');
      same(selected(), [59, 590, 591, 592, 593, 594], 'with another selection');
      await clear();
    },

    'filters replace their result in every selection mode': async () => {
      datamap.dataSelectionManager.setSelectionMode('subtract');
      filter().setState({ filters: { kind: ['kind-0'] } });
      filter().setState({ filters: { kind: ['kind-1'] } });
      same(selected(), cluster(1, 3), 'mode');
      datamap.dataSelectionManager.setSelectionMode('replace');
      filter().setState({ filters: { hover_text: 'nothing like this' } });
      same(text(filter().status), '0 of 600 points', 'no results');
      ok(datamap.dataSelectionManager.hasSelection(), 'no results are not all points');
      await clear();
    },

    'filters are reset when the selection is cleared elsewhere': async () => {
      tick(filter(), 'kind', 'kind-0');
      datamap.clearSelections();
      same(filter().getState(), { filters: {} }, 'state');
      ok(!section(filter(), 'kind').querySelector('input:checked'), 'nothing is ticked');
      tick(filter(), 'kind', 'kind-0');
      same(selected(), cluster(0, 2, 4), 'works again');
      filter().clearButton.click();
      same(datamap.dataSelectionManager.hasSelection(), false, 'cleared here');
    },

    'filters ignore a state that is not valid': async () => {
      filter().setState({ filters: { score: ['a', 1], kind: 'x', added: ['soon', null], hover_text: 5, other: [1] } });
      same(filter().getState(), { filters: {} }, 'state');
      same(datamap.dataSelectionManager.hasSelection(), false, 'selection');
    },

    'a click shows the details of a point': async () => {
      const { container } = details();
      ok(container.offsetParent === null, 'hidden without a point');
      click(8);
      ok(container.offsetParent !== null, 'shown');
      same(window.clicked, '1008', 'on_click works as well');
      same(text(container.querySelector('.point-detail-main')), 'Item 8 about topic 2', 'text');
      const rows = [...container.querySelectorAll('.dmp-field')].map(text);
      ok(rows.includes('score20') || rows.includes('score 20'), `rows: ${rows}`);
      ok(!rows.some((row) => /empty|picture|page/.test(row)), `rows to leave out: ${rows}`);
      ok(container.querySelector('img').src.startsWith('data:image/gif'), 'image');
      const link = container.querySelector('a');
      same([link.href, text(link), link.rel], ['https://example.com/?item=8', 'Read more', 'noopener noreferrer'], 'link');
      const other = widget('point-detail-2').container;
      same(text(other.querySelector('.dmp-text')), '1008 kind-0 March', 'template');
      const marked = datamap.layers.find(({ id }) => id === 'markedPointsLayer');
      same(marked.props.data, [8], 'marked on the map');
      click(3, { layer: 'labelLayer' });
      same(details().getState(), { point: 8 }, 'labels are not points');
    },

    'details have no unsafe addresses or HTML': async () => {
      click(1);
      const { container } = details();
      same(container.querySelectorAll('a, img').length, 0, 'links and images');
      click(11);
      same(widget('point-detail-2').container.querySelectorAll('img').length, 0, 'value in a template');
      ok(text(container).includes('<img src=x'), 'shown as text');
    },

    'details can be closed and restored': async () => {
      details().setState({ point: 9 });
      await wait(50);
      ok(text(details().container).includes('Item 9'), 'restored');
      details().setState({ point: 600 });
      await wait(50);
      same(details().getState(), { point: null }, 'no such point');
      details().show(9);
      details().closeButton.click();
      ok(details().container.offsetParent === null, 'closed');
      widget('point-detail-2').show(null);
      ok(text(widget('point-detail-2').container).includes('Click on a point'), 'hint in the drawer');
      ok(!datamap.layers.some(({ id }) => id === 'markedPointsLayer'), 'no longer marked');
    },

    'on touch screens, the card leads to the details': async () => {
      window.clicked = null;
      click(8, { pointerType: 'touch' });
      same([details().getState().point, window.clicked], [null, null], 'a tap only shows the card');
      await tapToInspect.show({ index: 8, picked: true }, {});
      const buttons = [...$('.tap-inspect-card').querySelectorAll('.tap-inspect-action')]
        .filter((e) => e.offsetParent);
      same(buttons.map(text), ['Open', 'Details', 'Template'], 'buttons');
      buttons[1].click();
      same(details().getState(), { point: 8 }, 'details');
      ok(!$('.tap-inspect-card').classList.contains('visible'), 'card is gone');
      details().show(null);
    },

    'a story goes through its views': async () => {
      const { container } = story();
      story().show(0);
      ok(text(container).includes('<img src=x'), 'plain text');
      same(selected(), dated(1, 2, 3, 4), 'filters as they were at first');
      ok(story().previousButton.disabled, 'no view before the first');
      story().nextButton.click();
      await wait(1300);
      same(text(container.querySelector('.dmp-heading')), 'One topic', 'name');
      ok(container.querySelector('.story-text em'), 'HTML');
      same(widget('colormap-selector').getState().colormap, widget('colormap-selector').colorMaps
        .find((c) => c.metadataField === 'score').field, 'colormap');
      const [x, y] = middleOf(cluster(4));
      near(datamap.getViewState().longitude, x, 'at the topic', 0.5);
      near(datamap.getViewState().latitude, y, 'at the topic', 0.5);
      story().nextButton.click();
      await wait(1300);
      same(selected(), dated(1, 4).filter((i) => `Item ${i} `.includes('Item 1')), 'search and filters');
      same($('#text-search').value, 'item 1', 'search box');
      same(filter().getState(), { filters: { added: ['2020-02-01', null] } }, 'instead of the first filter');
      same(more().getState(), { filters: { level: [1] } }, 'other widget');
      same(widget('colormap-selector').getState().colormap, 'none', 'colormap as it was');
      story().nextButton.click();
      ok(story().nextButton.disabled, 'no view after the last');
      ok(container.querySelector('.dmp-heading').offsetParent === null, 'without a name');
      same($('#text-search').value, '', 'no search');
      story().show(0);
      await wait(1300);
      near(datamap.getViewState().zoom, story().start.view.zoom, 'the whole map again');
      await clear();
    },

    'a view applies again after the map has been moved': async () => {
      story().show(3);
      await wait(1300);
      const before = datamap.getViewState();
      drag([800, 500], [780, 490], [740, 470], [700, 450], [650, 430]);
      await wait(1000);
      ok(Math.abs(datamap.getViewState().longitude - before.longitude) > 0.1, 'moved');
      story().show(3);
      await wait(1300);
      near(datamap.getViewState().longitude, before.longitude, 'back again');
      story().show(0);
      await wait(1200);
      await clear();
    },

    'a story plays by itself until the reader moves the map': async () => {
      const play = story();
      play.show(0);
      play.autoplay = 0.3;
      play.playButton.click();
      same(play.playButton.title, 'Pause', 'playing');
      await wait(450);
      same(play.getState(), { view: 1 }, 'second view');
      datamap.container.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
      await wait(500);
      same(play.getState(), { view: 1 }, 'stopped');
      play.playButton.click();
      await wait(1100);
      same([play.getState(), play.playButton.title], [{ view: 3 }, 'Play'], 'ends with the last view');
      play.show(0);
      await wait(1200);
      await clear();
    },

    'a link restores the page': async () => {
      const address = window.location.href;
      story().show(1);
      await wait(1200);
      filter().setState({ filters: { score: [40, null] } });
      await type('#text-search', 'item 1');
      const points = selected();
      const view = datamap.getViewState();
      const link = await widget('story-2').createLink();
      const own = await story().createLink();
      ok(link.startsWith(address.split('#')[0]), 'address');
      ok(/^#datamap=[\w-]+$/.test(new URL(own).hash), 'characters');
      story().show(0);
      await clear();
      await wait(1200);
      window.location.hash = new URL(own).hash;
      await wait(800);
      same(selected(), points, 'selection');
      same(filter().getState(), { filters: { score: [40, null] } }, 'filter');
      same(story().getState(), { view: 1 }, 'view of the story');
      near(datamap.getViewState().zoom, view.zoom, 'zoom');
      near(datamap.getViewState().longitude, view.longitude, 'place');
      window.history.replaceState(null, '', address);
      story().show(0);
      await wait(1200);
      await clear();
    },

    'links that are damaged do no harm': async () => {
      const address = window.location.href;
      const { warn } = console;
      console.warn = () => { };
      try {
        window.location.hash = '#datamap=zabc';
        await wait(300);
        same(text(story().message), 'This link cannot be read.', 'message');
        const bad = await story().constructor.encode({
          version: 1, step: 'length', view: { zoom: 'x' }, states: { filter: null, constructor: {}, 'point-detail': { point: 'x' }, nothing: 1 },
        });
        const before = datamap.getViewState();
        window.location.hash = `#datamap=${bad}`;
        await wait(300);
        same(datamap.getViewState(), before, 'view');
      } finally {
        console.warn = warn;
        window.history.replaceState(null, '', address);
      }
      same(story().getState(), { view: 0 }, 'step');
      await clear();
    },

    'the state of these widgets can be saved and restored': async () => {
      filter().setState({ filters: { kind: ['kind-1'], added: ['2020-02-10', '2020-03-20'], hover_text: 'item' } });
      more().setState({ filters: { level: [0, 1] } });
      details().show(7);
      const states = JSON.parse(JSON.stringify(datamap.getWidgetStates()));
      const points = selected();
      same(points, dated(1), 'points');
      await clear();
      details().show(null);
      delete states.story;
      datamap.setWidgetStates(states);
      await wait(50);
      same(selected(), points, 'restored');
      const again = JSON.parse(JSON.stringify(datamap.getWidgetStates()));
      delete again.story;
      same(again, states, 'same state');
      details().show(null);
      await clear();
    },

    'widgets are upright and have room for their text': async () => {
      for (const id of ['title', 'filter', 'colormap-selector', 'story']) {
        let flips = 0;
        for (let e = $(`#${id}-container`); e; e = e.parentElement) {
          const { transform } = getComputedStyle(e);
          if (transform !== 'none' && new DOMMatrix(transform).d < 0) flips++;
        }
        same(flips % 2, 0, `${id} upside down`);
      }
      for (const label of filter().container.querySelectorAll('.dmp-grow')) {
        ok(label.clientWidth > 60, `width of ${text(label)}: ${label.clientWidth}`);
      }
    },

    'comparison shows what sets points apart': async () => {
      await clear();
      await lasso(cluster(5));
      same(rows().slice(0, 1), ['Words Selected Nearby'], 'compared with the nearby points first');
      await compareWith('All');
      ok(text(comparison()).includes('100 points, and 500 to compare with'), 'number of points');
      same(rows().slice(0, 1), ['Words Selected Others'], 'heading of the words');
      same(rows().slice(1, 7).sort(), ['img', 'injected', 'onerror', 'src', 'true', 'window'].map((word) => `${word} 100% 0%`), 'words');
      same(rows().slice(7), [
        'Metadata Selected Others', 'Score (median) 50 20', 'Time (median) 2020-03-02 2020-03-01', 'Level: 2 100% 20%',
      ], 'metadata');
      const examples = [...comparison().querySelectorAll('.dmp-list .dmp-row')];
      same(examples.length, 6, 'number of examples');
      ok(examples.every((row) => /^Item \d+ about topic 5$/.test(text(row))), 'examples');
      examples[0].click();
      same(datamap._markedPoints.get('compare-selection'), [Number(text(examples[0]).split(' ')[1])], 'marked');
      examples[0].click();
      same(datamap._markedPoints.get('compare-selection'), [], 'no longer marked');
      await clear();
      await wait(200);
      same(getComputedStyle(comparison()).display, 'none', 'hidden without a selection');
    },

    'comparison narrows the selection': async () => {
      await lasso(cluster(3, 5));
      await compareWith('All');
      const row = (name) => [...comparison().querySelectorAll('tbody tr')].find((e) => text(e.firstChild) === name);
      row('img').click();
      same(selected(), cluster(5), 'points with a word');
      same(row('img').querySelector('button').getAttribute('aria-pressed'), 'true', 'pressed');
      row('Level: 0').click();
      same(selected(), cluster(3), 'points of a category');
      same(comparison().querySelectorAll('tr.active').length, 1, 'one at a time');
      row('Level: 0').click();
      same(selected(), cluster(3, 5), 'all of them again');
      row('img').click();
      await lasso(cluster(3));
      same(selected(), cluster(3), 'not applied to the next selection');
      row('Level: 0').click();
      await type('#text-search', 'Item 1');
      ok(!datamap.dataSelectionManager.hasItem('compare-selection'), 'not applied after a search');
      await clear();
    },

    'comparison with groups, and without differences': async () => {
      datamap.dataSelectionManager.selectionGroups.set('Mine', new Set(cluster(4)));
      // Ten of each topic; the first points have no score
      await lasso(where((i) => i >= 60 && i < 120));
      await compareWith('All');
      ok(text(comparison()).includes('Nothing clearly sets these points apart'), 'no difference');
      const options = [...comparison().querySelectorAll('option')].map((e) => e.value);
      same([options.length, options[3]], [4, 'Mine'], 'choices');
      const next = comparison().querySelector('.dmp-section > .dmp-button');
      same(text(next), `Compare with: ${options[2]}`, 'suggestion');
      next.click();
      ok(text(comparison()).includes('60 points, and 90 to compare with'), 'without the selected ones');
      await compareWith('Mine');
      ok(rows().includes('Words Selected Mine'), 'heading with the name of the group');
      await lasso([0, 1, 2]);
      ok(text(comparison()).includes('too few points'), 'too few points');
      datamap.dataSelectionManager.selectionGroups.delete('Mine');
      await lasso(cluster(1));
      same(comparison().querySelector('select').value, 'Nearby', 'a deleted group is not used');
      const other = text($('#compare-selection-2-container'));
      ok(other.includes('100 points, and 5 to compare with'), 'own number of nearby points');
      ok(!other.includes('Words'), 'no words');
      await clear();
    },

    'text is not interpreted as HTML': async () => {
      ok(!window.injected, 'injected HTML ran');
    },
  };

  return {
    names: Object.keys(checks),
    ready: () => !!(window.datamap && datamap.metaData && datamap.labelData && datamap.pointLayer
      && datamap.deckgl.viewManager && datamap.widgets && datamap.widgets.story
      && datamap.widgets.story.start && datamap.dataSelectionManager.hasSelection()),
    run: (name) => checks[name](),
    add: (more) => Object.assign(checks, more),
    tools,
  };
})(window.widgetChecks);
