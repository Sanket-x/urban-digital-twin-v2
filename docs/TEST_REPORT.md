# Test report

**Last full execution:** 3 November 2026, Windows 11, Python 3.11.9, SUMO 1.27.1 (libsumo).
**Command:** `python -m pytest -q`.
**Result: 165 passed, 0 failed, 5 skipped (37.7 s); the 5 skipped are the opt-in browser tests.** The only warning is a Starlette deprecation notice about
`httpx` in FastAPI's test client. `python -m ruff check .` (rules E, F, W, B): all checks passed.

**Publishable copy.** The suite was also run in a folder holding only the files git would publish
(`git ls-files -co --exclude-standard`, 18 MB: no downloads, runs or trained models): **145 passed, 13 skipped**
(22.1 s). The skipped tests need local data that is git-ignored and re-creatable (Madrid counts, stored runs).

Version 1 was also run in a **fresh virtual environment** created from `requirements.txt` alone (no cache):
`cli.py check` reported all components OK and 85 passed (28.3 s). The fresh-virtual-environment check has not been
repeated since; CI installs from `requirements.txt` on every push.

## 1. Automated tests by area

| File | Tests | What is verified |
|---|---|---|
| `test_config.py` | 14 | default config loads; invalid bounding boxes, overlapping seed sets, bad demand and profiles and a missing file are rejected; overrides merge and are re-validated; the signal join can be switched off; models, tables and incident sites are kept per city; static-export paths per city; **static-export windows match the replay** |
| `test_osm_and_network.py` | 5 | OSM clipping splits ways at the boundary and drops dangling restrictions; tag statistics; grid network validity; missing network raises; **the committed study network satisfies the signal rule** (no single-phase signals, none inside roundabouts) |
| `test_demand_scenario_routing.py` | 22 | peak profile mean = 1; Poisson departure counts match the rate; demand validation; **same seed gives identical demand and different seeds differ**; every generated OD pair is routable; scenario hashing ignores display names and irrelevant fields; JSON round-trip; 11 invalid scenarios rejected; unknown closure edges rejected; router handles closures, measured costs and alternatives |
| `test_metrics.py` | 4 | tripinfo, summary and statistics parsers; **hand-computed metric values** (delay incl. never-inserted vehicles, throughput window, stranded vehicles not counted as completed, completed + unfinished + stranded = loaded); comparison direction (lower vs higher is better); CIs and paired statistics |
| `test_simulation.py` | 11 | baseline run produces all outputs; cache returns identical metrics; **forced re-run is deterministic**; for none/broadcast/dynamic: closed road carries 0 vehicles while closed, reopens on schedule, events logged, reroutes happen, trip accounting balances; closure active at run end is logged; invalid plan, network and edge errors; predictive needs a model; **a simulated SUMO crash is reported as a failed run with a log**; missing SUMO gives an install hint; failing tool calls raise |
| `test_optimization.py` | 11 | green-phase detection; **the decoder is feasible for 500 random (even out-of-range) vectors** (min green, fixed transitions, common cycle); cycle lower bound respects min green; violations detected; CEM minimises a known quadratic; teleport penalty; default, decoded and actuated plans all run in SUMO and get distinct run ids |
| `test_ml.py` | 5 | congestion classes; features complete, bounded and NaN-free; **no future leakage** (changing data after t leaves the features at t unchanged); training and evaluation, persistence = last-5-min mean, interval coverage in [0, 1], save/load and online prediction; historical-average fallbacks |
| `test_storage_and_e2e.py` | 2 | registry round-trip (idempotent upsert, failed runs, deletion, experiment links); **end-to-end: configure → validate → simulate baseline and closure (dynamic) → metrics → store → retrieve → compare → comparability warnings** |
| `test_dashboard.py` | 8 | all six Streamlit pages render without exceptions (AppTest); the scenario form rejects an invalid closure before any simulation starts |
| `test_api.py` | 10 | web API: status/config; `/api/health`; unknown `/api/*` routes give a JSON 404; ids with unsafe characters rejected (400); geometry matches the network; unknown networks and path-traversal names rejected; run data shapes consistent; **binary trajectory format** (offsets, monotonic time per vehicle, coordinates inside the study area, trailing vehicle-type bytes); 404 for runs without trajectories; job creation validates input (422) without starting simulations; comparison and detours; contingency-plan selection picks the lowest training objective; **job queue: jobs beyond the parallel limit wait as "queued", and beyond the queue limit the API answers 429** |
| `test_features_v2.py` | 45 | **version-1 run ids unchanged** by the version-2 scenario fields; every new field changes the key; JSON round-trip of nested fields; invalid version-2 scenarios rejected; 24-hour scenario and clock labels; daily curve hits hour midpoints and wraps; mix shares; **weather calibration reproduces the published capacity reductions**; yellow transitions; place classification and building heights; **the emission device does not change traffic**; a mixed-traffic daily run; the daily curve controls volume; weather slows traffic; all disruption kinds; max-pressure switches and completes; ambulance with and without pre-emption; split detours; events and policies change demand; forecast target window; NOx recorded per road |
| `test_api_v2.py` | 16 | version-2 config (packages, curves, mixes, weather sources, disruptions); places and buildings; detour advisor; **a road with no detour inside the twin is explained instead of showing a 0 km path**; run tags and trajectory type bytes; baseline modes; AI report and map; departure advisor (never faster than the empty road); GEH and calibration validation; scenario and analysis input validation; playbook endpoint; **forecast horizons 5/15/30 min** (invalid horizon rejected); **ranking puts options that abandon more trips last**; diversion-board positions; the ML endpoints follow the selected city |
| `test_wording.py` | 6 | **AI report delay finding** with and without the note about removed (stranded) trips; **Work Zone summary**: least harmful option, seeds disagreeing on the sign (run-to-run noise), less delay in every seed, no result |
| `test_browser.py` (opt-in: `UDT_BROWSER_TESTS=1`, needs `requirements-dev.txt`) | 5 | real browser (Playwright, Chromium or Edge) against the production build: **all 14 pages of both cities open** with no error screen, no page or console errors and no failed or 5xx requests; the map draws and its MapLibre worker loads; AI report page; an unknown stored city falls back; no horizontal scrolling at 375 px |
| `test_realdata.py` | 6 | city registry; configuration follows the selected city; the demo city has no observed data; Madrid detectors and observed days; observed-day array shapes; **the Madrid weekday morning peak is above the weekend** (skipped when the Madrid counts are not built) |

