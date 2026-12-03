# AI Digital Twin for Urban Infrastructure

**Traffic simulation, congestion prediction and intelligent intervention optimisation for a real road network in
Greater Noida, India.**
B.Tech CSE capstone (CSET400C, Bennett University, 2026–27) · SDG 11 (primary) and SDG 9 (secondary)

> **Project status: under active development.** Core simulation, prediction and optimisation pipelines are
> working and tested; calibration, documentation and the web interface are still being extended. Interfaces and
> results may change.

> **What this is (and is not).** This is a *simulation-based digital-twin prototype*. The road network is real
> (OpenStreetMap). The traffic demand is **synthetic**, because no openly licensed counts were found for the area.
> Every speed, delay and queue shown is a **SUMO simulation output**. The twin is not connected to live sensors
> and makes no claim about real-world traffic in Greater Noida.

![Study network](reports/figures/network_overview.png)

## What it does

| Capability | How |
|---|---|
| Real network | OSM extract of Pari Chowk and the Alpha/Beta/Gamma arterial grid (3.9 × 3.9 km, 512 edges, 16 roundabouts, left-hand traffic), imported with SUMO `netconvert` and validated |
| Simulation | Eclipse SUMO 1.27.1 controlled in-process through **libsumo** (TraCI fallback), seeded and cached |
| Scenarios | low / medium / peak demand, road closures injected at run time, four incident responses, five signal plans |
| Metrics | travel time (mean/median/p95), total delay, throughput, queues, completed/unfinished/stranded trips, teleports (gridlock), runtime |
| ML | 5-minute-ahead edge congestion forecast (gradient boosting) vs. persistence and historical-average baselines, with 80 % prediction intervals |
| Optimisation | Cross-Entropy Method signal-timing search (31 variables, hard constraints) vs. default, Webster and actuated control; grid-searched congestion-aware rerouting vs. no response and broadcast |
| Evaluation | tuning on training seeds only; paired comparison on 10 held-out seeds with 95 % CIs, t-test, Wilcoxon and win counts |
| **Web app** | React + TypeScript + deck.gl: animated 3D replay of every simulated vehicle (trails coloured by speed), per-minute congestion colouring, live signal heads, pulsing closures and flowing detour routes; scenario lab (click a road to close it), synchronised side-by-side comparison, AI lab, experiment browser. Served by a FastAPI backend |
| Analyst console | Streamlit (`app.py`): lightweight alternative dashboard over the same data |

### Version 2 (details: [docs/FEATURES_V2.md](docs/FEATURES_V2.md))

| Capability | How |
|---|---|
| 24-hour day and traffic packages | assumed weekday/weekend demand curve; morning rush, midday, evening peak, night and full-day packages with a clock |
| Mixed Indian traffic | two-wheelers, cars, autos, buses, trucks with SUMO's sub-lane model (assumed shares, uncalibrated); ambulance |
| Disruptions | closure, lane closure, accident, waterlogging, VIP movement, signal failure; several at once |
| Weather | light rain, heavy rain, fog from published speed/capacity factors (HCM 2010, FHWA), calibrated at a test signal |
| Events and policies | event traffic at real places (India Expo Mart, hospitals, metro); odd-even, bus shift, truck no-entry |
| Control | max-pressure adaptive signals; ambulance green corridor (pre-emption) |
| Planning tools | Control Room (all responses to an incident simulated in parallel), Detour Advisor (what if everyone takes the detour), Work Zone planner (people affected over a day, measures), When-to-leave advisor, AI incident report (printable) |
| Environment | CO₂, fuel, NOx, PM per run (SUMO HBEFA4 model) |
| Map | 3D buildings (OSM; heights mostly estimated), places, day/night light, follow a vehicle, guided demo, presentation mode (P) |
| Platform | GEH calibration against field counts (template + guide), twin for another area from a bounding box, static export |

### Two cities: city / dataset selector

The menu has a **City / dataset** switch (`config/networks.yaml`). It changes the map, the runs and every page.

