# Dataset inventory and data provenance

This project keeps four kinds of data strictly apart. Every page of the dashboard repeats this distinction.

| # | Category | Is it measured reality? | Where |
|---|---|---|---|
| 1 | **Geographic road-network data** (OpenStreetMap) | Yes: community-mapped geometry and attributes | `data/raw/`, `data/processed/`, `networks/` |
| 2 | **Observed traffic data** | **None used.** No suitable open dataset was found (see §2) | – |
| 3 | **Synthetic traffic demand** | **No.** Generated from documented assumptions and seeds | `data/synthetic/` (generated) |
| 4 | **Simulation outputs and model predictions** | **No.** Produced by SUMO and our models | `experiments/`, `reports/` |

---

## 1. Road network: OpenStreetMap

| Field | Value |
|---|---|
| Source | OpenStreetMap API v0.6 `map` call |
| Request | `https://api.openstreetmap.org/api/0.6/map?bbox=77.495,28.455,77.535,28.49` |
| Downloaded | 2026-10-12 20:36:51 UTC (recorded in `data/raw/greater_noida.source.json`) |
| Study area | Greater Noida, Uttar Pradesh, India: Pari Chowk and the Alpha/Beta/Gamma sector arterial grid, about 3.9 km × 3.9 km |
| Licence | Open Database License (ODbL) 1.0. © OpenStreetMap contributors. <https://www.openstreetmap.org/copyright> |
| Raw file | `data/raw/greater_noida.osm` (9.2 MB, not committed; re-download with `python cli.py build-network --download`) |
| Processed file | `data/processed/greater_noida_clipped.osm` (0.34 MB, committed). Main roads only, clipped to the box |

**Attribution requirement.** Any map, screenshot, report or presentation that shows this network must carry the line
"© OpenStreetMap contributors". The dashboard shows it on every page. Derived databases, such as the SUMO network,
remain under ODbL obligations if they are shared publicly.

**Why the Overpass API was not used.** The usual SUMO workflow (`osmGet.py`) uses the Overpass API. During
data acquisition on 2026-10-13, three public Overpass endpoints returned errors or HTTP 504 timeouts. The main OSM
API `map` call is the documented fallback for small areas, and it worked.

### 1.1 Contents and attribute completeness (measured on the raw extract)

| Property | Raw extract (all `highway=*` ways) | Clipped main-road extract |
|---|---|---|
| Road ways | 1,913 | 263 |
| Ways with a `lanes` tag | 0.7 % | 5.3 % |
| Ways with a `maxspeed` tag | 0.6 % | 4.6 % |
| Ways with a `oneway` tag | 16.5 % | 75.7 % (dual carriageways) |
| Ways with a `name` tag | 3.5 % | 12.5 % |
| `highway=traffic_signals` nodes | **0** | **0** |

Road classes in the raw extract: residential 1,201; service 377; tertiary 156; footway 50; tertiary_link 33;
secondary 29; unclassified 27; motorway 12; secondary_link 8; others below 7 each.

### 1.2 Processing (`src/data/osm.py`, `src/data/network.py`)

1. **Road-class filter.** Keep motorway, trunk, primary, secondary, tertiary (and their `_link` roads) and
   unclassified. Residential and service roads are excluded to keep the arterial network tractable; trips start and
   end on arterial edges.
2. **Clipping.** The OSM API returns whole ways, so roads reach up to about 2 km beyond the box. Each way is split
   into its runs of consecutive nodes inside the box. Turn restrictions survive only if all members survive (none
   did).
3. **netconvert pass 1.** Uses SUMO's official OSM import options: `--geometry.remove`, `--ramps.guess`,
   `--roundabouts.guess`, `--junctions.join`, `--tls.guess-signals`, `--remove-edges.isolated`,
   `--keep-edges.components 1` (largest component) and `--no-turnarounds.except-deadend`. **`--lefthand`** is set
   because India drives on the left.
4. **Type map.** `config/typemap_india_urban.typ.xml` is SUMO's `osmNetconvert.typ.xml` with **speeds changed to
   assumed urban values** (for example, secondary 50 km/h, tertiary 40 km/h, unclassified 30 km/h, motorway
   100 km/h). Lane counts are SUMO's defaults. Explicit OSM `lanes` and `maxspeed` tags override both.
