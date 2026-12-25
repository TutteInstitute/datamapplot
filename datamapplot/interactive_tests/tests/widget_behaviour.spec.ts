import path from 'path';
import { test, expect } from '../utils/fixtures';

// How the widgets and selection handlers behave, on the pages built by
// widget_behaviour.py and, for options other than the defaults,
// widget_options.py and widget_explore.py (via the Python test suite). The checks
// themselves are in widget_checks.js, option_checks.js and explore_checks.js and
// run inside the page. Desktop layouts only.

const PAGES = [
  { name: 'widget_behaviour', title: 'widgets behave as documented', scripts: ['widget_checks.js'] },
  { name: 'widget_options', title: 'widget options work', scripts: ['widget_checks.js', 'option_checks.js'] },
  { name: 'widget_explore', title: 'filters, details and stories work', scripts: ['widget_checks.js', 'explore_checks.js'] },
];

for (const { name: pageName, title, scripts } of PAGES) test(title, async ({ page }, testInfo) => {
  test.skip(testInfo.project.name.includes('mobile'), 'desktop layout only');
  testInfo.setTimeout(testInfo.timeout + 240_000);
  await page.setViewportSize({ width: 1600, height: 1000 });
  // Headless browsers may lack working WebGL or time out loading the web font.
  const ignored = /did not load within|deck\.gl|deck:|luma/;
  const errors: string[] = [];
  const record = (text: string) => { if (!ignored.test(text)) errors.push(text); };
  page.on('pageerror', (e) => record(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') record(m.text()); });

  const response = await page.goto(`http://localhost:8000/${pageName}.html`, { timeout: 60_000 });
  // The Python test that builds the page is skipped where pandas crashes on dates.
  test.skip(response.status() === 404, 'the page was not built');
  expect(response.status()).toBe(200);
  // Headless Firefox on Windows can expose the WebGL 2 API but fail to create a context.
  const hasWebGL2 = await page.evaluate(() => !!document.createElement('canvas').getContext('webgl2'));
  test.skip(!hasWebGL2, 'the map requires a WebGL 2 context');
  for (const script of scripts) {
    await page.addScriptTag({ path: path.resolve(__dirname, '..', script) });
  }
  await page.waitForFunction(() => (window as any).widgetChecks.ready(), undefined, { timeout: 180_000 });
  await page.waitForTimeout(1000);

  const names: string[] = await page.evaluate(() => (window as any).widgetChecks.names);
  expect(names.length).toBeGreaterThan(0);
  for (const name of names) {
    await test.step(name, () => page.evaluate((n) => (window as any).widgetChecks.run(n), name));
  }
  expect(errors).toEqual([]);
});
