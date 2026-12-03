# Methodology and experimental design

## 1. Research question and hypotheses

**RQ.** *Can simulation-driven AI and optimisation methods reduce traffic delay or improve network performance
compared with a clearly defined baseline under controlled urban traffic scenarios?*

The answer was **not assumed**. Each hypothesis has an explicit baseline and an evaluation on held-out random
seeds:

| ID | Hypothesis (alternative) | Baseline(s) | Evidence required |
|---|---|---|---|
| H1 | A machine-learning model forecasts 5-minute-ahead edge congestion more accurately than simple baselines | persistence, historical average | lower MAE/RMSE on held-out simulation runs and held-out closure locations |
| H2 | Simulation-based optimisation of signal timings (CEM) reduces network delay | netconvert default, Webster, SUMO actuated | paired reduction in objective J on 10 test seeds |
| H3 | Congestion-aware (tuned) rerouting after a road closure reduces network delay | no response; broadcast rerouting | paired reduction in J on 10 test seeds, per site and demand |
| H3b | Using ML forecasts instead of current measurements improves that rerouting | `dynamic` (measured costs) | paired comparison |

## 2. Simulation model

### 2.1 Network
Real OSM geometry (Greater Noida, 3.9 × 3.9 km, 512 edges, left-hand traffic). See `docs/DATASET_INVENTORY.md`
for import options and assumptions.

### 2.2 Signal-placement sensitivity (documented model-building decision)
OSM maps no signals here. The first rule (≥ 3 approaches, ≥ 2 incoming edges) produced 23 signals. At peak demand
the outcome of that network depended strongly on SUMO's random seed: with *identical* demand and routes, total
time loss was 55 veh·h with one seed and 214 veh·h with another, because of junction deadlocks. Ten of the 23
signals controlled junctions with only two incoming edges (half-crossings of wide-median dual carriageways), which
is implausible. Requiring ≥ 3 incoming edges gave 10 signals. Across 5 seeds at 1,900 veh/h this produced
34.4 ± 2.6 veh·h, no teleports and no unfinished trips. Larger junction-join distances (20 m and 30 m) changed
almost nothing (34.1 and 33.8 veh·h), so SUMO's defaults were kept.

### 2.3 Route choice (baseline behaviour)
Vehicles follow **free-flow shortest paths** computed at departure ("habitual routes"). Dynamic user equilibrium
with `duaIterate.py` (Gawron) was tested. Twelve iterations at peak took 56 s and oscillated (total time loss per
iteration varied between 55 and 200 veh·h), so it was not adopted. **Consequence:** baseline traffic is somewhat
concentrated on shortest paths, so rerouting benefits may be *overstated* compared with an equilibrium baseline.

### 2.4 Demand calibration
Levels were set from the E0 demand sweep, not from observations. Sweeping 1,000 to 3,500 veh/h (peaked profile,
10 test seeds) showed stable behaviour up to 2,500 veh/h. At 3,000 veh/h, 2 of 10 seeds broke down
(293 and 337 veh·h with 72 and 88 teleports, against 69 to 103 veh·h for the others). "Peak" is therefore
2,750 veh/h. This is a design decision applied equally to all strategies.

### 2.5 Determinism and caching
SUMO is deterministic for a fixed `--seed`. The run id hashes the scenario, network file, signal-plan file and code
version, so repeated runs return cached results. A test (`test_rerun_is_deterministic`) checks that a forced
re-run reproduces the same metrics.

## 3. Metrics (implemented in `src/metrics/extract.py`)

| Metric | Definition |
|---|---|
| total delay J₀ (veh·h) | Σ over *all* vehicles of SUMO `timeLoss` (time lost against driving at the allowed speed) + `departDelay` (insertion backlog). Unfinished vehicles count until the end; vehicles never inserted count their full wait |
| objective J (veh·h) | J₀ + 300 s × teleports / 3600. A teleport removes a gridlocked vehicle and would otherwise *reduce* measured delay |
| mean / median / p95 travel time (s) | arrival − depart of completed trips |
| throughput (veh/h) | vehicles arriving within the 1-hour demand window, per hour |
| completed / unfinished / stranded trips | stranded = vehicles whose destination became unreachable during a closure (removed and counted) |
| mean / max halting vehicles | vehicles with speed < 0.1 m/s network-wide (queue proxy, SUMO summary output) |
| max edge queue (veh) | maximum halting vehicles on one edge (10 s sampling) |
| teleports | SUMO gridlock resolutions (vehicle waited > 300 s), a failure indicator |
| runtime (s) | wall-clock time, with phase timings (demand, start, loop, outputs) |