5. **Signal placement (assumption).** OSM has no signals in this area, so a junction is signalised when it connects
   ≥ 3 approaches, all of them tertiary-or-higher roads, has ≥ 3 incoming edges, and is not part of a roundabout.
   Signals whose default program has fewer than 2 conflicting green phases are removed again.
   *Sensitivity:* an earlier rule allowing 2-incoming-edge junctions produced 23 signals. Several of these sat
   between dual-carriageway halves and caused gridlock (55 to 215 veh·h of delay depending only on the random seed).
   The final rule yields **10 signals** and stable behaviour. See `docs/METHODOLOGY.md` §2.2.
6. **Validation.** `validate_network` checks edge count, passenger access, weak and strong connectivity, dead ends,
   signals and extent. Results are stored in `networks/greater_noida/network_info.json`.

### 1.3 Resulting simulation network (`networks/greater_noida/network.net.xml`, committed)

| Property | Value |
|---|---|
| Edges (directed road segments) | 512 |
| Junctions | 330 (16 roundabouts) |
| Traffic signals | 10 (rule-based, see above) |
| Road length / lane length | 88.4 km / 94.7 km |
| Extent | 3,955 m × 3,869 m |
| Largest strongly connected part | 414 of 512 edges (81 %); the rest are boundary entry/exit stubs |
| Left-hand traffic | yes |

### 1.4 Limitations of the network data

- Lane counts and speed limits are mostly **defaults or assumptions**, not observations.
- Signal locations and timings are **inferred**. Real signal plans for Greater Noida are not public.
- Roundabout geometry and junction internals come from netconvert heuristics. Some junction clusters may be more
  restrictive than reality.
- OSM is a volunteer dataset. Completeness and currency are not guaranteed. The snapshot date is recorded.

### 1.5 Offline fallback network

`networks/grid_demo/` is a 4 × 4 signalised grid generated by SUMO `netgenerate` (80 edges, 32 signals,
200 m blocks). It has no geographic meaning. It keeps the system demonstrable without the OSM download and is
used by the automated tests.

---

## 2. Observed traffic data: search and outcome

Searched on 2026-10-13 for link-level traffic counts, speeds or turning movements for Greater Noida / Gautam Buddh
Nagar district:

- **Web search** for open traffic-count datasets for Noida / Greater Noida: no openly licensed link-level counts
  were found. Results listed only counts from other countries (UK, USA, New Zealand, Australia).
- **data.gov.in (Open Government Data Platform India):** the portal rejected automated access (HTTP 403), so it
  could not be searched programmatically. *A manual search by the student is recommended before final submission.*
  Any dataset found there would most likely be aggregate (district or state statistics), not link-level counts
  suitable for calibration.
- Commercial live-traffic APIs and city camera feeds were excluded by the project constraints (no paid or private
  data).

**Consequence.** All traffic demand is synthetic, and the model is **not calibrated or validated against real
traffic**. This is the main limitation of the project and is stated wherever results are shown.

---

## 3. Synthetic traffic demand (`src/data/demand.py`)

| Field | Value |
|---|---|
| Generator | Own Python generator (documented, unit-tested), routed with SUMO `duarouter` |
| Randomness | `numpy.random.default_rng(seed)`; the seed is part of every scenario and run id |
| Departures | Non-homogeneous Poisson process (thinning). Mean rate = demand level |
| Profiles | `uniform`, or `peaked` (piecewise-linear multiplier 0.7 → 1.3 → 1.3 → 0.7, normalised to mean 1) |
| Levels | low 1,000 veh/h (uniform), medium 2,000 veh/h (uniform), peak 2,750 veh/h (peaked) for 1 hour |
| Origins and destinations | Edges weighted by length (proxy for frontage). Boundary edges × 4 (through traffic). Pairs ≥ 400 m apart. Only pairs with a guaranteed path |
| Vehicle type | One passenger-car type, SUMO Krauss defaults (accel 2.6 m/s², decel 4.5 m/s², σ = 0.5, length 5 m) |
| Routes | Free-flow shortest path at departure (habitual routes), identical for every strategy (paired design) |
| Fields (trips file) | `id, depart, from, to, departLane=best, departSpeed=max` |

**Why these levels?** They were calibrated on the simulated network, not taken from observations. A demand sweep
(E0) shows free flow at 1,000 veh/h and moderate congestion at 2,000. At 3,000 veh/h, 2 of 10 seeds broke down into
gridlock. "Peak" was set to 2,750 veh/h, about 10 % below that breakdown onset.

**Limitations.** No origin–destination survey, no land-use data, no time-of-day pattern beyond the hour modelled,
and no mixed traffic (two-wheelers, auto-rickshaws, buses, pedestrians). Lane-less driving typical of Indian roads
is not represented.

---

## 4. Simulation outputs (`experiments/`, generated, not committed)