Simulation tests run on a 4×4 synthetic grid built into a temporary folder, so they never touch the real
experiment registry. Dashboard and API tests read the committed study network and the local registry read-only.

## 2. Other verification executed

| Check | Result |
|---|---|
| `npm run build` (TypeScript `tsc -b` strict mode + Vite production build) | passes, no type errors |
| Web app in the browser (Vite dev server) | all six pages render with live backend data and no application errors; a scenario was configured and run end-to-end from the Scenario Lab, then compared side-by-side with its auto-generated baseline |
| Production build served by `cli.py serve` | Home and Live Twin verified (animated replay, no console errors); the other pages share the same bundle |
| Fresh-environment install (`pip install -r requirements.txt` in a new venv) | `pip check` clean; `cli.py check` all OK; 85 tests passed |
| Deterministic re-run of experiment tables from cache (`cli.py experiment incidents`) | identical tables; trip accounting balanced for all 320 E3 runs |
| Version-2 legacy check: 4 stored version-1 runs re-simulated with the version-2 runner | identical metrics; 1,166 stored run ids recomputed and unchanged |
| Production build (`npm run build`) and `cli.py serve`, 14 October 2026 | all 14 pages opened in the browser (Home, Guided demo, Live Twin with the 5/15/30-min forecast selector, Traffic Day, Scenario Lab, Compare, Control Room with the playbook, Detour Advisor, Work Zone, When to leave, AI Lab, Experiments, Platform, AI report): no console errors |
| Production build and `cli.py serve`, 2 November 2026, both cities | Home, Live Twin, AI Lab, Control Room and Guided demo for Greater Noida and Madrid, plus Real traffic for Madrid: pages render, maps draw, no error screens and no console errors from the new build; map tooltips still render after HTML escaping |
| Static public demo (`cli.py export-static`, 683 files, 344.8 MB), 2 November 2026 | served with a plain static file server: Home, Live Twin, AI Lab and Guided demo for both cities; every data request answered 200; the AI Lab forecast maps draw for both cities |
| Narrow screen (375 px), 2 November 2026 | 13 routes: no page-level horizontal scrolling |
| Dependency audit, 2 November 2026 | `pip-audit -r requirements.txt`: no known vulnerabilities. `npm audit` (all packages, incl. dev): **0 vulnerabilities** after the upgrades listed in `SECURITY.md` (MapLibre 6, React Router 7, Vite 6, Vitest 4) |
| Frontend unit tests (`npm test`, Vitest 4), 2 November 2026 | 15 passed: number grouping per city, HTML escaping, sun position and daylight for Madrid and Greater Noida, API requests carry the selected city |
| Browser tests (`tests/test_browser.py`), 2 November 2026 | 5 passed (188 s) on the production build with Playwright Chromium |
| Docker image built on the development laptop (Docker Desktop 29.7.2), 2 November 2026 | `docker build` succeeded (4.86 GB); the container answered `/api/health`, `/api/status`, the web page and a JS asset with 200 |
| API hardening, 2 November 2026 | `/api/health` answers; `/docs` answers 200; security headers present on responses; unknown API routes return JSON 404 |
| Streamlit analyst console, 2 November 2026 (Streamlit 1.66.1) | starts; `/_stcore/health` answers "ok" |
| Madrid feature check, 2 November 2026 (production build, `cli.py serve`) | every Madrid read endpoint answers; simulation jobs started through the API (Scenario Lab run, Control Room, Detour study, Work Zone) finish; in the browser: Live Twin (AI forecast 5/15/30 min, AI vs reality, road panel), Traffic Day (day and night lighting), Scenario Lab, Compare, Control Room, Detour Advisor, Work Zone (a full study run from the page), When to leave, Real traffic, AI Lab, Experiments, Platform (GEH check with test counts), Guided demo (all 8 scenes) and AI report |