## 4. Experiments

All experiments are reproducible with `python cli.py experiment <name>`. Tables go to `reports/tables/`, figures
(`python cli.py report`) to `reports/figures/`.

### E0: Baseline characterisation
Demand levels × 10 test seeds (11 to 20), default signals, no incident; plus a demand sweep (1,000 to 3,500 veh/h).

### E1: Congestion forecasting (ML)
- **Data.** 35 SUMO runs with randomised (seeded) demand level (1,000 to 3,000 veh/h), profile, and a closure in
  60 % of runs (random edge, start, and duration of 10, 20 or 30 min; response none or broadcast).
- **Split by run.** Train = seeds 101 to 120, validation = 121 to 125, test = 131 to 140. Test closures are drawn
  from a **held-out pool of edges** (30 % of eligible edges plus the three E3 sites), so the model is evaluated on
  unseen simulations *and* unseen incident locations. Random row splits are not used because adjacent minutes are
  nearly identical and would leak.
- **Task.** For each occupied edge at minute t, predict the vehicle-weighted mean relative speed over
  t+1 … t+5.
  *Design iteration (reported, not hidden):* v1 predicted the single minute t+5. On validation runs this target
  was dominated by noise (persistence R² = −0.46) and the learned model only tied the historical average on MAE.
  v2 uses the 5-minute mean, which is also what a router needs. Both versions' results are in
  `reports/tables/E1_ml_metrics*.csv`.
- **Features (33).** Current, lagged and rolling relative speed and density; halting share; upstream and downstream
  aggregates; network load and trend; hops to the nearest known closure; static edge attributes (length, lanes,
  limit, priority, degree, approach to a signal or roundabout, betweenness); time. A unit test checks that changing
  future data does not change features at time t.
- **Models.** Persistence, historical average (edge × 10-min bin), ridge, random forest and histogram gradient
  boosting. The model is selected by validation MAE and the test split is evaluated once. An 80 % prediction
  interval comes from quantile gradient boosting, and its empirical coverage is reported.
- **Metrics.** MAE, RMSE and R²; 3-class congestion macro-F1 (free ≥ 0.7, moderate 0.4 to 0.7, heavy < 0.4); MAE
  on rows where the speed changes by ≥ 0.1; MAE within 2 hops of a closure.

### E2: Signal-timing optimisation
- **Decision variables (31).** Common cycle C ∈ [40, 150] s, one offset per signal (10), one split weight per
  green phase (20).
- **Constraints**, guaranteed by the decoder and verified by tests: green ≥ 7 s; transition phases unchanged;
  phase durations sum to C; 0 ≤ offset < C.
- **Objective.** Mean J over the **training seeds 1 to 3** at peak demand.
- **Algorithm.** Cross-Entropy Method, population 16 (including the current mean), elite 25 %, smoothing 0.7,
  8 iterations, initialised at the default plan. That is 384 simulation runs.
- **Evaluation.** default, webster, actuated and cem_peak × {low, medium, peak} × test seeds 11 to 20, paired by
  seed. Also checks whether a plan tuned for peak hurts low or medium demand.

### E2b: Robust CEM (post-hoc, declared as such)
Motivated by the E2 failure analysis (gridlock on 2/10 test seeds). Changes: 6 training seeds (1 to 6), teleport
penalty 1,800 s instead of 300 s, warm start from the Webster plan, 6 iterations (576 simulations). Because the E2
test seeds had been inspected, **all plans were re-evaluated on a fresh, never-used seed set 21–30** (`test_b`).
No further iterations were made after seeing those results.

### E3: Incident response
- **Sites.** Three closures (mild, moderate, severe; `scenarios/incident_sites.yaml`), chosen by screening the ten
  most-used non-roundabout edges. Sites that strand many trips (about 280 vehicles losing every route) were
  excluded because removing those vehicles *lowers* measured delay. Closure from minute 10 to minute 40.