| City | Data | What works |
|---|---|---|
| Greater Noida | synthetic demand (simulation demo) | every tool above |
| Madrid (Chamartín / Ciudad Lineal, 2 × 2 km) | real 15-minute counts of 190 city detectors, Apr-Sep 2026, Ayuntamiento de Madrid open data (CC BY 4.0) | **Real traffic** page (replay any measured day, compare with a typical day, inspect any detector) **and the simulation tools** (Live Twin, Traffic Day, Scenario Lab, Compare, Control Room, Detour, Work Zone, When-to-leave, AI report) on demand estimated from those counts. A banner marks the results as indicative until the calibration passes. Madrid has its own AI experiments, run the same way on Madrid simulations (`scripts/madrid_ml.py`, outputs in `experiments/models/madrid_core/` and `reports/madrid_core/tables/`): congestion forecasting 5/15/30 min ahead (E1/E1b), ML-predictive rerouting, the incident playbook (E10), signal timing (E2 with CEM) and the shadow-twin sensor study (E6) with the city's real detector roads; the guided demo tells the Madrid story. Places (55: metro, hospitals, schools, markets) and 3,187 buildings come from an OSM extract (`python cli.py --config config/madrid.yaml build-places --download`); untagged heights are estimated from the median `building:levels` of tagged buildings of similar size in the same area |

How Madrid's simulation demand is made (same engine as Greater Noida, different inputs):

| | Greater Noida | Madrid |
|---|---|---|
| Who goes where | random OD weighted by road length (synthetic) | **4,759 routes fitted to real weekday 07:30-09:00 counts** (SUMO routeSampler), sampled by weight (`networks/madrid_core/demand_routes.csv`) |
| 24-hour curve | assumed | **measured**: mean hourly detector counts, 183 days, 177 detectors (`traffic_day.json`) |
| Low / medium / peak | E0 sweep: peak ≈ 10 % below breakdown onset (3000 → 2750 veh/h) | M0 sweep, same rule: onset 7000 → peak 6300 veh/h (`observed_demand.json`) |
| Vehicle mix | cars or assumed Indian mix | cars (the Indian mix does not apply) |

Honest status: the modelled Madrid network breaks down at about a quarter of the measured morning peak
(28,570 veh/h entering the area), and the calibration reaches GEH < 5 on 12 % of held-out detectors
(target 85 %). The pages therefore show Madrid results as indicative. Remaining causes and everything
tried are in [docs/TODO_ROADMAP.md](docs/TODO_ROADMAP.md) (section C).

Rebuild Madrid end to end:

```powershell
python scripts/madrid_pipeline.py --out experiments/madrid/v3 --install   # network, detectors, calibration
python scripts/madrid_demand.py --calibration experiments/madrid/v3       # route table + measured day curve
python scripts/madrid_runs.py sweep; python scripts/madrid_runs.py levels   # M0 sweep -> low/medium/peak
python scripts/madrid_runs.py showcase                                    # animated runs for the pages
python cli.py --config config/madrid.yaml build-places --download          # places + 3D buildings (Overpass, ODbL)
python scripts/madrid_ml.py roads ml playbook webster signals sensors --workers 6   # Madrid AI experiments
```

API: `GET /api/cities` (with demand source and calibration status), `/api/config?network_id=`,
`/api/v2/config?network_id=`, `/api/networks/{id}/detectors`, `/observed/days`, `/observed?date=`,
`/observed/profile` (`src/api/realdata.py`).

## Key results

See **[docs/RESULTS.md](docs/RESULTS.md)** (interpretation) and `reports/results_summary.md` (auto-generated
tables). All numbers come from the experiment code; none are typed in by hand.

All on held-out random seeds, paired with the baseline (10 pairs), from simulated traffic with synthetic demand:

| Question | Answer |
|---|---|
| Can ML forecast 5-minute edge congestion better than simple baselines? | **Yes, modestly.** Gradient boosting MAE 0.063 vs persistence 0.084 (−25 %) and historical average 0.066 (−4 %); calibrated 80 % intervals (80.5 % coverage). Not better on rows where speed changes |
| Does our CEM signal optimiser beat the baselines? | **No.** Actuated control cut peak delay by 33 % vs the default plan (10/10 seeds) and was never beaten. CEM won on training seeds but gridlocked on 2/10 unseen seeds at peak; a robust variant also gridlocked on 2/10 fresh seeds |
| Does rerouting help after a road closure? | **Depends on the site.** ML-predictive rerouting cut peak delay by 23.5 % at the moderate closure (10/10 seeds). At the Pari Chowk exit (6.7 km detour) every rerouting strategy caused gridlock (up to +207 %); doing nothing was best |
| Main methodological lesson | Policies tuned on a few seeds can look good and fail on unseen seeds because of rare gridlock: evaluate on held-out seeds and report failures |