## 3. Defects found by testing and fixed

| Defect | Found by | Fix |
|---|---|---|
| Removed (stranded) vehicles counted as completed trips | inconsistency noticed in a smoke run, then a regression test | `finished` excludes `vaporized`; stored runs recomputed |
| Closure test assumed the run outlasts the closure; boundary of the "closed" flag at the lift time | failing tests | tests redesigned around documented semantics (flag = state at interval end) |
| Map component collapsed to height 0 (conflicting CSS position classes) | browser verification | wrapper restructure |
| CARTO basemap now requires an API key ("API KEY REQUIRED" watermark) | browser verification | switched to dimmed OSM tiles |
| Run list in the Live Twin panel collapsed; detour hidden under traffic layers; baseline missing from compare dropdown | browser verification | layout, layer order and dropdown fixes |
| libsumo silently unavailable in worker processes (DLL clash), ~10× slower | performance investigation | import order in `src/__init__.py`; fallback now logs a warning |
| Version 2: ambulance pre-emption deadlock, max-pressure gridlock, showcase names overwritten, departure advisor faster than free flow, E6 baseline, E1b target, playbook ranking | experiments, review of results, tests | see `METHODOLOGY.md` §5 (defects table) |
| Playbook experiment crashed: `sumolib` returns roundabout edges as id strings | experiment queue | handle both ids and edge objects |
| Emission test passed without testing anything: the extra SUMO option was never added to the command | lint (ruff B007: loop variable `extra` unused) | the option is now passed; the test still passes |
| Simulations started from the web app had no limit: many clicks started many SUMO processes at once | review for deployment | job queue with `UDT_MAX_PARALLEL_JOBS` / `UDT_MAX_QUEUED_JOBS`; HTTP 429 when full |
| One map error in the console ("'container' must be a String or HTMLElement") when a map was removed while MapLibre was still loading | browser console | MapLibre passed to the map component directly instead of being loaded lazily |
| Road, place and detector names went into tooltip HTML unescaped | security review | names are HTML-escaped |
| Static demo: the AI Lab forecast explorer showed a spinner forever (it picked a run whose forecasts were not exported) | browser check of the static export | only runs with exported forecasts are offered, the time slider stops at minute 60 there, and a failed forecast now shows an error instead of a spinner |
| A city id stored in the browser that does not exist left the app without a city | browser check | the app falls back to the first city |
| Madrid: simulations started from the web pages ran on Greater Noida (the city was not sent with the request) | Madrid feature check | every request now carries the selected city |
| Map lighting (sun position) was computed for Delhi, so Madrid evenings were dark | Madrid feature check | sun position from each city's coordinates, time zone and date |
| Control Room and AI report called a lower delay with an incident an improvement when it came from removed (stranded) trips | Madrid feature check | the text explains that removed trips stop counting delay |
| Work Zone called a negative "extra delay" the least harmful result without saying it was within run-to-run noise; gridlock counts had no reference | Madrid feature check | the summary says when the seeds disagree, and each option shows the teleports of the same window without works |
| Detour Advisor showed "normal path 0 km" and no reason for roads fed only from the edge of the modelled area | Madrid feature check | the 0 km box is hidden and the API gives the reason |
| Live Twin: the clicked road, followed vehicle and forecast error were only visible on screens 1280 px and wider | Madrid feature check (narrow window) | shown above the playback bar on smaller screens |
| Madrid numbers used Indian digit grouping (1,51,257) | Madrid feature check | grouping follows the selected city |
| Greater Noida wording on Madrid pages (truck ban, Expo, site ids, "assumed" day curve, Pari Chowk) | Madrid feature check | shown only for the city it applies to |

## 4. Not covered (known gaps)

- Long version-2 jobs started from the web app (Control Room, Detour study, Work Zone) are tested for input
  validation only; their simulations were exercised manually and through the experiments.
- No load testing of the web API with concurrent users; the job queue caps simulations, but read requests are
  not rate-limited (single-user or small-team tool, see `SECURITY.md`).
- Validation against real traffic exists only for Madrid and is not finished: the deployed demand reaches GEH < 5
  on 12 % of held-out detectors against a target of 85 % (see `RESULTS.md`). Greater Noida has no real counts.
  Calibration tests on 2-3 November 2026 (same targets and held-out detectors, results in `experiments/madrid/cal_*`)
  found that the network delivers well under half of the counted flow (simulated / observed 0.34). Weighting the
  route pool to arterial entries and capping minor entries at 300 veh/h/lane raised held-out GEH < 5 to 18-21 %;
  adding driver parameters (sigma 0, tau 0.9 s, minGap 2 m, lcStrategic 5) with actuated signals reached 33 %
  held-out (30 % calibration, simulated / observed 0.61). These settings are not yet in the app: adopting them
  changes the Madrid demand and vehicle types, so all 633 stored Madrid runs, the Madrid models and the Madrid
  tables must be re-run. The variants were compared on the held-out detectors too, so the 33 % is optimistic.
