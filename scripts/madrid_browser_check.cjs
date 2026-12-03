// Run against built frontend and real FastAPI handlers; the test origin never uses a socket.
const assert = require('node:assert/strict');
const { mkdirSync, writeFileSync } = require('node:fs');
const { resolve } = require('node:path');

const { createBrowserTransport, origin, root } = require('./browser_transport.cjs');
const { chromium } = require(resolve(root, '.venv/Lib/site-packages/playwright/driver/package'));
const desktop = process.env.UDT_BROWSER_DESKTOP === '1';
const { requestApp, close: closeBridge } = createBrowserTransport({ desktop });

async function json(path) {
  const reply = await requestApp(path);
  assert.equal(reply.status, 200, path);
  return JSON.parse(Buffer.from(reply.body, 'base64'));
}

const routes = ['/', '/real', '/live', '/day', '/lab', '/compare', '/control', '/detour', '/workzone', '/commute',
  '/ai', '/experiments', '/platform', '/demo'];
const externalAssets = ['tile.openstreetmap.org', 'tiles.openfreemap.org', 'basemaps.cartocdn.com', 'fonts.googleapis.com', 'fonts.gstatic.com'];

async function open(browser, id, path, width = 1280) {
  const ctx = await browser.newContext({ viewport: { width, height: 800 }, serviceWorkers: 'block' });
  await ctx.addInitScript(city => localStorage.setItem('udt-city', city), id);
  await ctx.addInitScript(() => {
    window.testWorkers = [];
    window.Worker = class extends Worker {
      constructor(url, options) {
        super(url, options);
        const entry = { url: String(url), replies: 0, errors: 0 };
        window.testWorkers.push(entry);
        this.addEventListener('message', () => { entry.replies += 1; });
        this.addEventListener('error', () => { entry.errors += 1; });
      }
    };
  });
  const errors = [];
  ctx.on('response', r => { if (r.status() >= 500) errors.push(`HTTP ${r.status()} ${r.url()}`); });
  await ctx.route('**/*', async (route) => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) {
      if (!externalAssets.some(host => url.hostname.endsWith(host))) errors.push(`Unexpected external URL ${url}`);
      await route.fulfill({ status: 204 });
      return;
    }
    try {
      const req = route.request();
      const reply = await requestApp(url.pathname + url.search, req.method(), req.postDataJSON());
      await route.fulfill({ status: reply.status, contentType: reply.content_type, body: Buffer.from(reply.body, 'base64') });
    } catch (error) {
      errors.push(String(error));
      await route.abort().catch(() => {});
    }
  });
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => {
    if (m.type() === 'error' && !m.text().includes('Failed to load resource') && !externalAssets.some(host => m.text().includes(host))) {
      errors.push(m.text());
    }
  });
  await page.goto(origin + path, { waitUntil: 'domcontentloaded', timeout: 65000 });
  await page.waitForFunction(() => document.querySelector('main')?.innerText.trim().length > 40, undefined, { timeout: 45000 });
  // Replay pages can keep polling. Give initial requests time to resolve without requiring global network idleness.
  await page.waitForTimeout(1800);
  return { page, ctx, errors };
}

async function runWorkZone(browser) {
  const { page, ctx, errors } = await open(browser, 'madrid_core', '/workzone');
  try {
    const action = page.getByRole('button', { name: 'Plan the work zone' });
    const canvas = page.locator('canvas').first();
    await canvas.waitFor({ timeout: 25000 });
    const map = await canvas.boundingBox();
    assert(map);
    for (let y = .25; y <= .75 && !(await action.isEnabled()); y += .1) {
      for (let x = .3; x <= .71 && !(await action.isEnabled()); x += .04) {
        await page.mouse.click(map.x + map.width * x, map.y + map.height * y);
      }
    }
    assert(await action.isEnabled(), 'No selectable road was found on the Work Zone map');
    await page.getByRole('slider', { name: /Hours per day/ }).press('Home');
    await page.getByRole('slider', { name: /Duration of works/ }).press('Home');
    await page.getByRole('button', { name: '1', exact: true }).click();
    const started = Date.now();
    const submitted = page.waitForResponse(r => r.url().endsWith('/api/analysis/workzone') && r.request().method() === 'POST');
    await action.click();
    const accepted = await submitted;
    assert(accepted.ok(), await accepted.text());
    const { job_id: jobId } = await accepted.json();
    const finished = await page.waitForResponse(async r => r.url().endsWith(`/api/jobs/${jobId}`)
      && ['done', 'failed'].includes((await r.json()).status), { timeout: 420000 });
    const result = await finished.json();
    assert.equal(result.status, 'done', JSON.stringify(result));
    await page.getByText('Work by day, as planned', { exact: true }).first().waitFor({ timeout: 15000 });
    assert.deepEqual(errors, [], 'work-zone UI run');
    return { status: result.status, options: result.analysis.options.length, seconds: (Date.now() - started) / 1000 };
  } finally {
    await ctx.close();
  }
}

