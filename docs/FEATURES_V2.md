# Version 2: features, how they work, and what they assume

Version 2 turns the one-hour research prototype into a planning tool with a 24-hour day, Indian
mixed traffic, more kinds of disruption, decision tools and new experiments. Everything below is
implemented, tested (`tests/test_features_v2.py`, `tests/test_api_v2.py`) and backed by stored
simulation runs. Results are in `docs/RESULTS.md` (section "Version 2").

**Compatibility.** The new scenario fields are optional and are left out of the hashed scenario
specification when they keep their default value. Every run produced before version 2 keeps its run id
and cached results. A regression check re-simulated stored runs with the new runner and got identical
metrics (only new emission metrics were added).

## 1. Feature map

| Module | Feature | Where | Real or assumed? |
|---|---|---|---|
| Traffic Day | 24-hour demand curve, clock, day/night map | `/day`, Scenario Lab "Time of day" | curve shape **assumed** |
| | Traffic packages (morning rush, midday, evening peak, night, full day) | Scenario Lab | windows from config |
| | Indian mixed traffic: two-wheeler, car, auto, bus, truck; sub-lane model | Scenario Lab, all tools | shares and vehicle parameters **assumed** |
| | Demand events at real places: India Expo Mart, schools and colleges, metro stations, hospitals | Scenario Lab | places real (OSM); volumes **illustrative** |
| Disruptions | Road closure, lane closure / work zone, accident, waterlogging, VIP movement, signal failure; several at once | Scenario Lab, Control Room | behaviour parameters partly **assumed** (see 3.3) |
| Weather | Light rain, heavy rain, dense fog | Scenario Lab, Control Room | published factors, calibrated |
| Detour Advisor | Top-3 detours with peak-hour load; "what if everyone takes it?"; smart split over 2 detours | `/detour` | simulated |
| Work Zone Planner | Affected vehicles and people per day; day vs night; full vs partial closure; diversion; signal control; ₹ only with your own values | `/workzone` | occupancy **assumed** |
| AI | 5/15/30-minute forecasts, jam early warning, forecast layer on the map | Live Twin, AI Lab | trained on simulations |
| | Max-pressure adaptive signals (tuned on training seeds) | signal plan `max_pressure` | method from literature |
| | Ambulance green corridor (signal pre-emption) | Scenario Lab | simulated |
| | Shadow twin: reconstruct every road from K sensors; sensor placement | AI Lab (E6) | simulated reality |
| Decision support | Control Room: alert → all responses simulated in parallel → ranking + warnings | `/control` | simulated |
| | Incident playbook for the busiest roads | Control Room (E10) | exploratory, 3 seeds |
| | AI report (rule-based text over measured numbers, printable, with map) | `/report/<run>` | no language model |
| Policy Lab | Odd-even, car → bus shift, truck no-entry hours; CO₂ and fuel | Scenario Lab (E9) | compliance and occupancy **assumed** |
| Citizen view | "When should I leave?" from the speeds of a simulated day | `/commute` | simulated |
| Platform | Field-count calibration check (GEH), build a twin of any OSM box, static public demo export, CI, one-command setup | `/platform`, CLI | real pipeline |
| Website | Guided demo, 3D buildings, POI labels, vehicle types, follow a vehicle, road history, swipe compare, presentation mode (P), keyboard shortcuts | all pages | – |

## 2. How to use (web app)

Start the app with `python cli.py serve` and open http://127.0.0.1:8000.

* **Guided demo** (sidebar button, or `/demo`): a scripted tour through the stored showcase runs and
  experiment tables. Use ← → to switch scenes, space to pause and Esc to exit.
* **Traffic Day** (`/day`): replay of the 24-hour weekday. Use the package buttons to jump to the morning
  rush and other windows. The demand curve and the hourly speed are plotted next to the map.
* **Scenario Lab** (`/lab`): choose a classic hour or a time of day, the vehicle mix and the weather.
  Add disruptions and click their roads on the map. Add events, a policy, an ambulance, a response and a
  signal plan, and choose the reference to compare against. After the run, open the replay, the
  side-by-side view or the AI report.
