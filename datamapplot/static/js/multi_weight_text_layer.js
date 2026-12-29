// Each (weight, character) gets its own key in one TextLayer. Keeping all
// labels in one data array gives them distinct collision IDs (deck.gl #9479).
class MultiWeightTextLayer extends deck.TextLayer {
  static layerName = 'MultiWeightTextLayer';

  static create(props, weights, charactersByWeight) {
    const glyphs = new Map();
    const characterSet = new Set();
    let code = 0xe000;
    for (const [weight, characters] of charactersByWeight) {
      const aliases = new Map();
      for (const char of characters) {
        characterSet.add(char);
        // Use Unicode private-use areas. deck.gl counts code points, not
        // UTF-16 code units. Keep explicit line breaks for paragraph layout.
        if (code === 0xf900) code = 0xf0000;
        if (code === 0xffffe) code = 0x100000;
        if (code > 0x10fffd) {
          console.warn('Too many distinct label glyphs, using a single font weight.');
          return new deck.TextLayer(props);
        }
        aliases.set(char, char === '\n' ? char : String.fromCodePoint(code++));
      }
      glyphs.set(weight, aliases);
    }

    // Search filters the original records and clones the layer. Use a fixed
    // alphabet so deck.gl can keep the same atlas through those updates.
    const encoded = new Map();
    for (const row of props.data) {
      const aliases = glyphs.get(weights[row.layerIdx ?? 0]);
      encoded.set(row, Array.from(row.label || '', c => aliases.get(c)).join(''));
    }
    return new MultiWeightTextLayer({
      ...props,
      characterSet,
      glyphs,
      encoded,
      getText: row => encoded.get(row) ?? row.label,
    });
  }

  initializeState() {
    super.initializeState();
    // This is the only integration with deck.gl 9.1's internal atlas manager.
    // Leave layout, background bounds, SDF outlines and picking to TextLayer.
    const manager = this.state.fontAtlasManager;
    const {glyphs, encoded} = this.props;
    const maxSize = this.context.device?.limits?.maxTextureDimension2D;
    if (!manager?.setProps || !maxSize) {
      console.warn('Unsupported deck.gl font atlas, using a single font weight.');
      encoded.clear();
      return;
    }
    this.state.fontAtlasManager = {
      setProps(settings) {
        try {
          this.atlas = combineFontAtlases(manager, settings, glyphs, maxSize);
        } catch (err) {
          // The unencoded alphabet is also valid for the stock manager.
          console.warn('Using a single font weight for labels.', err);
          encoded.clear();
          manager.setProps(settings);
          this.atlas = manager.atlas;
        }
        this.mapping = this.atlas.mapping;
        this.scale = manager.scale;
        this.props = {...manager.props, ...settings};
      }
    };
  }
}

// deck.gl's SDF renderer (TinySDF) starts each glyph at its origin and makes it
// `right - left` wide. For a character with ink to the left of its origin, such
// as "j", that cuts off its right-hand side. Rendering it between two spaces
// moves the origin so that all of the ink fits.
function padOverhangingCharacters({fontFamily, fontWeight, fontSize, sdf}, characters) {
  const padded = new Map();
  if (!sdf) return padded;
  const ctx = document.createElement('canvas').getContext('2d');
  ctx.font = `${fontWeight} ${fontSize}px ${fontFamily}`;
  for (const char of characters) {
    const {actualBoundingBoxLeft, width} = ctx.measureText(char);
    if (actualBoundingBoxLeft > 0) padded.set(char, {text: ` ${char} `, advance: width});
  }
  return padded;
}

function combineFontAtlases(manager, settings, glyphs, maxSize) {
  const parts = [];
  let width = 0;
  let height = 0;
  for (const [weight, aliases] of glyphs) {
    const padded = padOverhangingCharacters(
      {...manager.props, ...settings, fontWeight: weight}, aliases.keys());
    const characterSet = new Set(Array.from(aliases.keys(), c => padded.get(c)?.text ?? c));
    manager.setProps({...settings, fontWeight: weight, characterSet});
    const {atlas} = manager;
    width = Math.max(width, atlas.width);
    height += atlas.height;
    if (width > maxSize || height > maxSize) {
      throw new Error('Combined label atlas exceeds the GPU texture size limit');
    }
    parts.push({atlas, aliases, padded, buffer: manager.props.buffer});
  }

  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  const mapping = {};
  let y = 0;
  for (const {atlas, aliases, padded, buffer} of parts) {
    ctx.drawImage(atlas.data, 0, y);
    for (const [char, alias] of aliases) {
      // Copy the metrics, since the source mapping belongs to deck.gl's cache.
      const pad = padded.get(char);
      const frame = {...atlas.mapping[pad?.text ?? char]};
      if (pad) {
        // Glyphs are centred on their advance. Use the whole atlas cell, which
        // is symmetric about the character, and leave the spaces out of layout.
        frame.width = frame.layoutWidth + 2 * buffer;
        frame.layoutWidth = pad.advance;
      }
      mapping[alias] = {...frame, y: frame.y + y};
    }
    y += atlas.height;
  }
  return {data: canvas, width, height, mapping};
}
