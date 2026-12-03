# System architecture

The diagrams use Mermaid, which renders on GitHub, in VS Code (Markdown Preview Mermaid Support) and on
mermaid.live.

## 1. Layered architecture

```mermaid
flowchart TB
    subgraph UI["Presentation"]
        WEB["React + TypeScript web app (frontend/)<br/>deck.gl animated map, Recharts"]
        API["FastAPI backend (src/api/server.py)"]
        APP["Streamlit analyst console (app.py, src/ui/*)"]
        CLI["Command-line interface (cli.py)"]
    end
    subgraph EXP["Experiment orchestration (src/experiments)"]
        E0["E0 baseline and demand sweep"]
        E1["E1 congestion forecasting"]
        E2["E2 signal optimisation"]
        E3["E3 incident response"]
        PAR["parallel runner (process pool)"]
    end
    subgraph CORE["Digital-twin core"]
        RUN["Simulation runner (src/simulation/runner.py)"]
        RT["Router (scipy csgraph Dijkstra)"]
        SC["Scenario model and validation"]
        MET["Metric extraction (src/metrics)"]
    end
    subgraph AI["Intelligence"]
        FEAT["Feature engineering (src/features)"]
        ML["Forecasting models (src/models)"]
        OPT["Signal optimiser (CEM, src/optimization)"]
    end
    subgraph DATA["Data layer"]
        OSM["OSM acquisition and clipping (src/data/osm.py)"]
        NET["Network build and validation (src/data/network.py)"]
        DEM["Synthetic demand (src/data/demand.py)"]
        REG[("SQLite registry")]
        FILES[("Parquet / JSON run outputs")]
    end
    SUMO[["Eclipse SUMO via libsumo (TraCI fallback)"]]

    WEB -- "REST + binary trajectories" --> API
    API -- "subprocess: cli.py run --trajectories" --> CLI
    API --> REG
    API --> FILES
    APP -- "subprocess: cli.py run" --> CLI
    APP --> REG
    APP --> FILES
    CLI --> EXP
    CLI --> RUN
    EXP --> PAR --> RUN
    E1 --> FEAT --> ML
    E2 --> OPT --> PAR
    RUN --> SC
    RUN --> RT
    RUN --> DEM
    RUN <--> SUMO
    RUN --> MET --> FILES
    RUN -. "predictive response" .-> ML
    PAR --> REG
    OSM --> NET --> SUMO
```

**Responsibilities and separation.** Neither UI runs SUMO in its own process. It launches `cli.py run` as a
subprocess and reads results from the registry and run files. A simulator crash therefore cannot take down the web
app, and libsumo's one-simulation-per-process limit is respected. Every simulation, whether started from the
dashboard, the CLI or an experiment, goes through `run_scenario`, so all paths share validation, caching, metrics
and storage.

### 1.1 Web app data path (animated replay)

1. A run started from the web app sets `--trajectories`: every 5 s the runner stores each vehicle's position and
   speed (`trajectories.parquet`) and every 2 s every signal's state string (`tls_states.parquet`). Reading
   positions does not change SUMO's state, so metrics are identical with or without recording.
2. `GET /api/runs/{id}/trajectories` converts network metres to WGS84 with the network's own projection (pyproj)
   and returns a compact **binary** buffer: `int32 n_veh, int32 n_pts, int32 offsets[n_veh+1]`, then
   `float32 t[], lon[], lat[], speed[]`. That is about 4 MB for a 2,700-vehicle peak hour, versus about 10 MB and
   10 s for JSON.
3. The browser maps the buffer directly to typed arrays and feeds deck.gl binary attributes: a `TripsLayer`
   for trails, plus per-frame interpolated positions (binary search per vehicle) for the vehicle heads. The
   playback clock is a `requestAnimationFrame` loop at a user-chosen 10 to 120× real time.
4. Road colours come from the per-minute edge-state matrix (`/edges`); signal heads come from state changes
   (`/signals`) mapped to each controlled lane's stop line; closures come from the recorded `closed` flags, so
   markers appear exactly while the road was closed.