* **Control Room** (`/control`): choose the incident type and click the road. The twin simulates doing
  nothing, broadcast diversion, split diversion, congestion-aware and ML-predictive rerouting, and
  actuated or max-pressure signals on 1-5 seeds, then ranks them. Options more than 5 % worse than
  doing nothing are flagged as harmful.
* **Detour Advisor** (`/detour`): click a road. You get three detours with their peak load, and a
  study of 0-100 % diversion plus smart splits.
* **Work Zone Planner** (`/workzone`): click the road or roads, set the lanes, hours and days, and
  optionally enter your own ₹ value of time and fuel price.
* **When to leave?** (`/commute`): pick a start and a destination (place list or map). The page shows
  travel time for every departure time.
* **Live Twin** (`/live`): layer toggles for CO₂, AI forecast, 3D buildings and places, and colouring
  by vehicle type or speed. Click a vehicle to follow it and click a road to see its history.
  Keyboard: space plays or pauses, ← → seek, F is full screen, P is presentation mode.
* **Compare** (`/compare`): the swipe slider (drag the handle) or the side-by-side view, with a grouped
  and filterable run list.
* **Data & Platform** (`/platform`): download the counts template, paste or load your field counts and
  check them against a run (GEH). You can also build a new twin from a bounding box (this needs
  internet access to the OSM API).

## 3. Models and assumptions

### 3.1 24-hour demand
`config/default.yaml → traffic_day` gives 24 hourly multipliers of the peak-hour rate for weekdays and
weekends. The **shape is assumed**: a morning peak (08:00-10:00), an evening peak (17:00-20:00) and low
night traffic, qualitatively like published Indian observations. Departures follow a non-homogeneous
Poisson process whose rate is interpolated between hour midpoints. A package simulates its window plus
a 30-minute warm-up, which starts from an empty network.

**Peak-hour rate.** The rate follows the same rule as the original "peak" level: about 10 % below the
first demand level at which runs break down (≥ 10 teleports).

| Fleet | Breakdown onset | Peak rate |
|---|---|---|
| Cars only | 3,000 veh/h | 2,750 veh/h |
| Mixed (experiment E0b) | 4,000 veh/h | 3,600 veh/h |

### 3.2 Mixed traffic
Vehicle types are defined in `src/simulation/vtypes.py`: two-wheeler, car, auto-rickshaw, bus and
truck/LCV, each with its own length, width, acceleration and top speed.

| Type | Share (`vehicle_mix.india_mixed`) |
|---|---|
| Two-wheeler | 45 % |
| Car | 35 % |
| Auto-rickshaw | 10 % |
| Truck/LCV | 7 % |
| Bus | 3 % |

The shares are **placeholders** until classified counts exist. Two-wheelers and autos use SUMO's
sub-lane model (lateral resolution 0.8 m), so they can share and filter between lanes. Types are drawn
from an independent random stream, so origins, destinations and departure times stay identical to the
car-only demand of the same seed.

### 3.3 Disruptions (SUMO implementation)

| UI disruption | Simulator incident | Assumption |
|---|---|---|
| Road closure | all lanes disallowed (except `authority`) | – |
| Lane closure / work zone | n kerb-side lanes disallowed + speed cap on open lanes | user-set speed |
| Accident | 1+ lanes closed, open lanes capped at **20 km/h** (rubber-necking) | 20 km/h assumed |
| Waterlogging | speed cap, default **10 km/h**, optionally lanes shut | 10 km/h assumed, adjustable |
| VIP movement | every road of the chosen route closed for the convoy window | simplified rolling closure |
| Signal failure | signal program switched to "off" (junction runs unsignalised) | – |

Responses apply to the first (primary) disruption. Congestion-aware routing sees lane closures and
slow-downs through higher expected travel times.

### 3.4 Weather (published factors, calibrated)

| Preset | Free-flow speed | Capacity | Sources |
|---|---|---|---|
| Light rain | −3 % | −2 % | Hranac et al. 2006 (FHWA): −2 to −3.6 %; HCM 2010 Exh. 10-15: −2.01 % |
| Heavy rain | −6 % | −14 % | SHRP 2-L08 factor 0.94 at 55 mi/h; HCM 2010 Exh. 10-15: −14.13 % |
| Dense fog | −5 % | −10.5 % | SHRP 2-L08 factor 0.95; HCM 2010 Exh. 10-15 (visibility < 0.25 mi): −10.49 % |