- **Arms.** `none` (detour on discovery, the baseline), `broadcast`, `dynamic` (tuned) and `predictive` (dynamic
  parameters with ML costs). A fifth arm, `site_tuned` (contingency plan), was added after the tuning runs showed
  strongly site-dependent effects. For each (site, demand level) it pre-selects, **on training seeds only**, the
  option with the lowest mean J among none, broadcast, the 24 dynamic settings and predictive, then applies it on
  the test seeds.
- **Tuning.** Grid compliance ∈ {0.25, 0.5, 0.75, 1}, period ∈ {60, 180, 300} s, min_gain ∈ {0.1, 0.25} (24
  settings) × 3 sites × {medium, peak} × train seeds 1 to 3. The selection criterion is the mean ratio J/J(none).
  **One setting is selected for all sites**, because an operator cannot tune per incident.
- **Evaluation.** 10 test seeds, paired with `none`; plus no-incident runs to measure each closure's impact.
  H3b is tested by pairing `predictive` against `dynamic` (same parameters, different edge costs).

### Statistics
For each comparison: mean paired difference with a 95 % t confidence interval, mean % change, paired t-test and
Wilcoxon signed-rank p-values, and win/loss counts over seeds. With 10 pairs the smallest attainable two-sided
Wilcoxon p-value is about 0.002. No correction for multiple comparisons is applied, so p-values are descriptive.
Effects whose CI crosses zero are reported as *not demonstrated*.

### Version-2 experiments (design; results in RESULTS.md)

All version-2 experiments follow the same rules as E0-E3: anything that is tuned is tuned on training
seeds; evaluation uses held-out seeds; comparisons are paired (same seed = same random traffic); failures
are reported. Feature details and assumptions: `docs/FEATURES_V2.md`.

| Id | Question | Design | Evaluation |
|---|---|---|---|
| E0b | Where does the mixed Indian fleet break down? | india_mixed, peaked hour, 2,500-6,000 veh/h, seeds 11-20 | breakdown = ≥ 10 teleports (E0 rule); peak rate set ~10 % below onset |
| E1b | How far ahead can congestion be forecast? | E1 runs, split and features; GBM per horizon (15, 30 min) | test-run MAE vs persistence and historical; jam (< 0.4) recall/precision |
| E4 | Does adaptive max-pressure control beat fixed plans? | 36 settings tuned on train seeds 1-3 (peak) | 10 test seeds, medium and peak, paired vs default; Webster/actuated as references |
| E5 | Does a green corridor speed up ambulances, and at what cost? | hospital trips that pass ≥ 2 signals, ambulance at minute 25 of the peak hour | 10 seeds per trip, corridor vs no pre-emption: ambulance travel time and total delay |
| E6 | How many sensors does a twin need, and where? | E1 runs as "reality"; K ∈ {5,10,20,40,80}; random / busiest / greedy coverage | test runs: MAE of every non-sensor road's speed ratio; baselines no-sensor and nearest-sensor |
| E7 | How much does weather add? | clear, light rain, heavy rain, fog (published factors, calibrated) at medium and peak | 10 seeds, paired vs clear |
| E8 | What if everyone takes the detour? | 3 E3 sites, share 0-100 % of affected drivers sent to the best detour | 10 seeds, paired vs 0 % (drivers detour on arrival) |
| E9 | What do demand policies do? | mixed peak hour; odd-even 30 % fewer car trips; 20 % car trips moved to buses | 10 seeds, paired vs no policy; delay, travel time, CO₂ |
| E10 | Incident playbook | 12 busiest non-roundabout roads; 5 responses | **exploratory**: 3 test seeds, options ranked on the seeds they are shown for |

## 5. Threats to validity

| Threat | Mitigation / status |
|---|---|
| Synthetic demand, no calibration against real counts | Stated everywhere; results describe the *model*, not Greater Noida traffic |
| Inferred signals, lanes and speeds | Rule documented; sensitivity of the signal rule reported (§2.2) |
| Homogeneous car fleet, lane-based driving | E0-E3 use cars only. Version 2 adds a mixed fleet with SUMO's sub-lane model and assumed shares and parameters, not calibrated to Indian heterogeneous traffic [R8] |
| Weather factors from US freeways | Published values (HCM 2010, FHWA/SHRP 2) calibrated on a test signal; transfer to Indian urban roads is an assumption |
| Assumed occupancy, event volumes, policy compliance | Marked "assumed" in UI and docs; ₹ only from user-entered values |
| Free-flow habitual routing | May overstate rerouting gains (§2.3) |
| Overfitting optimisers to seeds | Tuning on train seeds only; evaluation on disjoint test seeds |
| ML leakage | Split by run; held-out closure edges; leakage unit test |
| Stochastic breakdown near capacity | Peak set below the breakdown onset; teleports penalised and reported |
| Multiple comparisons | p-values treated as descriptive; CIs and win counts reported |
| Simulator artefacts (junction deadlocks) | Teleports tracked; network rule revised; failures reported |