async function main() {
  const executablePath = process.argv[2] ?? 'C:/Program Files/Google/Chrome/Application/chrome.exe';
  const browser = await chromium.launch({ executablePath, timeout: 15000 });
  const result = { browser: browser.version(), transport: 'Chrome request interception to real FastAPI over stdio',
    routes: [], narrow_layouts: [], reports: [], forecast_replay: false, map_worker: false, invalid_city_fallback: false };
  try {
    const { cities } = await json('/api/cities');
    assert(cities.length > 0);
    for (const city of process.env.UDT_BROWSER_FOCUS ? [] : cities) {
      for (const path of routes) {
        const { page, ctx, errors } = await open(browser, city.id, path);
        assert(!(await page.locator('main').innerText()).includes('This page could not be shown'));
        assert((await page.title()).includes(city.label), `${city.id} title at ${path}`);
        assert.deepEqual(errors, [], `${city.id} ${path}`);
        result.routes.push(`${city.id}${path}`);
        await ctx.close();
        console.log(`Opened ${city.id}${path}`);
      }
      for (const path of ['/', '/live', '/workzone', '/platform']) {
        const { page, ctx, errors } = await open(browser, city.id, path, 375);
        const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        assert(over <= 1, `${city.id}${path} horizontal overflow ${over}`);
        assert.deepEqual(errors, [], `${city.id} narrow ${path}`);
        result.narrow_layouts.push(`${city.id}${path}`);
        await ctx.close();
      }
      const { runs } = await json(`/api/runs?network_id=${city.id}&limit=1`);
      if (runs.length) {
        const { page, ctx, errors } = await open(browser, city.id, `/report/${runs[0].run_id}`);
        assert(!(await page.locator('main').innerText()).includes('This page could not be shown'));
        assert.deepEqual(errors, [], `${city.id} report`);
        result.reports.push(city.id);
        await ctx.close();
      }
    }
    let a = await open(browser, 'no_such_city', '/');
    assert.equal(await a.page.evaluate(() => localStorage.getItem('udt-city')), cities[0].id);
    result.invalid_city_fallback = true;
    await a.ctx.close();
    a = await open(browser, 'madrid_core', '/real');
    await a.page.locator('.maplibregl-canvas').waitFor({ timeout: 25000 });
    await a.page.waitForFunction(() => window.testWorkers.some(w =>
      w.url.includes('maplibre-gl-worker') && w.replies > 0 && w.errors === 0), undefined, { timeout: 30000 });
    const workers = await a.page.evaluate(() => window.testWorkers.filter(w => w.url.includes('maplibre-gl-worker')));
    assert(workers.length, JSON.stringify(await a.page.evaluate(() => window.testWorkers)));
    const worker = await requestApp(new URL(workers[0].url, origin).pathname);
    assert.equal(worker.status, 200);
    assert.match(worker.content_type, /javascript/);
    assert(workers.some(w => w.replies > 0 && w.errors === 0), JSON.stringify(workers));
    result.worker_activity = workers;
    result.map_worker = true;
    const waitForForecast = horizon => a.page.waitForResponse(r => {
      const url = new URL(r.url());
      return r.ok() && url.pathname.endsWith('/observed/forecast') && url.searchParams.get('horizon') === `${horizon}`;
    });
    const interval = a.page.getByText(/80% prediction interval/);
    const target = a.page.getByText(/^For .* Madrid time$/);
    const fifteen = waitForForecast(15);
    await a.page.getByLabel('Traffic detector').selectOption('6650');
    await fifteen;
    await interval.waitFor({ timeout: 15000 });
    assert(await a.page.getByText(/Latest detector reading at issuance|No valid detector reading/).count());
    const firstTarget = await target.innerText();
    const thirty = waitForForecast(30);
    await a.page.getByRole('button', { name: '+30 min', exact: true }).click();
    await thirty;
    await interval.waitFor({ timeout: 15000 });
    const timeAt = text => Date.parse(text.slice(4, -12).replace(' ', 'T') + 'Z');
    assert.equal(timeAt(await target.innerText()) - timeAt(firstTarget), 15 * 60 * 1000);
    assert(await a.page.getByText(/Latest detector reading at issuance|No valid detector reading/).count());
    assert.deepEqual(a.errors, [], 'forecast replay');
    result.forecast_replay = true;
    await a.ctx.close();
    if (!process.env.UDT_BROWSER_SMOKE_ONLY) {
      result.work_zone = await runWorkZone(browser);
      console.log('Work Zone job completed through browser');
    }
  } finally {
    const out = resolve(root, 'reports/madrid_core/completion_checks');
    mkdirSync(out, { recursive: true });
    const filename = desktop ? (process.env.UDT_BROWSER_FOCUS ? 'browser_desktop_focused.json' : 'browser_desktop.json') : process.env.UDT_BROWSER_FOCUS
      ? (process.env.UDT_BROWSER_SMOKE_ONLY ? 'browser_replay.json' : 'browser_focused.json')
      : 'browser.json';
    writeFileSync(resolve(out, filename), JSON.stringify(result, null, 2) + '\n');
    await browser.close();
  }
}

if (require.main === module) {
  main().catch(e => { console.error(e.stack); process.exitCode = 1; }).finally(closeBridge);
}

module.exports = { chromium, closeBridge, json, open, requestApp, root };
