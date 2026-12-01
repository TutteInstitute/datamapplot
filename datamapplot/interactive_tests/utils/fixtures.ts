import { test as base, expect, Page } from '@playwright/test';

// The test pages load deck.gl, Arrow, d3 and jQuery from public CDNs on every
// page load. A single failed request (e.g. Arrow) leaves the page silently
// stuck mid-load, so CI runs flake on network hiccups. Serve CDN scripts
// through a per-worker cache that retries failed fetches.
const CDN = /^https:\/\/(unpkg\.com|cdn\.jsdelivr\.net)\//;
const cdnCache = new Map<string, { status: number; contentType: string; body: Buffer }>();

export const test = base.extend({
  context: async ({ context }, use) => {
    await context.route(CDN, async (route) => {
      const url = route.request().url();
      let hit = cdnCache.get(url);
      let lastError: unknown;
      for (let attempt = 0; !hit && attempt < 4; attempt++) {
        if (attempt > 0) await new Promise((r) => setTimeout(r, 1000 * 2 ** attempt));
        try {
          const response = await route.fetch({ timeout: 60_000 });
          if (response.ok()) {
            hit = {
              status: response.status(),
              contentType: response.headers()['content-type'] ?? 'application/javascript',
              body: await response.body(),
            };
            cdnCache.set(url, hit);
          } else {
            lastError = `HTTP ${response.status()}`;
          }
        } catch (e) {
          lastError = e;
        }
      }
      if (!hit) {
        console.warn(`CDN request failed after retries: ${url}: ${lastError}`);
        await route.abort();
        return;
      }
      // The body is already decoded, so content-encoding must not be forwarded.
      await route.fulfill({
        status: hit.status,
        contentType: hit.contentType,
        headers: { 'access-control-allow-origin': '*' },
        body: hit.body,
      });
    });
    await use(context);
  },
  page: async ({ page }, use, testInfo) => {
    // Surface uncaught page errors in the CI log; otherwise a failed loader
    // only shows up as a timeout minutes later.
    page.on('pageerror', (e) => console.log(`[${testInfo.project.name}] pageerror: ${e.message}`));
    await use(page);
  },
});

export { expect };
export type { Page };