| Endpoint | Purpose |
|---|---|
| `GET /api/status`, `/api/config` | backend health, demand levels, sites, plans, strategies |
| `GET /api/networks/{id}/geometry` | edges (WGS84 polylines), signal stop lines, bounds |
| `GET /api/networks/{id}/detour?edge=` | k-shortest detours around a closure |
| `GET /api/runs`, `/api/runs/{id}` | run list (filters) and detail (scenario, metrics, events) |
| `GET /api/runs/{id}/edges`, `/timeseries`, `/signals`, `/trajectories` | replay data |
| `GET /api/runs/{id}/baseline`, `/api/compare?base=&other=` | matching baseline and metric deltas |
| `POST /api/runs`, `POST /api/runs/{id}/animate`, `GET /api/jobs/{id}` | validated scenario jobs with progress |
| `GET /api/ml/report`, `/api/ml/forecast?run_id=&t=` | model report; forecast vs simulated outcome |
| `GET /api/experiments/tables[/name]`, `/api/figures/{name}` | experiment tables and figures |

## 2. Data flow

```mermaid
flowchart LR
    A["OSM API extract<br/>(ODbL)"] --> B["clip_osm<br/>(bbox, road classes)"]
    B --> C["netconvert pass 1<br/>(lefthand, joins, roundabouts)"]
    C --> D["signal rule<br/>(select junctions)"]
    D --> E["netconvert pass 2/3<br/>(add / prune signals)"]
    E --> F[("network.net.xml")]
    G["Scenario<br/>(level, seed, incident,<br/>response, plan)"] --> H["DemandSpec → trips<br/>(seeded NHPP)"]
    F --> H --> I["duarouter<br/>(free-flow routes)"]
    I --> J["SUMO run via libsumo<br/>+ incident/response logic"]
    F --> J
    K["signal plan<br/>(default/webster/actuated/cem)"] --> J
    J --> L["tripinfo, summary, statistics"]
    J --> M["edge states<br/>(10 s samples → 60 s)"]
    L --> N["metrics.json"]
    M --> O["features → ML forecaster"]
    N --> P[("registry.sqlite")]
    N --> Q["comparisons, CIs,<br/>figures, dashboard"]
    O --> J
```

## 3. Sequence of one simulation run

```mermaid
sequenceDiagram
    actor U as User
    participant D as Dashboard
    participant C as cli.py run (subprocess)
    participant R as run_scenario
    participant S as SUMO (libsumo)
    participant G as Registry
    U->>D: configure scenario, press "Validate and run"
    D->>D: Scenario.validate(edge ids)
    D->>C: spawn with scenario.json, progress file
    C->>R: run_scenario(cfg, scenario)
    R->>R: run_id = hash(scenario, network, plan, code version)
    alt cached result exists
        R-->>C: cached RunResult
    else
        R->>R: build/route synthetic demand (seeded)
        R->>S: start(net, routes, outputs, plan)
        loop every simulation step (1 s)
            R->>S: simulationStep()
            opt incident active
                R->>S: close lanes / reroute vehicles (setRoute)
            end
            opt every 10 s
                R->>S: read edge vehicle counts, halting, speeds
            end
            R-->>C: progress (every 60 s)
        end
        R->>R: parse outputs, compute metrics, write Parquet/JSON
    end
    C->>G: record_run (runs + metrics)
    C-->>D: result.json
    D-->>U: metrics, comparison with matching baseline
```

## 4. Use cases

```mermaid
flowchart LR
    TP(["Traffic planner / analyst"])
    ST(["Student / examiner"])
    TP --> UC1["Inspect network and simulated congestion"]
    TP --> UC2["Run baseline and peak scenarios"]
    TP --> UC3["Simulate a road closure"]
    TP --> UC4["Compare incident responses"]
    TP --> UC5["Compare signal plans"]
    TP --> UC6["View 5-min congestion forecast"]
    ST --> UC7["Reproduce experiments E0-E3 from CLI"]
    ST --> UC8["Review run history, export CSV, figures"]
    ST --> UC9["Run automated tests"]
    UC3 --> UC4
```

## 5. Data schemas

### 5.1 Registry (SQLite, `experiments/registry.sqlite`)

```mermaid
erDiagram
    RUNS ||--o{ METRICS : has
    EXPERIMENTS ||--o{ EXPERIMENT_RUNS : groups
    RUNS ||--o{ EXPERIMENT_RUNS : belongs_to
    RUNS {
        text run_id PK "network-<sha256 12>"
        text created_at
        text name
        text network_id
        int vehicles_per_hour
        text demand_profile
        int seed
        int demand_duration
        int max_duration
        text incident_edges
        int incident_start
        int incident_end
        text response
        real compliance
        int period
        real min_gain
        text signal_plan
        text status "ok | failed"
        text error
        real runtime_s
        text backend "libsumo | traci"
        text output_dir
        text scenario_json
        text source "dashboard | cli | experiment | optimizer"
    }
    METRICS {
        text run_id FK
        text key
        real value
    }
    EXPERIMENTS {
        text name PK
        text description
        text created_at
        text config_json
    }
    EXPERIMENT_RUNS {
        text experiment FK
        text run_id FK
        text role
    }
```