Version 2 (same rules; mixed fleet unless stated; details in [RESULTS.md](docs/RESULTS.md#version-2-results)):

| Question | Answer |
|---|---|
| Max-pressure adaptive signals? | −19 % delay at medium demand (10/10); at peak one gridlock made the mean +36 % (n.s.). Actuated control remains best |
| Ambulance green corridor? | −6.2 % ambulance travel time on the longest route (10/10); smaller, non-significant gains on shorter routes; no measurable cost to other traffic |
| Weather? | Peak delay +24 % in heavy rain and +17 % in fog (10/10); light rain not significant at peak |
| What if everyone takes the detour? | At the moderate site sending 50–75 % of drivers cuts delay 11–16 %; sending 100 % overloads the detour. At the severe site any share is 3–10× worse |
| Odd-even / bus shift? | −31 % / −20 % delay and −17 % / −9.5 % CO₂ (10/10; optimistic: removed car trips are assumed to vanish) |
| Forecast 15/30 min ahead? | ML beats "no change" but not the historical average beyond 15 min; it catches more jams |
| How many sensors does the twin need? | **Cannot be answered with synthetic demand** (negative result: sensors add nothing over each road's usual speed) |

Madrid (same methods on Madrid simulations; demand from real counts, **not yet calibrated, so indicative**;
details in [RESULTS.md](docs/RESULTS.md#madrid-results-real-detector-counts-not-yet-calibrated)):

| Question | Answer |
|---|---|
| Forecast 5 minutes ahead? | Gradient boosting MAE 0.079 vs persistence 0.097 (−19 %) and historical average 0.083 (−5 %); 80 % intervals cover 81 %. As in Greater Noida, not better where the speed changes or near closures |
| Forecast 15/30 min ahead? | Ties the historical average (within 0.002) and catches 12–14 points more jams |
| Best response to a closure (12 busiest roads, 3 seeds)? | Actuated signals on 6 roads, but because they replace the default programs of the whole area (≈ 60 veh·h on 11 of 12 roads, closure or not). Without changing the signals, **ML-predictive rerouting was best on 11 of 12 roads** (6–50 % less delay than doing nothing); rerouting was never harmful here |
| Best signal control (96 signals, 10 held-out seeds)? | The generated default programs (fixed 90 s cycles) nearly break down at peak; every alternative cuts peak delay by 77–83 % (10/10). **Max-pressure was best at every level** (−4 to −16 % vs actuated, 10/10); CEM ended 10 % worse than its Webster starting point |
| Do the city's real detector roads help the shadow twin? | Best jam recall of all placements (60 % vs 52 % without sensors) and −3 % MAE; small, because the runs repeat one estimated route table |

## Quick start (Windows 11, PowerShell)

```powershell
cd urban-digital-twin
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python cli.py check                       # verifies SUMO, libsumo, networks, model
python cli.py run --level peak --seed 1   # one simulation (~5-10 s)
```

Web app (needs Node.js 20+ once, to build the frontend):

```powershell
cd frontend; npm install; npm run build; cd ..
python cli.py serve                       # http://127.0.0.1:8000  (API + web app)
```

For a showcase replay on the home page, record one animated run first:

```powershell
python cli.py run --level peak --seed 1 --closure 63223299#0 --start 600 --end 2400 --response none --trajectories --name "Showcase peak closure (none)"
```

Streamlit analyst console (optional): `streamlit run app.py` (http://localhost:8501).
Frontend development with hot reload: `python cli.py serve` in one terminal, `cd frontend; npm run dev` in another
(http://localhost:5173, proxies `/api`).

Reproduce every experiment, table and figure (about 40 minutes with 8 worker processes):

```powershell
python cli.py experiment all --workers 8
python cli.py report
python -m pytest -q
```

Rebuild the network from OpenStreetMap (internet needed; otherwise the committed extract is used):

```powershell
python cli.py build-network --download
```

Detailed install notes and fixes for problems seen during development: **[docs/INSTALL_WINDOWS.md](docs/INSTALL_WINDOWS.md)**.

## Deployment

**Docker (Linux image, SUMO from the pip wheel):**

```bash
docker compose up --build          # http://localhost:8000
```

Runs, the registry and trained models are kept in the `udt-experiments` volume (`/app/experiments`). A fresh image
has no trained models or stored runs: train them inside the container (`docker compose exec web python cli.py
experiment ml`) or mount an existing `experiments/` folder. The image is built and smoke-tested in CI
(`docker-image` job); it has not been built on the development laptop, where Docker Desktop failed to start.

**Settings (environment variables):**

| Variable | Default | Meaning |
|---|---|---|
| `UDT_MAX_PARALLEL_JOBS` | `2` | simulation jobs running at the same time; the others wait as "queued" |
| `UDT_MAX_QUEUED_JOBS` | `20` | waiting + running jobs; beyond this the API answers HTTP 429 |
| `UDT_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | origins allowed to call the API from another port or host (comma-separated) |

**Operations.** `GET /api/health` is a cheap liveness probe (also the Docker `HEALTHCHECK`); `GET /api/status`
reports SUMO, networks, models and run counts. Unexpected errors return `{"detail": "internal error (id …)"}` and
the traceback goes to the server log under that id. Finished jobs are kept in memory for an hour; their runs stay
in the registry. Interactive API documentation: `http://localhost:8000/docs` (FastAPI).

**Read-only public demo.** `python cli.py export-static --out site` writes a static copy (both cities, showcase
runs, experiment tables and the AI forecasts of each showcase closure; about 345 MB) that any static host can serve,
for example GitHub Pages. The export includes a saved Madrid detector forecast for both horizons and all three
measures. Open **Madrid → Real Traffic → Open the saved forecast example**. Simulation jobs need the full installation.

For a Milestone 2 backup on a laptop, serve the exported folder over local HTTP instead of opening `index.html`
directly. Use `python -m http.server 8001 --bind 127.0.0.1 --directory <export-folder>` and open `http://127.0.0.1:8001`.
Use the live app at `http://127.0.0.1:8000` to demonstrate a new simulation job. The Madrid home page distinguishes
real detector results from the simulation calibration results. [Evaluation evidence](reports/madrid_core/completion_checks/RESULTS.md)

**Quality checks** (also run by CI on every push): `python -m ruff check .`, `python -m pytest -q`, and in
`frontend/` `npm test` (Vitest unit tests) and `npm run build` (TypeScript strict mode). Browser tests open every
page of every city in a real browser (Playwright; uses an installed Edge or Chrome, about 3 minutes):

```powershell
python -m pip install -r requirements-dev.txt
$env:UDT_BROWSER_TESTS = "1"; python -m pytest -q tests/test_browser.py
```

**Security.** The app has no login: run it on a trusted network or behind a reverse proxy that adds authentication
and TLS. Protections, the dependency audit and the upgrades that cleared the advisories are listed in
[docs/SECURITY.md](docs/SECURITY.md).

## Command reference

| Command | Purpose |
|---|---|
| `python cli.py check` | environment check |
| `python cli.py build-network [--download] [--grid-only]` | OSM → clipped extract → SUMO network (+ Webster/actuated plans, grid fallback) |
| `python cli.py run --level {low,medium,peak} --seed N [--closure EDGE --start S --end S --response {none,broadcast,dynamic,predictive}] [--plan NAME]` | single scenario |
| `python cli.py experiment {baseline,ml,signals,incidents,all} [--workers N] [--quick]` | controlled experiments E0–E3 |
| `python cli.py optimize-signals [--population P --iterations K --seeds 1,2,3 --name NAME]` | stand-alone CEM run |
| `python cli.py report` | figures (`reports/figures`) + `reports/results_summary.md` |
| `python cli.py serve [--port 8000]` | FastAPI backend + built React web app |
| `python cli.py run ... --trajectories` | also record vehicle positions and signal states for the animated replay |
| `python cli.py repair-metrics` | one-off migration of trip metrics for runs created before the stranded-vehicle fix |
| `python cli.py run --scenario-json scenarios/showcase/day24_mixed.json --trajectories` | any version-2 scenario from a JSON file (24-hour day, ambulance, monsoon, trade fair) |
| `python cli.py experiment v2 [--workers N]` | all version-2 experiments (E0b, E1b, E4–E10); single ones by name, e.g. `max-pressure`, `weather`, `playbook` |
| `python cli.py build-places` | hospitals, metro, landmarks and 3D buildings from OSM |
| `python cli.py export-static --out site [--with-day]` | static copy of the web app (no Python needed to view it) |

## Project structure

```
urban-digital-twin/
├── app.py                    Streamlit analyst console
├── cli.py                    command-line interface (incl. `serve` for the web app)
├── frontend/                 React + TypeScript web app (Vite, deck.gl, MapLibre, Tailwind, Recharts)
├── config/                   default.yaml, India-urban SUMO type map
├── data/raw|processed/       OSM download (raw, gitignored) and clipped extract (committed)
├── data/synthetic/           generated demand (gitignored, reproducible from seeds)
├── networks/                 greater_noida/ (OSM network + signal plans), grid_demo/ (offline fallback)
├── scenarios/                incident_sites.yaml
├── src/
│   ├── data/                 OSM, network build/validation, demand
│   ├── simulation/           scenario model, runner, routing, parallel, backend
│   ├── metrics/              parsers and metric definitions
│   ├── features/ models/     ML pipeline
│   ├── optimization/         signal plans, Webster/actuated, Cross-Entropy Method
│   ├── experiments/          E0–E3 protocols and statistics
│   ├── storage/              SQLite registry
│   ├── api/                  FastAPI backend for the web app
│   ├── visualization/ ui/    maps, charts, report figures, Streamlit pages
├── tests/                    pytest suite
├── experiments/              run outputs, registry, models (generated)
├── reports/                  tables/*.csv, figures/*.png, results_summary.md
└── docs/                     proposal, architecture, methodology, results, reports, viva prep
```

## Documentation

| Document | Content |
|---|---|
| [MILESTONE1_PROPOSAL](docs/MILESTONE1_PROPOSAL.md) | problem, SDGs, requirements, feasibility, risks, timeline |
| [MILESTONE2_DESIGN_MVP](docs/MILESTONE2_DESIGN_MVP.md) | design, MVP evidence, completed and remaining work |
| [FINAL_REPORT](docs/FINAL_REPORT.md) | complete capstone report |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | diagrams, data flow, schemas, technology choices |
| [METHODOLOGY](docs/METHODOLOGY.md) | hypotheses, metrics, experiment design, threats to validity |
| [RESULTS](docs/RESULTS.md) | results and interpretation, including failures |
| [DATASET_INVENTORY](docs/DATASET_INVENTORY.md) | data sources, licences, fields, limitations |
| [LITERATURE_REVIEW](docs/LITERATURE_REVIEW.md) | verified references, existing solutions, contribution |
| [TEST_REPORT](docs/TEST_REPORT.md) | executed test results |
| [SECURITY](docs/SECURITY.md) | threat model, server protections, dependency audit |
| [DEMO_GUIDE](docs/DEMO_GUIDE.md) | live demonstration script (version 1 and 12-minute version-2 demo) |
| [FEATURES_V2](docs/FEATURES_V2.md) | version-2 features, assumptions and sources |
| [FIELD_SURVEY_GUIDE](docs/FIELD_SURVEY_GUIDE.md) | how the team can collect counts and calibrate the demand |

## Data and licences

- Road network: **© OpenStreetMap contributors**, ODbL 1.0 (<https://www.openstreetmap.org/copyright>).
- Eclipse SUMO: EPL-2.0. Other libraries: BSD / MIT / Apache-2.0 (see `docs/DATASET_INVENTORY.md` §6).
- Web app basemap: OpenStreetMap standard tiles (© OpenStreetMap contributors), used lightly under the OSM tile
  usage policy; the app works offline without them (dark background, roads drawn from our own network).
- Synthetic demand and all simulation outputs are generated by this project.

## Limitations

Synthetic, uncalibrated demand (Madrid: estimated from real counts, calibration not yet passed); inferred signal locations and timings; default lane counts and assumed speed
limits; free-flow habitual routes; arterial roads only; models validated on simulated data only. Version 1 uses
passenger cars only; the version-2 mixed fleet, daily curve, event sizes, occupancy and policy compliance are
assumptions, and weather factors come from US freeway studies. See `docs/METHODOLOGY.md` §5.
