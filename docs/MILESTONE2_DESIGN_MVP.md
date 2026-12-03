# Milestone 2: Design, MVP and validation

Status at this milestone: the minimum viable product (MVP) and all planned analysis modules are implemented,
tested and exercised by controlled experiments. This document collects the design artefacts and the evidence.

## 1. Design artefacts

| Artefact | Where |
|---|---|
| System architecture (layered) | `ARCHITECTURE.md` §1 |
| Data-flow diagram | `ARCHITECTURE.md` §2 |
| Sequence diagram of a simulation run | `ARCHITECTURE.md` §3 |
| Use-case diagram | `ARCHITECTURE.md` §4 |
| Database schema (SQLite ER diagram) | `ARCHITECTURE.md` §5.1 |
| Scenario and edge-state schemas | `ARCHITECTURE.md` §5.2–5.3 |
| Class diagram | `ARCHITECTURE.md` §6 |
| Module map and technology choices | `ARCHITECTURE.md` §7–8 |

## 2. Implemented simulation workflow

1. **Network**: `python cli.py build-network`. OSM extract → clip to the study box → netconvert (left-hand
   traffic, India-urban speeds) → rule-based signals → validation report (`networks/greater_noida/network_info.json`).
2. **Scenario**: a typed `Scenario` with network, demand level, seed, optional closure, response strategy and
   signal plan. Validated against the network's edge ids before anything runs.
3. **Demand**: seeded synthetic trips → `duarouter` free-flow routes (cached per level and seed).
4. **Simulation**: SUMO via libsumo. Each step the runner applies closures and reroutes vehicles; every 10 s it
   samples all edges; every 60 s it aggregates edge states.
5. **Measurement**: SUMO tripinfo, summary and statistics outputs → metric set → `metrics.json`, Parquet tables,
   SQLite registry.
6. **Analysis**: comparison with a matching baseline, experiment statistics, ML forecasting and optimisation.

The same `run_scenario` function serves the dashboard (through a subprocess), the CLI and the parallel
experiment runner.

## 3. Web application (React + TypeScript, `frontend/`) and analyst console

The primary interface is a React web app served by a FastAPI backend (`python cli.py serve`). It was added after
the project owner asked for a more engaging, fully animated map demonstration. It reuses the same Python
simulation core.

| Page | What it shows | Backend data |
|---|---|---|
| Home | Full-screen animated 3D replay of a recorded run (vehicles, trails, congestion, closure pulse), live KPIs, pipeline, key findings, limitations | `/api/status`, replay endpoints, experiment tables |
| Live Twin | Any recorded run: play/pause, 10–120× speed, timeline with closure markers, layer toggles (vehicles, trails, congestion, signal heads, queue heatmap, detours), live counts and chart synced to the clock; one-click "generate animation" for runs recorded without trajectories | run detail, `/edges`, `/trajectories` (binary), `/signals`, `/timeseries`, `/detour` |
| Scenario Lab | Click any road to close it (detour preview), demand, strategy and signal-plan cards, validated job with live progress ring, automatic matching baseline, results vs baseline, links to replay and comparison | `POST /api/runs`, `/api/jobs/{id}`, `/api/compare` |
| Compare | Two synchronised animated maps (baseline vs scenario), metric-delta table, overlaid queue and vehicle charts, comparability warnings | `/api/compare`, replay endpoints |
| AI Lab | Forecasting (model vs baselines, importance, two-map forecast-vs-outcome explorer), signal timing (per-seed plot, convergence, paired stats), incident response (CI bars, contingency plans, grid search) | `/api/ml/*`, `/api/experiments/tables/*` |
| Experiments | Run history with search, CSV export and replay links; all result tables; figure gallery | `/api/runs`, tables, figures |

Verified in the browser during development: all pages render with no application errors; a scenario was
configured and run end-to-end from the Scenario Lab (moderate closure, ML-predictive response) and compared
side-by-side with its auto-generated baseline.

The Streamlit analyst console (`app.py`) remains as a lightweight alternative over the same registry:

