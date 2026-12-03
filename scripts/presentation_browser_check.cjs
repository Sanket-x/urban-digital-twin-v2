// Exercise the built dashboard with Chrome and the local simulation backend.
const assert = require('node:assert/strict');
const { writeFileSync } = require('node:fs');
const { resolve } = require('node:path');
process.env.UDT_BROWSER_CHECK_ACTIONS = '1';
const { chromium, closeBridge, json, open, root } = require('./madrid_browser_check.cjs');

function response(page, path, method = 'GET') {
  return page.waitForResponse(r => new URL(r.url()).pathname === path && r.request().method() === method, { timeout: 60000 });
}

async function runJob(page, path, action) {
  const [accepted] = await Promise.all([response(page, path, 'POST'), action.click({ timeout: 25000 })]);
  assert(accepted.ok(), await accepted.text());
  const { job_id: jobId } = await accepted.json();
  const finished = await page.waitForResponse(async r => new URL(r.url()).pathname === `/api/jobs/${jobId}`
    && ['done', 'failed'].includes((await r.json()).status), { timeout: 180000 });
  const result = await finished.json();
  assert.equal(result.status, 'done', JSON.stringify(result));
  return result;
}

async function pickRoad(page, action, waitForDetour = false) {
  const canvas = page.locator('canvas').first();
  await canvas.waitFor();
  await canvas.scrollIntoViewIfNeeded();
  const map = await canvas.boundingBox();
  assert(map);
  for (let y = .25; y <= .75; y += .1) {
    for (let x = .3; x <= .71; x += .04) {
      await page.mouse.click(map.x + map.width * x, map.y + map.height * y);
      if (waitForDetour) await action.waitFor({ timeout: 1200 }).catch(() => {});
      if (await action.count() && await action.isEnabled()) return;
    }
  }
  assert.fail('No suitable road found on the map');
}

async function toggle(page, name) {
  const control = page.getByRole('switch', { name, exact: typeof name === 'string' });
  const previous = await control.getAttribute('aria-checked');
  await control.click();
  assert.notEqual(await control.getAttribute('aria-checked'), previous);
}

const city = 'madrid_core';
const reportName = process.env.UDT_BROWSER_DESKTOP === '1' ? 'presentation_browser_desktop.json' : 'presentation_browser_features.json';
const output = resolve(root, 'reports/madrid_core/completion_checks', reportName);

