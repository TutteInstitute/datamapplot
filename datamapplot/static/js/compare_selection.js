/** What sets some points apart from others. Everything here is independent of the page. */
const comparisonTools = {
  /** The distinct words of a text, in lower case, without numbers and stop words. */
  words(text, stopWords) {
    const found = new Set();
    for (const [match] of text.toLowerCase().replace(/’/g, "'").matchAll(/[\p{L}\p{N}][\p{L}\p{M}\p{N}_'-]*/gu)) {
      if (match.endsWith("n't")) continue;
      // goalie's, they're
      const word = match.replace(/'.*$/, '').replace(/[-_]+$/, '');
      if ([...word].length < 2 || !/\p{L}/u.test(word)) continue;
      if (!stopWords.has(word) && !stopWords.has(match)) found.add(word);
    }
    return found;
  },

  /** At most n of the points. They look random, but are the same ones every time. */
  sample(points, n) {
    if (points.length <= n) return points;
    const hash = (i) => {
      let h = Math.imul(i ^ (i >>> 16), 0x45d9f3b);
      h = Math.imul(h ^ (h >>> 16), 0x45d9f3b);
      return (h ^ (h >>> 16)) >>> 0;
    };
    const limit = Uint32Array.from(points, hash).sort()[n - 1];
    return points.filter((i) => hash(i) <= limit);
  },

  /**
   * The n points closest to any of the given ones, without those.
   * Distances are measured on a grid, which is fine enough to tell apart the
   * surroundings of the points, and does not take long for large maps.
   */
  nearby(points, { x, y }, n) {
    const isGiven = new Uint8Array(x.length);
    for (const i of points) isGiven[i] = 1;
    const extent = (values, indices) => {
      let [min, max] = [Infinity, -Infinity];
      for (const i of indices) {
        if (values[i] < min) min = values[i];
        if (values[i] > max) max = values[i];
      }
      return [min, max];
    };
    const [[left, right], [bottom, top]] = [extent(x, points), extent(y, points)];
    const [mapX, mapY] = [extent(x, x.keys()), extent(y, y.keys())];
    const mapSize = Math.max(mapX[1] - mapX[0], mapY[1] - mapY[0]) || 1;
    const size = Math.max(right - left, top - bottom, mapSize / 1000);
    const cells = 256;

    for (let margin = size; ; margin *= 3) {
      const cell = (size + 2 * margin) / cells;
      const cellOf = (i) => {
        const column = Math.floor((x[i] - left + margin) / cell);
        const row = Math.floor((y[i] - bottom + margin) / cell);
        const isInside = column >= 0 && row >= 0 && column < cells && row < cells;
        return isInside ? row * cells + column : -1;
      };
      const distances = new Float64Array(cells * cells).fill(1e12);
      for (const i of points) distances[cellOf(i)] = 0;
      this._spreadDistances(distances, cells);

      const isWholeMap = margin >= mapSize;
      const found = [];
      for (let i = 0; i < x.length; i++) {
        if (isGiven[i]) continue;
        const position = cellOf(i);
        // Farther ones may be as close as points outside of the grid
        if (position < 0 || (!isWholeMap && distances[position] * cell * cell > margin * margin)) continue;
        found.push([i, distances[position]]);
      }
      if (found.length < n && !isWholeMap) continue;
      if (found.length <= n) return found.map(([i]) => i);
      const limit = Float64Array.from(found, ([, distance]) => distance).sort()[n - 1];
      const closer = found.filter(([, distance]) => distance < limit).map(([i]) => i);
      const last = found.filter(([, distance]) => distance === limit).map(([i]) => i);
      return [...closer, ...this.sample(last, n - closer.length)];
    }
  },

  /** Turn 0 and large numbers in a square grid into squared distances to the nearest 0. */
  _spreadDistances(grid, size) {
    // Felzenszwalb and Huttenlocher (2012): the lower envelope of parabolas
    const [values, centers, starts] = [new Float64Array(size), new Int32Array(size), new Float64Array(size + 1)];
    const line = (offset, step) => {
      for (let i = 0; i < size; i++) values[i] = grid[offset + i * step];
      let last = 0;
      centers[0] = 0;
      starts[0] = -Infinity;
      starts[1] = Infinity;
      for (let i = 1; i < size; i++) {
        let start;
        do {
          const center = centers[last];
          start = (values[i] + i * i - values[center] - center * center) / (2 * (i - center));
        } while (start <= starts[last] && --last >= 0);
        centers[++last] = i;
        starts[last] = start;
        starts[last + 1] = Infinity;
      }
      for (let i = 0, k = 0; i < size; i++) {
        while (starts[k + 1] < i) k++;
        grid[offset + i * step] = (i - centers[k]) ** 2 + values[centers[k]];
      }
    };
    for (let column = 0; column < size; column++) line(column, size);
    for (let row = 0; row < size; row++) line(row * size, 1);
  },

  /**
   * How surprising it is that k of n points have something, and otherK of
   * otherN others do: the G statistic of a 2 x 2 table.
   */
  surprise(k, n, otherK, otherN) {
    const [total, all] = [k + otherK, n + otherN];
    const term = (observed, expected) => (observed > 0 ? observed * Math.log(observed / expected) : 0);
    return 2 * (
      term(k, (n * total) / all) + term(n - k, (n * (all - total)) / all)
      + term(otherK, (otherN * total) / all) + term(otherN - otherK, (otherN * (all - total)) / all)
    );
  },

  /**
   * How surprising a difference must be to be shown. Among many things that are
   * compared, some differ by chance; at this limit, it is less than one in 20
   * comparisons that shows any such thing.
   */
  surpriseLimit(nCompared) {
    return 2 * Math.log((2 * Math.max(nCompared, 1)) / 0.05);
  },

  /**
   * Compare how many points have each of some features.
   * @param {Array<Iterable>} own  The features of each point.
   * @param {Array<Iterable>} other  Those of each point to compare with.
   * @returns {Array<Object>} The features that differ: feature, share, otherShare,
   *   and weight, which is positive if they are typical for the points.
   */
  compareShares(own, other) {
    const counts = new Map();
    [own, other].forEach((points, side) => {
      for (const features of points) {
        for (const feature of features) {
          let count = counts.get(feature);
          if (!count) counts.set(feature, count = [0, 0]);
          count[side] += 1;
        }
      }
    });
    const candidates = [...counts].filter(([, [k, otherK]]) => k + otherK >= 3);
    const limit = this.surpriseLimit(candidates.length);
    const [n, otherN] = [own.length, other.length];
    return candidates
      .filter(([, [k, otherK]]) => this.surprise(k, n, otherK, otherN) > limit)
      .map(([feature, [k, otherK]]) => ({
        feature,
        share: k / n,
        otherShare: otherK / otherN,
        weight: Math.log(((k + 0.5) / (n + 1)) / ((otherK + 0.5) / (otherN + 1))),
      }));
  },

  median(sorted) {
    const middle = sorted.length >> 1;
    return sorted.length % 2 ? sorted[middle] : (sorted[middle - 1] + sorted[middle]) / 2;
  },

  /**
   * Compare numbers by their order, so that a few extreme ones do not matter.
   * @returns {Object|null} The medians, the surprise, and the difference from -1
   *   (all are smaller) to 1 (all are larger); like that between two shares.
   */
  compareNumbers(own, other) {
    const [n, otherN] = [own.length, other.length];
    if (n === 0 || otherN === 0) return null;
    const [sorted, otherSorted] = [Float64Array.from(own).sort(), Float64Array.from(other).sort()];
    let [smaller, notLarger, balance] = [0, 0, 0];
    for (const value of sorted) {
      while (smaller < otherN && otherSorted[smaller] < value) smaller++;
      while (notLarger < otherN && otherSorted[notLarger] <= value) notLarger++;
      balance += smaller - (otherN - notLarger);
    }
    const difference = balance / (n * otherN);
    return {
      median: this.median(sorted),
      otherMedian: this.median(otherSorted),
      difference,
      // The square of the normal approximation for the Mann-Whitney test
      surprise: (3 * difference ** 2 * n * otherN) / (n + otherN + 1),
    };
  },
};

/** The panel of the selection handler CompareSelection. */
class SelectionComparison {
  constructor(container, datamap, options) {
    Object.assign(this, options);
    this.container = container;
    this.datamap = datamap;
    this.stopWords = new Set(options.stopWords);
    this.content = container.querySelector('.selection-widget-content');
    this.content.classList.add('compare-content');
    this.chosen = null;
    this.narrowed = null;
    this.wordsOfPoint = new Map();
    datamap.onSelectionChange(this.id, () => this._checkNarrowed());
  }

  /** Compare the points of a selection, or hide the panel if there are none. */
  update(points) {
    this.points = points;
    this.datamap.markPoints(this.id, []);
    if (points.length === 0) {
      this.container.hideWidget();
      return;
    }
    this.container.showWidget();
    this._render();
  }

  /** What to compare with, including the groups that readers have saved. */
  _references() {
    const { dataSelectionManager: manager } = this.datamap;
    return this.compareTo.flatMap((reference) => (
      reference.kind !== 'groups' ? [reference] : manager.getSelectionGroups().map((name) => ({
        kind: 'points', label: name, points: [...manager.getGroupIndices(name)],
      }))
    ));
  }

  _pointsOf(reference) {
    const { points, datamap: { pointData } } = this;
    if (reference.kind === 'nearby') {
      return comparisonTools.nearby(points, pointData, this.nNearby ?? Math.max(points.length, 200));
    }
    const isSelected = new Set(points);
    const candidates = reference.kind === 'all' ? [...pointData.x.keys()] : reference.points;
    return candidates.filter((i) => !isSelected.has(i));
  }

  /** The words of a point; they are kept, as many points are compared again. */
  _words(point) {
    let words = this.wordsOfPoint.get(point);
    if (!words) {
      const text = this.datamap.metaData[this.text]?.[point];
      words = [...comparisonTools.words(String(text ?? ''), this.stopWords)];
      this.wordsOfPoint.set(point, words);
    }
    return words;
  }

  _isNumber(field) {
    return field.kind === 'number' || field.kind === 'date';
  }

  /** The value of a field as a number, which is NaN if it is missing; dates in milliseconds. */
  _number(field, point) {
    const value = field.point_values ? field.point_values[point] : this.datamap.metaData[field.name][point];
    if (value === null || value === undefined || value === '') return NaN;
    if (field.kind !== 'date' || typeof value === 'number') return Number(value);
    return Date.parse(value.includes('T') ? `${value}Z` : value);
  }

  _category(field, point) {
    const isMissing = this._isNumber(field)
      ? Number.isNaN(this._number(field, point))
      : (this.datamap.metaData[field.name][point] ?? null) === null;
    if (isMissing) return '(missing)';
    return this._isNumber(field) ? null : handlerTools.formatValue(this.datamap.metaData[field.name][point], field);
  }

  _formatNumber(field, value) {
    if (field.kind === 'date') {
      const date = new Date(value);
      return field.format ? d3.utcFormat(field.format)(date) : date.toISOString().slice(0, 10);
    }
    if (field.format) return d3.format(field.format)(value);
    // Numbers of four digits may be years: 2015, but 12,000
    return (Number.isInteger(value) ? value : Number(value.toPrecision(3)))
      .toLocaleString(undefined, { useGrouping: Math.abs(value) >= 10000, maximumFractionDigits: 20 });
  }

  /** Everything that sets the points apart from others. */
  _compare(points, others) {
    const tools = comparisonTools;
    const words = this.text === null ? [] : tools.compareShares(
      points.map((i) => this._words(i)), others.map((i) => this._words(i))
    );
    // Categories as [index of the field, value], in one string
    const categoriesOf = (i) => this.fields.flatMap((field, k) => {
      const category = this._category(field, i);
      return category === null ? [] : [`${k}:${category}`];
    });
    const categories = tools.compareShares(points.map(categoriesOf), others.map(categoriesOf));

    const numberFields = this.fields.filter((field) => this._isNumber(field));
    const numbers = numberFields.flatMap((field) => {
      const valuesOf = (indices) => indices.map((i) => this._number(field, i)).filter(Number.isFinite);
      const result = tools.compareNumbers(valuesOf(points), valuesOf(others));
      const isShown = result && Math.abs(result.difference) >= 0.15
        && result.surprise > tools.surpriseLimit(numberFields.length);
      return isShown ? [{ ...result, field }] : [];
    });

    const shownWords = words
      .filter(({ share, otherShare }) => share >= 0.01 && share >= 1.5 * otherShare)
      .sort((a, b) => b.share * b.weight - a.share * a.weight)
      .slice(0, this.nWords)
      .map(({ feature, share, otherShare }) => ({
        name: feature,
        value: this._formatShare(share),
        otherValue: this._formatShare(otherShare),
        matches: (i) => this._words(i).includes(feature),
      }));
    const shownValues = [
      ...categories.filter(({ share, otherShare }) => share - otherShare >= 0.05).map(({ feature, share, otherShare }) => {
        const separator = feature.indexOf(':');
        const field = this.fields[feature.slice(0, separator)];
        const value = feature.slice(separator + 1);
        return {
          name: `${field.label}: ${value}`,
          difference: share - otherShare,
          value: this._formatShare(share),
          otherValue: this._formatShare(otherShare),
          matches: (i) => this._category(field, i) === value,
        };
      }),
      ...numbers.map(({ field, difference, median, otherMedian }) => ({
        name: `${field.label} (median)`,
        difference,
        value: this._formatNumber(field, median),
        otherValue: this._formatNumber(field, otherMedian),
      })),
    ].sort((a, b) => Math.abs(b.difference) - Math.abs(a.difference)).slice(0, this.nValues);

    return { words: shownWords, values: shownValues, ...this._examples(points, words, categories, categoriesOf) };
  }

  /** The points that have most, and least, of what sets the points apart. */
  _examples(points, words, categories, categoriesOf) {
    // Not if there are only things that the points do not have
    const isTypical = [...words, ...categories].some(({ weight }) => weight > 0);
    if (this.nExamples === 0 || !isTypical) return { typical: [], untypical: [] };
    const [wordWeights, categoryWeights] = [words, categories].map(
      (features) => new Map(features.map(({ feature, weight }) => [feature, weight]))
    );
    const sum = (features, weights) => features.reduce((total, feature) => total + (weights.get(feature) ?? 0), 0);
    const ranked = points.map((point) => {
      const own = this.text === null ? [] : this._words(point);
      // Long texts have more words of any kind
      const score = sum(own, wordWeights) / Math.sqrt(own.length + 1) + sum(categoriesOf(point), categoryWeights);
      return { point, score };
    }).sort((a, b) => b.score - a.score).map(({ point }) => point);
    const n = Math.min(this.nExamples, Math.floor(ranked.length / 2));
    return { typical: ranked.slice(0, n), untypical: ranked.slice(ranked.length - n).reverse() };
  }

  _formatShare(share) {
    const percent = 100 * share;
    return `${percent > 0 && percent < 9.95 ? percent.toFixed(1) : Math.round(percent)}%`;
  }

  _render() {
    const references = this._references();
    const reference = references.find(({ label }) => label === this.chosen) ?? references[0];
    this.content.replaceChildren();
    if (!reference) {
      this._addText('dmp-empty', 'Save a group of points to compare with');
      return;
    }
    this._addChoice(references, reference);

    const others = this._pointsOf(reference);
    const count = (n) => `${n.toLocaleString()} ${n === 1 ? 'point' : 'points'}`;
    this._addText('dmp-empty', `${count(this.points.length)}, and ${others.length.toLocaleString()} to compare with`);
    const [sample, otherSample] = [this.points, others].map((points) => comparisonTools.sample(points, this.maxPoints));
    if (Math.min(sample.length, otherSample.length) < 5) {
      this._addText('dmp-text', 'These are too few points to compare.');
      return;
    }
    const { words, values, typical, untypical } = this._compare(sample, otherSample);
    if (words.length + values.length === 0) {
      this._addText('dmp-text', 'Nothing clearly sets these points apart from the others.');
      // Inside of a cluster, the nearby points are much the same
      const next = references[(references.indexOf(reference) + 1) % references.length];
      if (next !== reference) {
        const button = this._add('button', 'dmp-button', this._add('div', 'dmp-section'));
        button.textContent = `Compare with: ${next.label}`;
        button.addEventListener('click', () => this._choose(next.label));
      }
      return;
    }
    this._addTable('Words', words, reference);
    this._addTable('Metadata', values, reference);
    this._addExamples('Most typical', typical);
    this._addExamples('Least typical', untypical);
  }

  _add(tag, className, parent = this.content) {
    const element = document.createElement(tag);
    element.className = className;
    parent.append(element);
    return element;
  }

  _addText(className, text) {
    this._add('div', `${className} dmp-section`).textContent = text;
  }

  _addChoice(references, current) {
    const row = this._add('label', 'dmp-row dmp-section');
    this._add('span', 'dmp-muted', row).textContent = 'Compared with';
    if (references.length === 1) {
      this._add('span', 'dmp-grow', row).textContent = current.label;
      return;
    }
    const select = this._add('select', 'dmp-grow', row);
    for (const { label } of references) select.add(new Option(label, label, false, label === current.label));
    select.addEventListener('change', () => this._choose(select.value));
  }

  _choose(label) {
    this.chosen = label;
    this._narrow(null);
    this.update(this.points);
    this.content.querySelector('select').focus();
  }

  _addTable(title, rows, reference) {
    if (rows.length === 0) return;
    const table = this._add('table', 'dmp-table', this._add('div', 'dmp-section'));
    const head = this._add('tr', '', this._add('thead', '', table));
    const other = { nearby: 'Nearby', all: 'Others' }[reference.kind] ?? reference.label;
    for (const name of [title, 'Selected', other]) {
      const cell = this._add('th', 'compare-name', head);
      cell.textContent = name;
      cell.title = name;
    }
    const body = this._add('tbody', '', table);
    for (const { name, value, otherValue, matches } of rows) {
      const row = this._add('tr', '', body);
      const cell = this._add('th', '', row);
      cell.title = name;
      if (matches) {
        const button = this._add('button', 'compare-button', cell);
        button.textContent = name;
        button.setAttribute('aria-pressed', 'false');
        row.classList.add('compare-row');
        row.addEventListener('click', () => this._narrow(this.narrowed?.row === row ? null : { row, button }, matches));
      } else {
        cell.textContent = name;
      }
      this._add('td', '', row).textContent = value;
      this._add('td', '', row).textContent = otherValue;
    }
  }

  _addExamples(title, points) {
    if (points.length === 0) return;
    const section = this._add('div', 'dmp-section');
    this._add('div', 'dmp-label', section).textContent = title;
    const list = this._add('div', 'dmp-list', section);
    handlerTools.texts(points, this.example).forEach((text, k) => {
      const button = this._add('button', 'dmp-row compare-button', list);
      this._add('span', 'dmp-grow', button).textContent = text || `Point ${points[k]}`;
      button.title = text;
      button.addEventListener('click', () => {
        const isMarked = button.classList.contains('active');
        this.content.querySelectorAll('.dmp-row.active').forEach((row) => row.classList.remove('active'));
        button.classList.toggle('active', !isMarked);
        this.datamap.markPoints(this.id, isMarked ? [] : [points[k]]);
      });
    });
  }

  /** The selections other than the one made here. A changed selection is a new object. */
  _otherSelections() {
    return Object.entries(this.datamap.dataSelectionManager.selectedIndicesByItem)
      .filter(([key]) => key !== this.id).map(([, indices]) => indices);
  }

  /** Select only the points that have what is in a row; all of them again with null. */
  _narrow(target, matches) {
    const previous = this.narrowed;
    this.narrowed = null;
    if (previous) {
      previous.row.classList.remove('active');
      previous.button.setAttribute('aria-pressed', 'false');
    }
    if (target) {
      target.row.classList.add('active');
      target.button.setAttribute('aria-pressed', 'true');
      this.narrowed = { ...target, others: this._otherSelections() };
      this.datamap.addSelection(this.points.filter(matches), this.id, { mode: 'replace' });
    } else if (this.datamap.dataSelectionManager.hasItem(this.id)) {
      this.datamap.removeSelection(this.id);
    }
  }

  /** What was chosen here does not apply to the next selection. */
  _checkNarrowed() {
    if (!this.narrowed) return;
    const others = this._otherSelections();
    const isSame = this.datamap.dataSelectionManager.hasItem(this.id)
      && others.length === this.narrowed.others.length
      && others.every((indices, k) => indices === this.narrowed.others[k]);
    if (!isSame) this._narrow(null);
  }
}
