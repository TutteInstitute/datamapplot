/** What the selection handlers have in common. */
const handlerTools = {
  /**
   * Make a selection callback wait for the metadata. A selection made before it
   * is loaded is handled afterwards; of several, only the last.
   */
  withMetaData(callback) {
    let pending = null;
    return (selectedPoints) => {
      if (datamap.metaData) return callback(selectedPoints);
      if (pending === null) {
        datamap.metaDataLoaded.then(() => {
          const points = pending;
          pending = null;
          callback(points);
        });
      }
      pending = selectedPoints;
    };
  },

  /** The hover text, or another column, of each of the given points; empty where there is none. */
  texts(points, column = 'hover_text') {
    const values = datamap.metaData?.[column];
    return Array.from(points, (i) => String(values?.[i] ?? ''));
  },

  /** A date from the metadata. Dates have no time zone, so they are in that of the reader. */
  parseDate(value) {
    const text = String(value);
    return new Date(text.includes('T') ? text : `${text}T00:00:00`);
  },

  /**
   * A value as text.
   * @param {Object} field  Its Field in Python, if there is one: kind, format.
   */
  formatValue(value, field) {
    if (value === null || value === undefined) return '';
    if (field?.format) {
      return field.kind === 'date'
        ? d3.timeFormat(field.format)(this.parseDate(value))
        : d3.format(field.format)(value);
    }
    return typeof value === 'object' ? JSON.stringify(value) : String(value);
  },

  /** A value as HTML, which is plain text unless the field says otherwise. */
  formatHtml(value, field) {
    const text = this.formatValue(value, field);
    return field?.html ? text : escapeHtml(text);
  },

  /**
   * Fill in the metadata of a point for each {column} of an HTML template.
   * @param {Object} fields  The fields to format, by name.
   */
  fillTemplate(template, point, fields = {}) {
    return template.replace(/\{([^{}]+)\}/g, (match, name) => (
      name in datamap.metaData ? this.formatHtml(datamap.metaData[name][point], fields[name]) : match
    ));
  },

  /**
   * The address in the metadata as one that is safe to open, or null. Scripts
   * ("javascript:") are not, nor are pages inside of the address ("data:").
   * @param {boolean} options.image  Whether it is for an image, which may be
   *   inside of the address.
   */
  safeUrl(value, { image = false } = {}) {
    const text = String(value ?? '').trim();
    if (!text) return null;
    let url;
    try { url = new URL(text, document.baseURI); } catch (error) { return null; }
    const isSafe = ['http:', 'https:', 'file:', 'blob:', 'mailto:'].includes(url.protocol)
      || (image && /^data:image\//i.test(url.href));
    return isSafe ? url.href : null;
  },

  /** Up to n random elements, in random order. */
  sample(items, n) {
    const shuffled = Array.from(items);
    const size = Math.min(n, shuffled.length);
    for (let i = 0; i < size; i++) {
      const j = i + Math.floor(Math.random() * (shuffled.length - i));
      [shuffled[i], shuffled[j]] = [shuffled[j], shuffled[i]];
    }
    return shuffled.slice(0, size);
  },

  /** How often each word occurs, as a Map. */
  countWords(texts, stopWords = new Set()) {
    const counts = new Map();
    for (const text of texts) {
      for (const word of text.toLowerCase().split(/\s+/)) {
        if (word && !stopWords.has(word)) counts.set(word, (counts.get(word) || 0) + 1);
      }
    }
    return counts;
  },

  /** The n words that occur most, most frequent first. */
  topWords(texts, stopWords, n) {
    return [...this.countWords(texts, stopWords)]
      .sort((a, b) => b[1] - a[1])
      .slice(0, n)
      .map(([word]) => word);
  },

  /** Whether (nearly) all values are numbers, disregarding missing ones. */
  isNumeric(values) {
    const sample = [];
    for (const value of values) {
      if (value !== null && value !== undefined) sample.push(value);
      if (sample.length === 100) break;
    }
    const isNumber = (v) => typeof v !== 'boolean' && v !== '' && !Number.isNaN(Number(v));
    return sample.length > 0 && sample.filter(isNumber).length / sample.length > 0.8;
  },

  /** The values that are numbers, as numbers. */
  numbers(values) {
    return Array.from(values)
      .filter((v) => v !== null && v !== undefined && v !== '')
      .map(Number)
      .filter((v) => !Number.isNaN(v));
  },

  /**
   * Metadata of points as rows of a table.
   * @param {Array<number>} points
   * @param {Array<string>|null} columns  Default: all columns.
   * @param {boolean} includeIndex  Whether to add the index of each point.
   * @returns {{columns: Array<string>, rows: Array<Array>}}
   */
  table(points, columns, includeIndex) {
    const { metaData } = datamap;
    // Unless the metadata has an index of its own
    const indexName = 'index' in metaData ? 'point_index' : 'index';
    const names = [...(columns || Object.keys(metaData))];
    if (includeIndex && !names.includes(indexName)) names.unshift(indexName);
    const getters = names.map((name) => (
      name === indexName && !(name in metaData) ? (i) => i : (i) => metaData[name]?.[i] ?? null
    ));
    return { columns: names, rows: Array.from(points, (i) => getters.map((get) => get(i))) };
  },

  /** Save a table as "json", "csv" or "tsv". */
  downloadTable({ columns, rows }, format, filename) {
    let content;
    let type;
    if (format === 'json') {
      content = JSON.stringify(
        rows.map((row) => Object.fromEntries(columns.map((name, i) => [name, row[i]]))), null, 2
      );
      type = 'application/json';
    } else {
      const delimiter = format === 'tsv' ? '\t' : ',';
      const cell = (value) => {
        if (value === null || value === undefined) return '';
        const text = typeof value === 'object' ? JSON.stringify(value) : String(value);
        return text.includes(delimiter) || /["\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
      };
      content = [columns, ...rows].map((row) => row.map(cell).join(delimiter)).join('\n');
      type = format === 'tsv' ? 'text/tab-separated-values' : 'text/csv';
    }
    this.download(content, type, `${filename}.${format}`);
  },

  /** Save text as a file. */
  download(content, type, filename) {
    const url = URL.createObjectURL(new Blob([content], { type }));
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    // Some browsers read the file only after the click has been handled
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
};