Each run writes `experiments/runs/<run_id>/`:

| File | Content | Fields |
|---|---|---|
| `scenario.json` | full scenario definition | network, demand, seed, incident, response, signal plan |
| `metrics.json` | metric set | see `docs/METHODOLOGY.md` §3 |
| `trips.parquet` | one row per vehicle (SUMO tripinfo) | id, depart, arrival, duration, routeLength, waitingTime, timeLoss, departDelay, rerouteNo, finished |
| `timeseries.parquet` | network state every 10 s (SUMO summary) | time, loaded, inserted, running, waiting, arrived, halting, meanSpeed, … |
| `edge_states.parquet` | per edge per 60 s (sampled every 10 s via libsumo) | t, edge, mean_veh, mean_halt, max_halt, mean_speed, closed |
| `events.json` | incident and intervention log | closure start/end, reroute counts |

`experiments/registry.sqlite` indexes all runs (schema in `docs/ARCHITECTURE.md` §5).

## 5. Model artefacts (`experiments/models/`, generated)

`congestion_model.joblib` (selected forecaster), `interval_models.joblib` (10 % / 90 % quantile models),
`training_report.json` (metrics, feature importance, data sizes), `test_predictions.parquet`,
`dataset_meta.json` (closure pools). They are trained only on simulation outputs from synthetic demand.

## 6. Software licences

| Component | Licence |
|---|---|
| Eclipse SUMO (incl. libsumo, TraCI, sumolib, tools) | EPL-2.0 (secondary GPL-2.0-or-later) |
| OpenStreetMap data | ODbL 1.0 |
| pandas, NumPy, SciPy, scikit-learn, NetworkX, matplotlib, joblib | BSD-3-Clause / BSD-style |
| Streamlit, PyYAML | Apache-2.0 / MIT |
| Plotly | MIT |
| pyproj | MIT |
| pyarrow | Apache-2.0 |
| pytest | MIT |

## 7. Version-2 data and parameters

| Item | Source | Licence / status | File |
|---|---|---|---|
| Points of interest: 7 hospitals, 4 Aqua Line metro stations, India Expo Mart, 3 colleges, 1 school, 3 malls (inside the study box, linked to the nearest drivable roads) | OpenStreetMap raw extract (`amenity`, `railway`, `shop` tags; road names excluded) | ODbL 1.0, attribution shown on every map | `networks/greater_noida/pois.json` |
| Building footprints (4,656) for the 3D map | OpenStreetMap raw extract | ODbL 1.0; **heights estimated** from footprint area and type for 4,647 buildings (only 9 have `building:levels`/`height` tags); flagged `est=true` | `networks/greater_noida/buildings.geojson` |
| Weather factors (free-flow speed, capacity) | Hranac et al. 2006 (FHWA); HCM 2010 Exhibit 10-15 and SHRP 2-L08 as reproduced by FHWA (LITERATURE R25, R26) | published values, US freeways | `src/simulation/vtypes.py` |
| Weather calibration (reaction-time multipliers) | own calibration on a test signal | generated | `config/weather_calibration.json` |
| 24-hour demand curve (weekday, weekend) | **assumed** shape, qualitatively consistent with published Indian morning and evening peaks | assumption until field counts | `config/default.yaml → traffic_day` |
| Vehicle mix (two-wheeler 45 %, car 35 %, auto 10 %, truck 7 %, bus 3 %) | **assumed** placeholder | assumption until classified counts | `config/default.yaml → vehicle_mix` |
| Vehicle-type parameters (size, acceleration, top speed) | **assumed**, plausible for Indian urban vehicles | assumption | `src/simulation/vtypes.py` |
| Emission classes | HBEFA4 classes built into SUMO (European proxies; no Indian/CNG three-wheeler class) | SUMO (EPL-2.0) | `src/simulation/vtypes.py` |
| Occupancy (persons per vehicle) | **assumed** | assumption, used only for "people affected" | `config/default.yaml → occupancy` |
| Event volumes (Expo fair, school rush, metro suspension, hospital visits) | **illustrative** | hypothetical scenarios on real places | `src/api/features.py → _event_presets` |
| Field counts | none collected yet; template and procedure provided | to be collected by the team | `docs/FIELD_SURVEY_GUIDE.md`, `/api/calibration/template` |

New simulation outputs per run (version 2): `edge_counts.parquet` (vehicles entering each road per 15 min, SUMO
edgeData), CO₂ per road and interval in `edge_states.parquet`, per-trip emissions and vehicle type in
`trips.parquet`, vehicle type codes in `vehicle_ids.parquet`.