| Page | Function | Backend data |
|---|---|---|
| Overview | status (SUMO, networks, stored runs, model), study area map, network facts, baseline KPIs, limitations, SDGs | `network_info.json`, registry, `E0_levels_summary.csv` |
| Network map | edges coloured by simulated relative speed, halting or vehicles for any 60-s interval of any run; closures; detour alternatives (k-shortest paths) | run `edge_states.parquet`, router |
| Scenario lab | validated form (demand, seed, duration, signal plan, closure, response parameters); runs SUMO with live progress; automatic matching baseline and comparison | `cli.py run` subprocess, registry |
| AI & optimisation | forecasting metrics, intervals, feature importance, live forecast on stored runs; CEM objective, constraints, convergence, held-out results, quick re-optimisation; incident-response grid search and paired results | `experiments/models`, `reports/tables` |
| Scenario comparison | baseline + up to 5 runs; abs/% changes; comparability warnings; bar, time-series and travel-time charts; CSV export | registry, run Parquet files |
| Experiments & reports | filterable run history, failures with errors, experiment list, all result tables with downloads, figures, Markdown summary | registry, `reports/` |

Expensive operations run only on explicit button presses (Streamlit forms). Ordinary widget changes never start
a simulation.

## 4. AI/ML and optimisation modules

| Module | Status | Evidence |
|---|---|---|
| Congestion forecasting (E1) | implemented, evaluated on held-out runs and unseen closure sites | `reports/tables/E1_ml_metrics.csv` |
| Signal optimisation, CEM (E2) | implemented; did **not** generalise; robust variant E2b on fresh seeds also failed at peak | `E2_*`, `E2b_*` tables and figures |
| Incident response, tuned rerouting and ML-predictive rerouting (E3) | implemented; grid search on training seeds; evaluated on 10 test seeds | `E3_*` tables and figures |

## 5. Test cases and execution results

See `TEST_REPORT.md` for the executed suite (unit, integration, end-to-end and dashboard smoke tests), with
results and the defects the tests found.

## 6. Baseline-versus-intervention comparisons

See `RESULTS.md`. In summary, on 10 held-out seeds with paired comparisons:

- **Signals at peak:** actuated control −33 % and Webster −30 % objective vs. the default fixed-time plan (10/10
  seeds each). The CEM plan tuned on 3 training seeds failed (2/10 seeds gridlock).
- **Forecasting:** gradient boosting −25 % MAE vs. persistence and −4 % vs. historical average; calibrated 80 %
  intervals.
- **Signals (robust variant, fresh seeds 21–30):** still 2/10 gridlocks at peak; actuated remains best.
- **Incident response:** ML-predictive rerouting −23.5 % (peak) and −5.2 % (medium) at the moderate closure, 10/10
  seeds; every rerouting strategy worsened the severe Pari Chowk exit closure at peak (up to +207 %); broadcast
  helped the severe site at medium demand (−10.3 %, 9/10).

## 7. Completed and remaining work

| Area | Completed | Remaining / possible extensions |
|---|---|---|
| Data | OSM acquisition, clipping, validation, provenance; synthetic demand | real traffic counts (if any become available) for calibration |
| Simulation | baseline, demand levels, closures, 4 responses, 5 signal plans, caching, parallel runs | mixed traffic and sub-lane model; residential street layer |
| ML | forecasting with baselines, intervals, leakage tests | spatio-temporal deep models only if real data is obtained |
| Optimisation | CEM signals (+ robust variant), rerouting grid search | max-pressure control; robust objectives such as CVaR |
| Web app | React/deck.gl web app (6 pages, animated replays, side-by-side comparison) + Streamlit console, all backed by real outputs | user study with planners |
| Testing | automated pytest suite, end-to-end test, fresh-install test | CI pipeline (GitHub Actions on Windows) |
| Documentation | proposal, architecture, methodology, dataset inventory, literature, results, test report, demo, viva | team-specific contribution records (by the students) |