### 5.2 Scenario (JSON, `scenario.json`)

```json
{
  "name": "E3 eval-dynamic severe peak s11",
  "network_id": "greater_noida",
  "vehicles_per_hour": 2750, "demand_profile": "peaked", "demand_level": "peak",
  "seed": 11, "demand_duration": 3600, "max_duration": 5400,
  "incident": {"edges": ["1392918733#0"], "start": 600, "end": 2400, "kind": "closure"},
  "response": {"name": "dynamic", "compliance": 0.5, "period": 180, "min_gain": 0.1},
  "signal_plan": "default"
}
```

The **run id** is `network_id + "-" + sha256(canonical scenario JSON without name + network hash + signal-plan
hash + code version)[:12]`. Identical scenarios map to the same id, which gives caching and reproducibility (SUMO
is deterministic for a fixed seed).

### 5.3 Edge-state table (Parquet, ML input)

| column | type | meaning |
|---|---|---|
| t | float | end of the 60 s interval (simulation seconds) |
| edge | str | SUMO edge id |
| mean_veh | float | mean number of vehicles on the edge (10 s samples) |
| mean_halt | float | mean number of halting vehicles (speed < 0.1 m/s) |
| max_halt | float | maximum halting vehicles observed in the interval |
| mean_speed | float | vehicle-weighted mean speed (NaN if empty) |
| closed | bool | edge closed by an incident at the end of the interval |

## 6. Main classes

```mermaid
classDiagram
    class Scenario {
        +name
        +network_id
        +vehicles_per_hour
        +seed
        +incident: Incident
        +response: Response
        +signal_plan
        +validate(edge_ids)
        +key()
        +comparability_key()
    }
    class Incident { +edges +start +end +active(t) }
    class Response { +name +compliance +period +min_gain }
    class EdgeRouter {
        +set_closed(edges)
        +update_costs(measured)
        +shortest_path(src, dst)
        +alternatives(src, dst, k)
    }
    class EdgeStateAggregator { +add() +flush() +current_travel_times() }
    class RunResult { +run_id +status +metrics +output_dir }
    class SignalPlanSpace { +dim +decode(x) +encode_default() }
    class CongestionPredictor { +predict_frame() +predict_travel_times() +load() }
    class Registry { +record_run() +runs_with_metrics() +experiments() }
    Scenario *-- Incident
    Scenario *-- Response
    RunResult --> Scenario
    EdgeRouter <.. EdgeStateAggregator : measured costs
    CongestionPredictor ..> EdgeRouter : forecast costs
```

## 7. Module map

| Path | Responsibility |
|---|---|
| `src/config.py` | YAML loading, typed dataclasses, validation |
| `src/data/osm.py` | OSM download (with provenance metadata), clipping, tag statistics |
| `src/data/network.py` | netconvert pipeline, signal rule, validation, grid fallback |
| `src/data/demand.py` | seeded synthetic demand, routing with duarouter |
| `src/simulation/scenario.py` | scenario model, validation, hashing |
| `src/simulation/runner.py` | SUMO run, incidents, responses, sampling, outputs |
| `src/simulation/routing.py` | edge-graph router (closures, measured costs) |
| `src/simulation/parallel.py` | multi-process execution and registration |
| `src/simulation/backend.py`, `perf.py`, `sumo_env.py` | libsumo/TraCI selection, Windows throttling opt-out, SUMO discovery |
| `src/metrics/extract.py` | output parsers, metric definitions, comparisons |
| `src/features/build.py` | leakage-free feature engineering |
| `src/models/congestion.py` | baselines, models, intervals, evaluation, online predictor |
| `src/optimization/signals.py` | plan space, constraints, Webster/actuated plans, CEM |
| `src/experiments/*.py` | E0 to E3 experiment protocols and statistics |
| `src/storage/registry.py` | SQLite registry |
| `src/visualization/*.py` | maps, charts, static report figures |
| `src/api/server.py` | FastAPI backend for the web app (REST, binary replay data, job manager) |
| `frontend/src/components/TwinMap.tsx` | deck.gl map: roads, congestion, trails, vehicles, signals, closures, detours, heatmap |
| `frontend/src/pages/*.tsx` | Home, Live Twin, Scenario Lab, Compare, AI Lab, Experiments |
| `src/ui/*.py` | Streamlit analyst-console pages |
| `tests/` | pytest suite (see `docs/TEST_REPORT.md`) |

