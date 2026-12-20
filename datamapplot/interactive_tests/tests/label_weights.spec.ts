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

test('label weights share collision priorities through search and reset', async ({ page }) => {
  // Headless Firefox on Windows can expose the WebGL 2 API but fail to create a context.
  const hasWebGL2 = await page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'));
  test.skip(!hasWebGL2, 'The label rendering test requires a WebGL 2 context');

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