## 5b. Defects found during the experiments and how they were handled

| Defect | Effect | Fix |
|---|---|---|
| Vehicles removed as *stranded* were written by SUMO with `vaporized="traci"` and an arrival time, and were counted as completed | `trips_completed` over-counted, `trips_unfinished` under-counted, travel-time means slightly biased, in closure runs only; delay and J unaffected | `finished` now excludes vaporized vehicles; a regression test was added; 506 stored runs were recomputed deterministically from their trip records (`cli.py repair-metrics`); every E3 run satisfies completed + unfinished + stranded = loaded |
| Closure test assumed the run lasts beyond the closure | false test failure | test redesigned; runner logs `run_end_closure_active` |
| Signal rule placed signals at 2-incoming-edge half crossings | seed-dependent gridlock | rule revised before any reported experiment (§2.2) |
| Ambulance pre-emption v1 greened only the ambulance's own movement (all others red), so vehicles queued ahead of it that wanted to turn kept a red light | deadlock behind the ambulance: corridor runs were 3-5× slower and total delay rose ~550 % (first E5 run) | pre-emption now greens every movement of the ambulance's approach, max hold 45 s; corridor runs carry a pre-emption version in their run id; E5 re-run, the faulty runs are kept in the registry but no longer linked to E5 |
| Max-pressure v1 re-decided every second after a 7-s minimum green | frequent switching, gridlock at peak (seen in an early Control Room test) | decision period, switching threshold and minimum green added and **tuned on training seeds** (E4 tuning) before the test-seed evaluation |
| Registry overwrote a run's name when a later experiment reused the same scenario | showcase runs lost their names (e.g. renamed to an E4 tuning run) | showcase names are protected in `record_run`; two names restored |
| Departure-time advisor allowed measured speeds above the limit | "best" travel time slightly below the empty-road time | measured speeds capped at the limit; test added |
| E6 no-sensor baseline used a plain mean over arrays with gaps | roads with any empty interval fell back to "free flow": baseline MAE 0.164 instead of 0.092, so the sensor twin looked 44 % better than it is | mean ignoring gaps; time-of-run and near-closure baselines added; E6 re-run, reported as a negative result |
| E1b first used the mean over the whole horizon as target and scored horizons on different rows | error appeared to fall with the horizon (smoothing artefact) | target = 5-min window ending at the horizon; all horizons scored on the same test rows; re-run |
| Work Zone planner ranked options by delay only (found 14 Oct 2026) | options in which ~430 drivers per day abandoned their trip showed *negative* extra delay and were recommended | same eligibility rule as the Control Room; abandoned trips per day shown; test run: full closure with early diversion (45 abandoned) now ranks first |
| E10 and Control Room ranked options by delay only | options in which drivers abandon trips (stranded, removed from the network) looked cheaper; on 2 of 12 roads "do nothing" was ranked best while abandoning 80-130 more trips | an option is eligible only if it abandons at most max(5, 10 %) more trips than the best option; abandoned trips shown in the UI |

## 6. Computational environment (as used)

Version 2: mixed-traffic runs use SUMO's sub-lane model and take 1.8-3× longer (a mixed peak hour ≈ 1-2 min of
CPU). The 24-hour showcase day (47,827 trips) took 9.7 min on one core.


Windows 11, Python 3.11.9, SUMO 1.27.1 (pip `eclipse-sumo`), libsumo in-process control, 8 worker processes on
a 12-thread laptop CPU. A one-hour peak run takes about 8 to 13 s with 8 workers in parallel. Two Windows-specific
issues were found and fixed (`src/__init__.py`):

1. libsumo silently failed when Python's `sqlite3` was imported first (DLL name clash), forcing the ~10× slower
   TraCI.
2. pyarrow had to be imported before libsumo (Arrow DLL clash).