## 8. Technology choices

| Need | Choice | Why | Rejected alternatives |
|---|---|---|---|
| Traffic simulation | Eclipse SUMO 1.27.1 | open source (EPL-2.0), official OSM import, TraCI/libsumo control, widely used in research | MATSim (agent-based, less suited to signal and junction detail); VISSIM/Aimsun (paid) |
| Control interface | libsumo (TraCI fallback) | about 10× faster than socket TraCI for per-edge sampling (measured) | TraCI only |
| Road data | OpenStreetMap | free, ODbL, real geometry | paid maps; Google APIs |
| ML | scikit-learn (HistGradientBoosting, RF, Ridge) | tabular features, small data, fast on CPU, interpretable baselines | deep spatio-temporal models (e.g. DCRNN), which need large real sensor datasets and a GPU, and would not be justified by synthetic data |
| Optimisation | Cross-Entropy Method | derivative-free, handles noisy simulation objectives, simple and explainable | reinforcement learning (needs a training environment, a reward design and much more compute; not justified here) |
| Web UI | React 18 + TypeScript + Vite, deck.gl 9 + MapLibre 4, Tailwind, Recharts, framer-motion | The project owner asked for a polished, animated map demo. Animating about 600 simultaneous vehicles at 60 fps with trails needs GPU rendering (deck.gl), which Streamlit/Plotly cannot do; TypeScript gives typed API contracts | Streamlit only (kept as an analyst console); Mapbox GL (needs a token) |
| Web API | FastAPI + uvicorn | typed, fast, serves the built frontend from the same port | Flask |
| Basemap | OpenStreetMap standard raster tiles, dimmed | free with attribution; CARTO basemaps now need an API key | CARTO, Mapbox (keys) |
| Storage | SQLite + Parquet | zero setup, portable, columnar outputs | server databases |

## 9. Version-2 additions

**New and extended modules**

| Module | Responsibility |
|---|---|
| `src/simulation/scenario.py` | optional v2 fields: `clock_start`, `day_type`, `vehicle_mix`, `weather`, `extra_incidents`, `events`, `policy`, `emergency`; incident kinds `lane_closure`, `slowdown`, `signal_failure`; response `split`. Default-valued fields are excluded from the hash, so pre-v2 run ids are unchanged |
| `src/data/demand.py` | v2 demand path: diurnal profile, vehicle types from an independent random stream, POI events, policies, weather-adjusted vehicle types (the original path is kept byte-identical) |
| `src/simulation/vtypes.py` | vehicle types, mixes, weather presets and their calibration |
| `src/simulation/controllers.py` | `MaxPressureController`, `EmergencyVehicle` (green corridor) |
| `src/simulation/runner.py` | generic disruption manager (several incidents of four kinds), split response, controllers, emissions device, edge counts (meandata), sub-lane model for mixed traffic, vehicle-type codes |
| `src/data/pois.py` | POIs and building footprints from the raw OSM extract |
| `src/api/features.py`, `src/api/models.py` | v2 API: config, places, detour advisor and study, work-zone planner, departure advisor, control room, playbook, AI report (+ map PNG), calibration (GEH), network builder |
| `src/experiments/v2_experiments.py`, `src/experiments/v2_ml.py` | E0b, E4 (+ tuning), E5, E7, E8, E9, E10; E1b, E6 |
| `src/export_static.py` | read-only static export of the web app |
| `scripts/calibrate_weather.py`, `scripts/setup.ps1`, `.github/workflows/ci.yml` | calibration, setup, continuous integration |

**Frontend pages added:** Traffic Day (`/day`), Control Room (`/control`), Detour Advisor (`/detour`), Work Zone
Planner (`/workzone`), When to leave (`/commute`), AI report (`/report/:run`), Data & Platform (`/platform`), Guided
demo (`/demo`). Live Twin, Scenario Lab, Compare, AI Lab and Home were extended.

**Data flow (v2).** Every analysis tool turns its inputs into ordinary `Scenario`s, so caching, the registry and
the replay pipeline work unchanged. Multi-run tools (control room, detour study, work zone) run in a background
thread through `run_many` (process pool) and report progress through the job API. Long runs (24 h) are streamed to
the browser in 30-minute windows (`/trajectories?t0=&t1=`), and every vehicle carries a type code.