**How the factors enter the model.** The speed factor carries the free-flow reduction. The drivers'
reaction time τ is scaled until the saturation flow at a test signal drops by the published capacity
reduction (`scripts/calibrate_weather.py` writes `config/weather_calibration.json`).

| Preset | τ multiplier | Capacity change achieved | Target |
|---|---|---|---|
| Light rain | 1.0 | −2.1 % | −2 % |
| Heavy rain | 1.275 | −14.2 % | −14 % |
| Fog | 1.193 | −10.8 % | −10.5 % |

The clear-weather saturation flow is 1,864 veh/h/lane. All these factors come from US freeways; for
Indian urban roads they are an approximation.

### 3.5 Emissions
SUMO's emission device (HBEFA4) is enabled for every new run. The project verified that it does not
change vehicle dynamics: trip results are identical with and without it (test
`test_emission_device_does_not_change_dynamics`).

* **Classes used.** Cars use petrol Euro-6, two-wheelers and autos a small 4-stroke motorcycle class,
  and buses and trucks SUMO's defaults. These are European proxies: there is no Indian or CNG
  three-wheeler class.
* **Per-road CO₂.** Sampled every 10 s and scaled to grams per minute. It is indicative only.

### 3.6 Max-pressure signals
Max-pressure control follows Varaiya (2013). At each signal, the green phase with the largest
"incoming minus outgoing" vehicle count is served. The controller has:

* a minimum green,
* a decision period,
* a switching threshold,
* a 3-s yellow,
* a 90-s maximum green.

These settings (min green 15 s, period 1 s, threshold 0) were **selected on training seeds 1-3** from 36
combinations (`E4_max_pressure_tuning.csv`) and only then evaluated on the test seeds.

### 3.7 Ambulance green corridor
One ambulance (`vClass` emergency, speed factor 1.25) is inserted at a set time on the free-flow
shortest route.

* **Pre-emption.** When it is within 150 m of a signal, every movement from its approach road turns
  green after a 3-s yellow for the others. A signal is held for at most 45 s.
* **Defect in the first version.** It only greened the ambulance's own movement, so vehicles queued
  ahead of it that wanted to turn kept a red light. That caused deadlocks. Experiment E5 exposed the
  defect; it was fixed and E5 was re-run (see METHODOLOGY §5b).

### 3.8 Policies
* **Odd-even:** removes a share of private-car trips.
* **Bus shift:** replaces a share of car trips by buses, at an **assumed** 1.6 persons per car and 40 per bus.
* **Truck no-entry:** delays truck trips that fall inside the ban hours until the ban ends, plus up to
  30 minutes.

Compliance and mode shift are not modelled behaviourally; they are user-set shares.

### 3.9 People affected and money
* **People.** People = vehicles × **assumed** occupancy (`occupancy` in the config): car 1.6,
  two-wheeler 1.3, auto 2.5, bus 40, truck 1.2.
* **Money.** ₹ values are computed **only** from the value of time and fuel price that the user
  enters. The project found no verifiable official Indian value-of-time figure to use as a default.

### 3.10 Shadow twin (E6)
The E1 simulations play "reality"; the twin sees only K sensor roads. For every other road it estimates
the current speed ratio using a gradient-boosting model. The model uses the three nearest sensors'
readings and hop distances, network-wide sensor statistics and the road's static attributes.

* **Placement strategies:** random, the busiest roads, and greedy flow-weighted coverage.
* **Baselines:** no sensors (each road's mean on training runs), no sensors by time of run (each road's
  mean at each minute), and copying the nearest sensor.
* **Evaluation:** on the E1 test runs only; overall, and for roads within 2 links of a closed road.
* **Result (negative).** The twin is no better than the no-sensor baseline (MAE 0.092 vs 0.092). The
  synthetic runs repeat the same demand pattern, so each road's usual speed is already known and jams form
  on the same roads. With this data the study cannot show how many sensors a city needs; that needs real
  day-to-day variation. A bug in the first version of the no-sensor baseline (a plain mean over arrays with
  gaps, so most roads fell back to "free flow") made the twin look 44 % better; it was found and fixed
  before the result was reported (`RESULTS.md`, E6).

