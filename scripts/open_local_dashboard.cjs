// Open the live dashboard in Chrome without starting an HTTP listener.
const { existsSync } = require('node:fs');
const { resolve } = require('node:path');
const { createBrowserTransport, origin, root } = require('./browser_transport.cjs');

const { chromium } = require(resolve(root, '.venv/Lib/site-packages/playwright/driver/package'));

async function main() {
  const browser = [
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  ].find(existsSync);
  if (!browser) throw new Error('A local installation of Chrome or Edge is required.');
  if (!existsSync(resolve(root, 'frontend/dist/index.html'))) throw new Error('The frontend build is missing.');

  const { requestApp, close } = createBrowserTransport({ desktop: true });
  let context;
  try {
    const health = await requestApp('/api/health');
    if (health.status !== 200) throw new Error('The local backend failed to start.');

    context = await chromium.launchPersistentContext('', {
      executablePath: browser,
      headless: false,
      viewport: null,
      serviceWorkers: 'block',
      args: ['--app=about:blank', '--start-maximized'],
    });
    const closed = context.waitForEvent('close', { timeout: 0 });
    await context.route('**/*', async route => {
      const req = route.request();
      const url = new URL(req.url());
      if (url.origin === 'https://tiles.openfreemap.org' && req.method() === 'GET') {
        await route.continue();
        return;
      }
      if (url.origin !== origin) {
        await route.fulfill({ status: 204 });
        return;
      }

      try {
        const reply = await requestApp(url.pathname + url.search, req.method(), req.postDataJSON());
        await route.fulfill({ status: reply.status, contentType: reply.content_type, body: Buffer.from(reply.body, 'base64') });
      } catch (error) {
        console.error(error.message);
        await route.fulfill({ status: 502, json: { detail: 'The local backend could not serve this request.' } }).catch(() => {});
      }
    });
    const page = context.pages()[0] ?? await context.newPage();
    const live = process.argv.includes('--live');
    await page.goto(live ? `${origin}/live` : origin, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => document.title.startsWith('Urban Digital Twin · ')
      && document.querySelector('main')?.innerText.trim().length > 40);
    if (live) {
      await page.getByText('Saved city map · 3D buildings', { exact: true }).waitFor({ timeout: 45000 });
    }
    await page.bringToFront();
    console.log(`Dashboard ready in its own browser window. ${await page.title()}`);
    if (process.argv.includes('--check')) {
      await context.close();
    }
    await closed;
  } finally {
    await context?.close().catch(() => {});
    close();
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1; });
