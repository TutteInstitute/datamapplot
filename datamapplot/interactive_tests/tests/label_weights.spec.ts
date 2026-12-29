import { test, expect, Page } from '../utils/fixtures';

// The fixture has the same words in opposite order, red (fine) and blue
// (coarse). Count ink in the actual WebGL output, independent of page chrome.
async function ink(page: Page) {
  return page.evaluate(() => {
    const { deckgl } = (window as any).datamap;
    deckgl.redraw(true);
    const gl = deckgl.getCanvas().getContext('webgl2');
    const { drawingBufferWidth: w, drawingBufferHeight: h } = gl;
    const pixels = new Uint8Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
    let red = 0;
    let blue = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      if (pixels[i] - pixels[i + 2] > 80) red++;
      if (pixels[i + 2] - pixels[i] > 80) blue++;
    }
    return { red, blue };
  });
}

// Headless Firefox on Windows can expose the WebGL 2 API but fail to create a context.
test.beforeEach(async ({ page }) => {
  const hasWebGL2 = await page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'));
  test.skip(!hasWebGL2, 'The label rendering tests require a WebGL 2 context');
});

test('label weights share collision priorities through search and reset', async ({ page }) => {
  await page.goto('http://localhost:8000/label_weights.html');
  await page.waitForFunction(() => {
    const map = (window as any).datamap;
    return map?.labelLayer?.isLoaded && map.pointLayer && map.searchArray?.length;
  });

  const coarse = await ink(page);
  expect(coarse.red).toBe(0);
  expect(coarse.blue).toBeGreaterThan(0);

  await page.evaluate(() => {
    const map = (window as any).datamap;
    map.filterLabelsOnSearch = true;
    map.searchText('Point 0');
  });
  await page.waitForFunction(() => (window as any).datamap.labelLayer.isLoaded);
  const fine = await ink(page);
  expect(fine.blue).toBe(0);
  expect(fine.red).toBeGreaterThan(0);
  expect(fine.red).toBeLessThan(coarse.blue);

  await page.evaluate(() => (window as any).datamap.searchText(''));
  await page.waitForFunction(() => (window as any).datamap.labelLayer.isLoaded);
  expect(await ink(page)).toEqual(coarse);
});

test('label glyphs with ink left of their origin are not cut off', async ({ page }) => {
  await page.goto('http://localhost:8000/label_weights.html');
  await page.waitForFunction(() => (window as any).datamap?.labelLayer?.state?.fontAtlasManager?.atlas);

  const { stored, drawn } = await page.evaluate(() => {
    const layer = (window as any).datamap.labelLayer;
    const { atlas, mapping, props } = layer.state.fontAtlasManager;
    const count = (ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, alpha: number) => {
      const { data } = ctx.getImageData(x, y, w, h);
      let n = 0;
      for (let i = 3; i < data.length; i += 4) if (data[i] >= alpha) n++;
      return n;
    };
    const weight = [...layer.props.glyphs.keys()].find((w: number) => layer.props.glyphs.get(w).has('j'));
    const frame = mapping[layer.props.glyphs.get(weight).get('j')];
    // The edge of a glyph is at 1 - cutoff in the distance field.
    const edge = 255 * (1 - props.cutoff);
    const stored = count(atlas.data.getContext('2d'), frame.x, frame.y, frame.width, frame.height, edge);

    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 3 * props.fontSize;
    const ctx = canvas.getContext('2d')!;
    ctx.font = `${weight} ${props.fontSize}px ${props.fontFamily}`;
    ctx.fillText('j', props.fontSize, 2 * props.fontSize);
    return { stored, drawn: count(ctx, 0, 0, canvas.width, canvas.height, 128) };
  });
  expect(stored / drawn).toBeGreaterThan(0.9);
  expect(stored / drawn).toBeLessThan(1.1);
});

test('the current view state follows the map after zooming', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name === 'mobile-safari', 'page.mouse.wheel is not supported on mobile webkit');
  await page.goto('http://localhost:8000/label_weights.html');
  await page.waitForFunction(() => (window as any).datamap?.deckgl?.viewManager?.getViewports().length);
  const zooms = () => page.evaluate(() => {
    const map = (window as any).datamap;
    return [map._currentViewState().zoom, map.deckgl.viewManager.getViewports()[0].zoom];
  });

  const [, initial] = await zooms();
  await page.mouse.move(400, 300);
  await page.mouse.wheel(0, -500);
  await page.waitForFunction(
    z => (window as any).datamap.deckgl.viewManager.getViewports()[0].zoom > z + 0.1, initial);
  const [current, shown] = await zooms();
  expect(current).toBeCloseTo(shown, 5);
});