### 3.11 Calibration with field counts
The template has columns `edge, begin_s, end_s, count`. Simulated counts come from SUMO edgeData
(vehicles entering each road per 15 minutes), which every new run records.

* **GEH.** GEH = √(2(M−C)²/(M+C)) on hourly flows.
* **Target.** A common criterion is GEH < 5 for at least 85 % of counts (UK DfT TAG Unit M3.1).
* **Demand scale.** The tool also suggests a global demand scale. See `docs/FIELD_SURVEY_GUIDE.md`.

## 4. New command-line entry points

```
python cli.py build-places                      # POIs + 3D buildings from the raw OSM extract
python scripts/calibrate_weather.py             # weather presets -> config/weather_calibration.json
python cli.py experiment v2 --workers 8         # E0b, E4 (+tuning), E5, E7, E8, E9, E10, E1b, E6
python cli.py experiment <name>                 # mixed-sweep, max-pressure-tune, max-pressure, ambulance,
                                                # weather, detour-overload, policies, playbook,
                                                # multi-horizon, sensors
python cli.py run --scenario-json scenarios/showcase/day24_mixed.json --trajectories --source showcase
python cli.py export-static --out site [--with-day]   # read-only public demo (GitHub Pages)
powershell -File scripts/setup.ps1              # one-command setup
```

## 5. Public demo link (static export)

`python cli.py export-static` calls the real API in-process. It writes every response the site needs
into `site/static-api/` and copies the React build next to it. The frontend detects the static mode,
reads those files and uses hash routes, so the site works from a sub-path.

* **What works:** replays of the showcase runs, all experiment pages, the reports and the guided demo.
* **What does not:** running new simulations, which needs the local installation.

To publish on GitHub Pages, push the `site/` folder to a `gh-pages` branch, or use any static host.
Publishing is a deliberate step for the team; the project does not do it automatically.

## 6. Known limitations of version 2

* **Assumed inputs.** All demand is still synthetic. The 24-hour shape, the vehicle mix, occupancies,
  event volumes and policy compliance are assumptions, each marked "assumed" in the UI and in this
  document.
* **Mixed traffic.** It uses SUMO's sub-lane model with plausible parameters. It is not calibrated to
  Indian heterogeneous traffic data.
* **Weather.** The factors come from US freeways.
* **Emissions.** The classes are European HBEFA proxies.
* **Playbook and live tools.** The incident playbook and the live analysis tools (Control Room,
  Detour Advisor, Work Zone) compare options on the same few seeds they show. The experiments (E4-E10)
  are the multi-seed evidence.
* **Building heights.** Most heights are estimated from footprint area and type; OSM has heights for
  only 9 of the 4,656 buildings.

### 3.12 Additions of 14 October 2026
* **AI vs reality (Live Twin).** With the AI forecast on, "Map shows: AI vs reality" colours every road by the
  error between the forecast made at that moment and the speed ratio the simulation then measured (green
  < 0.10, amber 0.10-0.20, red > 0.20), and reports the share of roads within 0.10. The check uses the stored
  run, so it is available only up to the horizon before the end of the run.
* **NOx map (Live Twin).** The pollution layer shows CO2 or NOx per road. NOx per road (SUMO HBEFA4,
  `edge.getNOxEmission`, sampled every 10 s) is recorded for runs made from 14 October 2026 on; older runs
  show CO2 only. NOx colours are relative to the run's 95th percentile. Showcase run with NOx:
  `greater_noida-efe8d8093128` (evening peak, mixed traffic).
* **Diversion boards (Detour Advisor).** For each detour the advisor marks where it leaves the normal route
  (main board), one road link earlier (advance warning, best detour only) and where it rejoins. This is a
  planning suggestion from the network geometry for the main approach, not a signage design.
* **Phased works (Work Zone).** On multi-lane roads: half of the lanes closed at a time, assumed to take twice
  as many days. On single-lane roads with several selected segments: first half of the road, then the second
  half, each half assumed to take half of the days.
* **Abandoned trips in Work Zone ranking.** As in the Control Room, options in which clearly more drivers
  abandon their trip (destination unreachable) are ranked last, because their delay is not counted.