async function main() {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe' });
  const checks = {};
  const selected = process.argv.slice(2);
  async function check(name, path, exercise, network = city, width) {
    if (selected.length && !selected.includes(name)) return;
    let session;
    try {
      session = await open(browser, network, path, width);
      const { page, errors } = session;
      page.setDefaultTimeout(20000);
      const evidence = await exercise(page);
      assert.deepEqual(errors, [], 'Browser errors');
      checks[name] = { passed: true, evidence };
      console.log(`PASS ${name}`);
    } catch (error) {
      const pageErrors = session?.errors ?? [];
      const content = await session?.page.locator('main').innerText({ timeout: 2000 }).catch(() => '');
      checks[name] = { passed: false, error: String(error), page_errors: pageErrors, page_text: content?.slice(-2400) };
      console.error(`FAIL ${name}: ${error.message}`);
      process.exitCode = 1;
    } finally {
      await session?.ctx.close();
      const report = selected.length ? output.replace('.json', `_${selected[0]}.json`) : output;
      writeFileSync(report, JSON.stringify({ browser: browser.version(), checks }, null, 2) + '\n');
    }
  }

  try {
    const { runs } = await json(`/api/runs?network_id=${city}&only_animated=true&limit=300`);
    const showcase = runs.filter(run => run.group === 'showcase');
    const day = showcase.find(run => run.clock_start === 0);
    const [base, other] = showcase.filter(run => run.clock_start !== 0);
    assert(base && other);
    await Promise.all([
      (async () => {
        await check('city-switch', '/', async page => {
          await page.getByRole('button', { name: /^Greater Noida/ }).click();
          await page.waitForFunction(() => document.title.includes('Greater Noida'));
          await page.getByRole('button', { name: /^Madrid/ }).first().click();
          await page.waitForFunction(() => document.title.includes('Madrid') && localStorage.getItem('udt-city') === 'madrid_core');
          await page.getByText('Madrid validation results', { exact: true }).waitFor();
          return 'Switched cities in both directions and opened the Madrid validation results';
        });
        await check('measured-traffic', '/real', async page => {
          const daySelector = page.getByLabel('Day', { exact: true });
          await daySelector.waitFor();
          const dates = await daySelector.locator('option').evaluateAll(options => options.map(option => option.value));
          const current = await daySelector.inputValue();
          const next = dates.find(date => date !== current);
          assert(next);
          const [updated] = await Promise.all([
            page.waitForResponse(r => new URL(r.url()).searchParams.get('date') === next && r.url().includes('/observed?')),
            daySelector.selectOption(next),
          ]);
          assert(updated.ok());
          const timeline = page.getByRole('slider', { name: 'Traffic replay time' });
          await timeline.press('Home');
          await page.getByRole('button', { name: 'Play the day', exact: true }).click();
          await page.waitForFunction(() => Number(document.querySelector('[aria-label="Traffic replay time"]')?.value) > 0);
          await page.getByRole('button', { name: 'Pause', exact: true }).click();
          for (const metric of ['Speed', 'Occup.', 'Flow']) await page.getByRole('button', { name: metric, exact: true }).click();
          return 'Changed day and measurement, played, paused and sought in the observed record';
        });
        await check('live-replay', `/live?run=${base.run_id}`, async page => {
          const mapLayer = page.getByRole('switch', { name: 'Congestion', exact: true });
          const before = await mapLayer.getAttribute('aria-checked');
          await mapLayer.click();
          assert.notEqual(await mapLayer.getAttribute('aria-checked'), before);
          await page.getByRole('button', { name: 'Hide panel', exact: true }).click();
          await page.getByRole('button', { name: 'Show panel', exact: true }).click();
          if (await page.getByRole('button', { name: 'Pause', exact: true }).count()) {
            await page.getByRole('button', { name: 'Pause', exact: true }).click();
          }
          const time = page.getByRole('slider', { name: 'Simulation time' });
          await time.press('Home');
          const start = await time.inputValue();
          await time.press('End');
          assert.notEqual(await time.inputValue(), start);
          await page.getByRole('button', { name: 'Restart', exact: true }).click();
          assert.equal(await time.inputValue(), start);
          return { run: base.run_id, replay: 'Seek, restart, congestion layer and panel toggle' };
        });
        await check('traffic-day', '/day', async page => {
          const time = page.getByRole('slider', { name: 'Simulation time' });
          await page.waitForFunction(() => Number(document.querySelector('[aria-label="Simulation time"]')?.max) >= 80000, undefined, { timeout: 60000 });
          if (await page.getByRole('button', { name: 'Pause', exact: true }).count()) {
            await page.getByRole('button', { name: 'Pause', exact: true }).click();
          }
          await time.press('End');
          assert(Number(await time.inputValue()) >= 80000);
          await page.getByRole('button', { name: 'Restart', exact: true }).click();
          assert.equal(Number(await time.inputValue()), 0);
          return 'Recorded 24-hour replay, pause, timeline and restart';
        });
        await check('compare', `/compare?base=${base.run_id}&other=${other.run_id}`, async page => {
          await page.getByText('Whole-run metrics (scenario vs baseline)', { exact: true }).waitFor();
          await page.getByRole('button', { name: 'Swap', exact: true }).click();
          await page.waitForURL(url => url.searchParams.get('base') === other.run_id && url.searchParams.get('other') === base.run_id);
          await page.getByText('Whole-run metrics (scenario vs baseline)', { exact: true }).waitFor();
          return 'Swapped scenarios and reloaded the comparison metrics';
        });
        await check('commute', '/commute', async page => {
          const from = page.getByLabel('From', { exact: true });
          const to = page.getByLabel('To', { exact: true });
          await page.getByLabel('Simulated day used', { exact: true }).selectOption(day.run_id);
          await from.locator('option').nth(2).waitFor({ state: 'attached' });
          const choices = await from.locator('option').evaluateAll(options => [...new Set(options.map(o => o.value).filter(Boolean))]);
          assert(choices.length >= 2, 'Need two distinct stops');
          await from.selectOption(choices[0]);
          for (const dest of choices.slice(1, 6)) {
            const request = response(page, '/api/analysis/departure');
            await to.selectOption(dest);
            const result = await request;
            if (!result.ok()) continue;
            const data = await result.json();
            await page.getByText('Travel time by departure time', { exact: true }).waitFor();
            assert(data.path.length && data.rows.length);
            return { rows: data.rows.length, route_segments: data.path.length };
          }
          assert.fail('No suggested route between the selected locations');
        });
        await check('ai-tabs', '/ai', async page => {
          for (const name of ['Signal timing', 'Incident response', 'New experiments', 'Congestion forecasting']) {
            await page.getByRole('button', { name, exact: true }).click();
            assert(!(await page.locator('main').innerText()).includes('This page could not be shown'));
          }
          return 'Opened all four research tabs';
        });
        await check('experiments-csv', '/experiments', async page => {
          await page.getByPlaceholder('filter by name').fill(day.name);
          await page.getByText(day.name, { exact: true }).first().waitFor();
          const [download] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'CSV', exact: true }).click()]);
          assert.equal(download.suggestedFilename(), 'runs.csv');
          const stream = await download.createReadStream();
          let data = '';
          for await (const chunk of stream) data += chunk.toString();
          assert(data.includes(day.run_id));
          return 'The filtered CSV contains the selected run';
        });
        await check('print-report', `/report/${other.run_id}?baseline=${base.run_id}`, async page => {
          await page.getByText('Key findings', { exact: true }).waitFor();
          await page.evaluate(() => { window.print = () => { window.printRequested = true; }; });
          await page.getByRole('button', { name: /Print \/ save PDF/ }).click();
          assert(await page.evaluate(() => window.printRequested));
          const pdf = await page.pdf({ format: 'A4' });
          assert.equal(pdf.subarray(0, 4).toString(), '%PDF');
          return 'Report generated, print command invoked and PDF rendered';
        });
        await check('guided-tour', '/demo', async page => {
          const title = page.locator('h1');
          await page.getByRole('button', { name: 'Pause', exact: true }).click();
          const first = await title.innerText();
          await page.getByRole('button', { name: 'Next scene', exact: true }).click();
          await page.waitForFunction(initial => document.querySelector('h1')?.innerText !== initial, first);
          await page.getByRole('button', { name: 'Previous scene', exact: true }).click();
          await page.getByRole('heading', { name: first, exact: true }).waitFor();
          await page.getByRole('button', { name: 'Play', exact: true }).click();
          await page.getByRole('button', { name: 'Pause', exact: true }).waitFor();
          return 'Next, previous, pause and play';
        });
        await check('noida-observed-data-notice', '/real', async page => {
          await page.getByRole('heading', { name: /Greater Noida has no real traffic counts/ }).waitFor();
          return 'The website identifies the Greater Noida traffic as synthetic';
        }, 'greater_noida');
        await check('narrow-menu', '/', async page => {
          await page.getByRole('button', { name: 'Open menu' }).click();
          await page.getByRole('link', { name: 'Data & Platform', exact: true }).click();
          await page.waitForURL('**/platform');
          await page.getByText('Real data, new cities and the honest fine print', { exact: true }).waitFor();
          await page.getByRole('button', { name: 'Open menu' }).click();
          await page.getByRole('button', { name: 'Close menu' }).click();
          return 'Opened the narrow-screen menu, navigated to Data & Platform and closed the menu';
        }, city, 390);
        await check('live-map-controls', `/live?run=${base.run_id}`, async page => {
          await page.getByRole('button', { name: 'Study area', exact: true }).click();
          for (const name of ['Vehicles', 'Trails', 'Congestion', 'Signal heads', 'Queue heatmap', '3D buildings', 'Hospitals, metro, places']) {
            await toggle(page, name);
          }
          await toggle(page, 'Pollution map');
          for (const name of ['NOx', 'CO₂', 'Type', 'Speed', 'Offline', 'Map']) {
            await page.getByRole('button', { name, exact: true }).click();
          }
          await page.getByRole('button', { name: 'Offline', exact: true }).click();
          await page.getByRole('button', { name: 'Hide panel', exact: true }).click();
          const roadPanel = page.getByRole('button', { name: 'Close road panel' });
          await pickRoad(page, roadPanel);
          await roadPanel.click();
          await roadPanel.waitFor({ state: 'hidden' });
          return 'Toggled vehicle, queue, signal and place layers, pollutants, colours, basemap mode and road details';
        });
        await check('compare-layouts', `/compare?base=${base.run_id}&other=${other.run_id}`, async page => {
          await page.getByRole('button', { name: 'Side by side', exact: true }).click();
          const divide = page.getByRole('button', { name: 'Drag to compare' });
          assert.equal(await divide.count(), 0);
          await page.getByRole('button', { name: 'Swipe', exact: true }).click();
          const box = await divide.boundingBox();
          assert(box);
          await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
          await page.mouse.down();
          await page.mouse.move(box.x + box.width / 2 + 85, box.y + box.height / 2, { steps: 6 });
          await page.mouse.up();
          assert((await divide.boundingBox()).x > box.x + 30);
          await page.getByLabel('Filter runs: Baseline (left)').fill(other.name);
          await page.getByLabel('Run: Baseline (left)').selectOption(other.run_id);
          await page.waitForURL(url => url.searchParams.get('base') === other.run_id);
          return 'Both layouts, draggable comparison and filtered run selection';
        });
        await check('ai-forecast-explorer', '/ai', async page => {
          await page.getByText('Test error by model (lower is better)', { exact: true }).waitFor();
          const select = page.getByRole('combobox', { name: 'Held-out test run' });
          const ids = await select.locator('option').evaluateAll(opts => opts.map(o => o.value));
          const current = await select.inputValue();
          const id = ids.find(candidate => candidate && candidate !== current);
          assert(id);
          const [result] = await Promise.all([
            page.waitForResponse(r => {
              const url = new URL(r.url());
              return r.ok() && url.pathname === '/api/ml/forecast' && url.searchParams.get('run_id') === id;
            }),
            select.selectOption(id),
          ]);
          assert((await result.json()).pred.length > 0);
          const range = page.getByRole('slider', { name: 'Forecast issued at minute' });
          const before = await range.inputValue();
          await range.press('Home');
          assert.notEqual(await range.inputValue(), before);
          await page.getByText(/SIMULATED OUTCOME/).first().waitFor();
          return 'Model results render, and changing the run and forecast time updates the explorer';
        }, 'greater_noida');
        await check('experiment-tables', '/experiments', async page => {
          const table = page.getByRole('button', { name: 'E2_signal_runs.csv', exact: true });
          await table.click();
          const [download] = await Promise.all([
            page.waitForEvent('download'), page.getByRole('button', { name: 'download', exact: true }).click(),
          ]);
          assert.equal(download.suggestedFilename(), 'E2_signal_runs.csv');
          assert((await download.createReadStream()).readable);
          const figure = page.locator('img[src^="/api/figures/"]').first();
          await figure.scrollIntoViewIfNeeded();
          await page.waitForFunction(() => document.querySelector('img[src^="/api/figures/"]')?.naturalWidth > 0);
          return 'Opened a results table, downloaded its CSV and loaded a report figure';
        });
      })(),
      (async () => {
        await check('incident', '/control', async page => {
          const action = page.getByRole('button', { name: 'Analyse responses' });
          await pickRoad(page, action);
          await page.getByRole('button', { name: '1', exact: true }).click();
          const job = await runJob(page, '/api/control/incident', action);
          await page.getByText(job.analysis.recommendation, { exact: true }).first().waitFor();
          return { job: job.status, rankings: job.analysis.ranking.length };
        });
        await check('detour', '/detour', async page => {
          const action = page.getByRole('button', { name: /^Run the detour study/ });
          await pickRoad(page, action, true);
          await page.getByRole('button', { name: '1', exact: true }).click();
          const job = await runJob(page, '/api/analysis/detour-study', action);
          await page.getByText(job.analysis.ranking[0].option, { exact: true }).first().waitFor();
          return { job: job.status, rankings: job.analysis.ranking.length };
        });
        await check('what-if', '/lab', async page => {
          await page.getByRole('button', { name: /^Low\b/ }).click();
          const job = await runJob(page, '/api/runs', page.getByRole('button', { name: 'Run simulation' }));
          assert.equal(job.result.status, 'ok');
          await page.getByRole('link', { name: 'Watch replay' }).waitFor();
          return { status: job.result.status, run: job.result.run_id };
        });
        await check('rainy-what-if', '/lab', async page => {
          await page.getByRole('button', { name: /^Low\b/ }).click();
          await page.getByRole('button', { name: /^Light rain/ }).click();
          await page.getByLabel(/Random seed/).fill('4901');
          await page.getByLabel('Compare against').selectOption('clear_weather');
          const job = await runJob(page, '/api/runs', page.getByRole('button', { name: 'Run simulation' }));
          assert.equal(job.result.status, 'ok');
          assert.equal(job.baseline.status, 'ok');
          assert.equal((await json(`/api/runs/${job.result.run_id}`)).scenario.weather, 'light_rain');
          assert.equal((await json(`/api/runs/${job.baseline.run_id}`)).scenario.weather, 'clear');
          await page.getByRole('link', { name: /Side-by-side/ }).click();
          await page.getByText('Whole-run metrics (scenario vs baseline)', { exact: true }).waitFor();
          return { rain: job.result.run_id, clear_reference: job.baseline.run_id };
        });
        await check('platform-geh', '/platform', async page => {
          assert(await page.getByRole('button', { name: 'Build the twin' }).isDisabled());
          const search = page.getByPlaceholder(/Search runs/);
          await search.fill(day.name);
          await page.getByText(day.name, { exact: true }).first().click();
          const field = page.getByPlaceholder(/edge,begin_s,end_s,count/);
          const file = page.locator('input[type=file]');
          const action = page.getByRole('button', { name: '3. Check' });
          const csv = 'edge,begin_s,end_s,count\n137355366#1,0,3600,950\n';
          await file.setInputFiles({ name: 'demo-counts.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
          await page.waitForFunction(value => document.querySelector('textarea')?.value === value, csv);
          const [valid] = await Promise.all([response(page, '/api/calibration/geh', 'POST'), action.click()]);
          assert(valid.ok(), await valid.text());
          const data = await valid.json();
          assert.equal(data.rows.length, 1);
          assert.equal(data.rows[0].edge, '137355366#1');
          assert.equal(data.rows[0].observed_vph, 950);
          await page.getByText('Counts with GEH < 5', { exact: true }).waitFor();
          await field.fill('edge,begin_s,end_s,count\n137355366#1,bad,3600,950\n');
          const [invalid] = await Promise.all([response(page, '/api/calibration/geh', 'POST'), action.click()]);
          assert.equal(invalid.status(), 422, await invalid.text());
          await page.getByText(/row 2/i).first().waitFor();
          return 'Uploaded counts, displayed GEH and rejected a malformed interval';
        });
        await check('scenario-options', '/lab', async page => {
          const run = page.getByRole('button', { name: 'Run simulation' });
          await page.getByRole('button', { name: 'Time of day', exact: true }).click();
          await page.getByRole('button', { name: /^Morning rush/ }).click();
          await page.getByRole('button', { name: 'Weekend', exact: true }).click();
          await page.getByRole('button', { name: /^Indian mixed traffic/ }).click();
          await toggle(page, /^No-entry for trucks/);
          await page.getByRole('slider', { name: /Odd-even/ }).press('ArrowRight');
          await page.getByRole('slider', { name: /Car trips moved to buses/ }).press('ArrowRight');
          await page.getByRole('button', { name: /^Heavy rain/ }).click();
          await page.getByLabel('Compare against').selectOption('clear_weather');
          await page.getByRole('button', { name: 'Road closure', exact: true }).click();
          assert(await run.isDisabled());
          await pickRoad(page, run);
          await page.getByRole('button', { name: /^Smart split/ }).click();
          await page.getByRole('slider', { name: /^to detour 1/ }).press('Home');
          await page.getByRole('button', { name: 'Remove disruption' }).click();
          assert(await run.isEnabled(), 'Removing the last closure must clear Smart Split validation');
          await toggle(page, 'Ambulance green corridor');
          await page.getByText('Click where the ambulance starts', { exact: true }).waitFor();
          assert(await run.isDisabled());
          await toggle(page, /^Green corridor \(/);
          await toggle(page, 'Ambulance green corridor');
          await page.getByText('Click where the ambulance starts', { exact: true }).waitFor({ state: 'hidden' });
          await page.getByRole('button', { name: 'actuated', exact: true }).click();
          assert(await run.isEnabled());
          return 'Weekends, mixed fleet, truck restriction, policies, weather baseline, map disruption, smart split, ambulance and signal choices';
        }, 'greater_noida');
        if (process.env.UDT_BROWSER_DESKTOP === '1') {
          await check('new-network-validation', '/platform', async page => {
            const button = page.getByRole('button', { name: 'Build the twin' });
            assert(await button.isDisabled());
            await page.getByPlaceholder('name, e.g. noida_sector_18').fill('presentation_bbox_check');
            for (const [name, value] of Object.entries({ 'west lon': '77', 'south lat': '28', 'east lon': '77.5', 'north lat': '28.5' })) {
              await page.getByPlaceholder(name, { exact: true }).fill(value);
            }
            const [result] = await Promise.all([response(page, '/api/networks/build', 'POST'), button.click()]);
            assert.equal(result.status(), 422);
            const { detail } = await result.json();
            assert.match(detail, /too large/);
            await page.getByText(detail, { exact: true }).waitFor();
            return 'The form rejects an oversized area and shows the reason';
          });
        }
        const animationId = process.env.UDT_BROWSER_ANIMATION_RUN;
        if (animationId) {
          await check('generate-vehicle-animation', `/live?run=${animationId}`, async page => {
            const job = await runJob(page, `/api/runs/${animationId}/animate`, page.getByRole('button', { name: 'Generate vehicle animation' }));
            assert.equal(job.result.status, 'ok');
            await page.getByRole('button', { name: 'Generate vehicle animation' }).waitFor({ state: 'hidden' });
            const detail = await json(`/api/runs/${animationId}`);
            assert.equal(detail.animated, true);
            return { status: job.status, run: animationId };
          });
        }
      })(),
    ]);
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; }).finally(closeBridge);
