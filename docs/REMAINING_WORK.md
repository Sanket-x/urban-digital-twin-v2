# Remaining work

*Checked on 3 November 2026 against the code, the docs, the run registry and git. Tick items as they are done.*
*`TODO_ROADMAP.md` explains why each item matters for the marks; this file is the current open list.*

**Who does it:** **[You]** = decision or action only you or the team can take, **[Claude]** = Claude can do it,
**[Both]** = shared.

---

## 0. Where things stand today

| Area | State |
|---|---|
| Web app | Runs at http://localhost:8000 (`python cli.py serve`); `/api/health` answers `ok` |
| Python tests | 165 passed, 5 skipped (the 5 are the opt-in browser tests); `ruff`: clean |
| Browser tests | 5 passed (`UDT_BROWSER_TESTS=1`, Playwright Chromium) |
| Frontend unit tests | 15 passed (`npm test`) |
| Dependency audit | `npm audit`: 0 vulnerabilities; `pip-audit`: none |
| Docker | Image builds and runs on the laptop (checked 2 Nov); the local image was then deleted to free 14 GB on C:. CI builds its own |
| Git | `main` = `origin/main` (last commit 31 Oct 2026); **98 changed files not committed** |
| Madrid calibration | App (v3): 12 % of held-out detectors with GEH < 5. Experiments (not in the app): meso **97–98 % of calibration roads** (criterion met), micro **83 % mean (78–87 %)**; held-out **42–45 %**; see §3 |
| Static demo (`site/`) | Out of date: exported before the MapLibre 6 upgrade (no map worker file in `site/assets`) |

---

## 1. Decisions only you can make (Claude waits for these)

- [ ] **[You] Adopt the better Madrid calibration in the app?** Best test so far: 33 % held-out (see §3).
  Yes means:
  - change the Madrid vehicle types and base signal plan;
  - rebuild the Madrid demand;
  - re-run all 633 stored Madrid runs (6.7 CPU-hours recorded, roughly 1-2 hours with parallel workers, estimate);
  - retrain the Madrid models;
  - update `RESULTS.md` and the Guided demo numbers.

  The result is still "indicative", because 85 % is not reached.
- [ ] **[You] Commit and push** the 98 changed files.
- [ ] **[You] LICENSE:** none exists. Choose with the guide, for example MIT, Apache-2.0, or "all rights reserved".
- [ ] **[You] IUDX letter:** should `docs/IUDX_Lucknow_Access_Request_Letter.docx` and `.pdf` go into the repo or stay local?
- [ ] **[You] Test runs in the registry:** delete them or keep them? They are:
  - Madrid: "Smoke · Madrid lab", "Test · Madrid metro suspended", "Lab · peak · closure";
  - Greater Noida: "smoke predictive", "Lab · peak · closure moderate · predictive".

  The Control Room, Detour and Work Zone runs started from the web pages are also cached results that those pages
  show, so deleting them only means they run again.
- [ ] **[You] Guide approval** for the Madrid scope change (roadmap C, still open).

---

## 2. Claude can do now (no decision needed)

### Quick (under an hour each)
- [ ] **[Claude]** Re-export the static demo with the new bundle (`python cli.py export-static --out site`) and check
      that the map worker loads from the static copy.
- [ ] **[Claude]** Add the calibration tests (`experiments/madrid/cal_A` to `cal_I`) to `RESULTS.md`. Today they
      are only in `TEST_REPORT.md` §4.
- [ ] **[Claude]** Tick the finished items in `TODO_ROADMAP.md`.

### Documentation (roadmap I)
- [ ] **[Claude]** Update `FINAL_REPORT.md`, `MILESTONE2_DESIGN_MVP.md` and `PRESENTATION_OUTLINE.md`: none of them
      mentions Madrid or version 2 yet.
- [ ] **[Claude]** Describe the architecture in digital-twin layers (data → model → services) and map the features to
      ITS service categories.
- [ ] **[Claude]** Classify the twin honestly: a digital model today, and a digital shadow once real data is replayed.
- [ ] **[Claude]** One-page plain-English explainer per module (roadmap A).

### Bigger features (roadmap D, E, J)
- [ ] **[Claude]** Reliability Score on every recommendation (Control Room, Detour Advisor, Work Zone): "works on X of N
      days, worst case Y %". Not built.
- [ ] **[Claude]** Stress tests (+10 % and +20 % traffic, rain, other seeds) with a robustness chart, plus a
      robustness summary across all experiments. Not built.
- [ ] **[Claude]** Deep-learning comparison (GRU/LSTM vs gradient boosting vs historical average vs persistence, same
      test split, both cities). Not built; needs a PyTorch download (file, source and size reported before).
- [ ] **[Claude]** Replay twin: feed a real Madrid day every 15 minutes and forecast the next 30 minutes.
- [ ] **[Claude]** Speed numbers: how many times faster than real time, and model response time.
- [ ] **[Claude]** Automatic best-split detour recommendation for any road. The Detour study tests fixed shares today.
- [ ] **[Claude]** Handle missing or faulty detector data and report its effect.

### Madrid experiments still missing (roadmap C)
- [ ] **[Claude]** E0 baseline, E3 incidents, E8 detour overload and E7 weather with real rainy days on Madrid. The
      roadmap says to run them after the calibration passes. Done for Madrid so far: M0, E1/E1b, E2, E6, E10.
- [ ] **[Claude]** E11: ML forecasting and the sensor study on real data.
- [ ] **[Claude]** Wider validation on held-out detectors: % accuracy, occupancy trends, M-30 speeds (only GEH today).

### Paper and demo (roadmap G)
- [ ] **[Claude]** Draft the 6-8 page paper; the team edits and owns it.
- [ ] **[Claude]** Prepare the static export for GitHub Pages; **[You]** publish it.

---

## 3. Madrid calibration: where it stands

All tests below use the same targets (weekday 07:30-09:00, April-July medians) and the same 20 % held-out detectors.

| Test | Held-out GEH < 5 | Calibration GEH < 5 | Simulated / observed | Folder |
|---|---|---|---|---|
| v3 (in the app today) | 12 % | 5 % | 0.34 | `experiments/madrid/v3` |
| Route pool weighted to main roads, minor entries 300 veh/h/lane, actuated signals | 21 % | 14 % | 0.44 | `cal_A` |
| Same with the default signals | 18 % | 6 % | 0.39 | `cal_C` |
| `cal_A` routes + Webster signal timings | 30 % | 13 % | 0.48 | `cal_E` |
| `cal_A` routes + driver parameters (sigma 0, tau 0.9 s, minGap 2 m, lcStrategic 5, lcCooperative 1) + actuated signals | **33 %** | **30 %** | **0.61** | `cal_F` |
| Same driver parameters, default signals | 24 % | 8 % | 0.45 | `cal_G` |
| Stronger lane changing (lcStrategic 10, lcAssertive 2), actuated signals | 33 % | 26 % | 0.59 | `cal_I` |

- **Main cause:** the modelled network carries well under half of the counted traffic. Vehicles queue at the entries
  and get stuck changing lanes.
- **Diagnosis, 3 November** (164 counted roads, totals over 07:30-09:00):

  | Step | v3 | best test |
  |---|---|---|
  | Observed counts | 100 % | 100 % |
  | routeSampler routes (demand on paper) | 90 % | 90 % |
  | After the entry caps | 90 % | 86 % |
  | Simulated by SUMO | 44 % | 66 % |

  - **Two gaps.** Even if SUMO delivered every planned vehicle on time, only 82 % of the calibration roads (and
    about 71 % of all counted roads) would have GEH < 5. So the demand also has to improve, not only the simulation.
  - **Too few vehicles, not too many.** 96-100 % of the failing roads get too few vehicles. In the best test, 78
    of the 110 failing roads are free-flowing: the traffic is held up upstream or at the entries.
  - **The counts are consistent.** No downstream detector counts more than the only road that feeds it, so data
    quality is not the cause.
  - **Every trip must enter at the 2 × 2 km boundary.** Trips that start or end inside the area are not modelled
    (parking, garages, homes). In v3, 13,153 planned vehicles had to come in through residential boundary streets,
    and only 44 % of them finished their trip.
  - Scripts: `cal_diagnose.py`, `cal_gap.py` and `cal_fit.py` in `experiments/madrid/cal_scripts/`.
- **Caveat:** the variants were compared on the held-out detectors too, so 33 % is optimistic.
- **Scripts:** `experiments/madrid/cal_scripts/`. The outputs take about 400 MB on D:.
### Calibration push, 3 November (folders `experiments/madrid/v5`, `v6`, `big6`)

Settings were ranked on the **calibration** roads only. The held-out roads are the same 33 detectors as v3,
matched by detector id.

**What was added to the network** (code in `src/data/network.py` and `src/data/osm.py`, switched on by config flags):
- **Turn restrictions:** "no left turn" and similar rules from OSM. The old download had none; the core now has
  120 and the large area 281.
- **Turn lanes:** taken from the OSM `turn:lanes` tags (`--osm.turn-lanes`).
- **Real signal locations:** the Madrid signal-head register
  ([Cabezas semáforos](https://datos.madrid.es/portal/site/egob/menuitem.c05c1f754a33a9fbe4b2e4b284f1a5a0/?vgnextoid=1e69ee425d7c6410VgnVCM2000000c205a0aRCRD&vgnextchannel=374512b9ace9f310VgnVCM100000171f5a0aRCRD&vgnextfmt=default))
  confirmed all 96 existing signals and added 8 junctions that have a real signal but no OSM tag (30 in the large
  area).
- **Missing lane counts:** copied from other segments of the same street, 65 ways in the core and 234 in the large
  area.
- **Signal timing:** no public timing plans exist. The city's control centre changes cycle, split and offset in real
  time
  ([Semáforos que no comunican](https://datos.madrid.es/dataset/208426-0-trafico-semaforos-no-comunican)), so the
  model uses Webster timings from the calibrated flows, run as actuated signals.
- **Warm-up:** 60 minutes (07:00-08:00) instead of 30.

**Results** (GEH < 5):

| Run | Calibration roads | Held-out roads | Simulated / observed |
|---|---|---|---|
| v3 (in the app today) | 5 % | 12 % | 0.34 |
| v5: turn lanes + restrictions + city signals, driver parameters, actuated | 40 % | 18 % | 0.64 |
| v5 + 60-minute warm-up | 44 % | 18 % | 0.65 |
| **v6: + lanes from the same street, Webster-actuated, 60-minute warm-up (best)** | **44 %** | **21 %** | **0.65** |
| v6, max-pressure (adaptive) signals | 30 % | 24 % | 0.60 |
| v6, random search of 16 driver-parameter sets | 18-38 % | 15-30 % | 0.56-0.64 |
| v6 + trips that start inside the area | 12 % | 15 % | 0.52 |
| v6 + simulation feedback (targets raised where too few vehicles arrived) | 8 % | 21 % | 0.50 (gridlock) |
| v6, minor entries 450 veh/h/lane | 39 % | 12 % | 0.65 |
| Large area 3.6 × 3.6 km (core + 0.8 km buffer, 4,791 roads, 420 count roads), actuated, 30-minute warm-up | 6 % (core 2 %) | 9 % | 0.27 (29,557 vehicles never entered; 88 min per run) |

**Why 85 % is not reached** (v6 best run, `paper_fit.py` and `demand_cv.py`):
- **Calibration roads pass on paper but not in the simulation.** routeSampler's routes reach **87 %** GEH < 5 on
  paper (81 % after the entry caps), but only 44 % after simulation. The network still delivers 65 % of the
  counted traffic.
- **Where the traffic is lost:** 52 jam heads, mostly at signalised arterial junctions, where an approach does not
  get enough green or the exit road is full. The M-30 queues back from its off-ramps.
- **Held-out roads cannot pass even on paper.** The fitted routes reach only **24 %** GEH < 5 on the held-out roads
  before any simulation. Cross-validation inside the calibration roads gives 33-39 % on roads the fit did not see,
  for every route pool tried:
  - random routes;
  - fastest routes;
  - weighted sampling;
  - trips that start inside the area;
  - the 3.6 km area with 420 count roads: 40 % on the core roads.

  Link counts alone do not tell which way each car went, so roads without a counter are guessed.
- [x] **EDM2018 origin-destination prior (tried 3 November, folder `experiments/madrid/edm`).** Result: almost no
  gain on unseen roads.
  - **Data (downloaded 3 November, CRTM licence [crtm.es/licencia-de-uso](https://www.crtm.es/licencia-de-uso)):**
    - `data/raw/edm2018/EDM2018VIAJES.xlsx`, 22.9 MB: 222,744 survey trips with 1,259-zone origin and destination,
      mode, departure time and expansion factor. ArcGIS item `6afd4db8175d4902ada0803f08ccf50e`, listed on
      [datos.gob.es](https://datos.gob.es/en/catalogo/a13002908-resultados-de-la-edm-2018).
    - `data/raw/edm2018/ZT1259.geojson`, 19.5 MB: the 1,259 transport zones, from the CRTM ArcGIS feature
      service `ZonificacionZT1259`.
    - `data/raw/madrid_region/madrid_region_main.osm`, 22.4 MB: Madrid motorway–tertiary roads from Overpass
      (OpenStreetMap, ODbL).
    - (datos.crtm.es and datos.comunidad.madrid did not answer; the same files came through arcgis.com.)
  - **Method** (`cal_scripts/edm_prior.py`, `prior_alts.py`, `od_fit.py`):
    1. Take 17,628 car, taxi and motorbike trips departing 06:15–09:15. Give each trip 5 random points in its
       origin and destination zones.
    2. Route them on the Madrid-wide main-road network.
    3. Map where each route enters and leaves the 2 × 2 km box to the detailed network, matching on OSM way ids,
       with geometry as fallback.
    4. Result: 6,205 trip points reach the box between 07:00 and 09:00, about 45,000 vehicles/hour once expanded.
    5. Give each entry→exit pair 4 paths and all parallel carriageways, because the regional route cannot tell
       the M-30 main line from its side lanes.
    6. Fit the route flows to the counts with a pull towards the survey (KL penalty).
  - **Cross-validation on the calibration roads** (same 5 folds as `demand_cv.py`; held-out roads untouched):

    | Route pool and fit | Unseen-road GEH < 5 |
    |---|---|
    | random routes + routeSampler (v6 best, before) | 38.9 % |
    | survey prior alone, scaled | 17–27 % |
    | survey prior + count fit (best KL weight) | 41.2 % |
    | survey prior with path alternatives + count fit | 41.2 % |
    | survey prior + random routes + count fit | 41.2 % |
    | survey prior + routeSampler `--weighted` | 35.9 % |
  - **Why it does not help more:**
    - Each surveyed trip stands for about 36 vehicles/hour in the box, so a 300 veh/h road rests on about 8
      survey trips (±35 % noise). The survey fixes broad direction, not road-level flows.
    - Free-flow regional routing cannot choose between the M-30 main line and its side lanes; the counts must
      decide that.
    - The survey misses commercial traffic: vans, trucks and cruising taxis.
- [x] **Calibration criterion reached, 3 November (experiments only; the app is unchanged).** Folder
  `experiments/madrid/edm`, scripts in `cal_scripts/`. Four changes together:
  1. **Counting bug fixed (experiments only).** SUMO's edgeData `entered` leaves out vehicles that start on an
     edge, so counted roads where traffic enters the area read too low. For example, the M-30 ramp `48374376`
     carries 1,450–2,090 veh/h in the simulation but was scored 0. A loop detector counts every passing car, so
     the experiments now use `entered + departed` (`cal2.py --count-departed`, re-scoring with `reeval.py`).
     - On its own this adds 2–5 points; v6 best goes from 44.3 % to 48.1 %.
     - The app's evaluation (`src/experiments/madrid_calibration.py`, `read_edgedata`) still has the bug, and
       v3 in the app is scored the old way. Fixing it there is waiting for your go-ahead.
  2. **Mesoscopic simulation** (`--mesosim`, junction control, lane queues; settings from a 32-run search
     ranked on calibration roads). 20 s per run instead of 12 min, and much less sensitive to OSM junction
     geometry.
  3. **No route trimming** (`--no-fix`): the entry caps and trims cost 6 points on paper.
  4. **Route flows fitted to the counts with the EDM2018 prior** (`od_fit.py`): KL weight 0.03, chosen by
     5-fold cross-validation on calibration roads. 07:00–08:00 and 08:00–09:00 are fitted separately. Vehicles
     are drawn from the fitted flows (`fit_to_routes.py`), or routeSampler samples from them per 15 minutes.

  | Run (GEH < 5, 08:00–09:00) | Calibration roads | Held-out roads | Sim / observed (calib.) |
  |---|---|---|---|
  | v6 best (micro, routeSampler), old count | 44.3 % | 21.2 % | 0.65 |
  | v6 best, corrected count | 48.1 % | 18.2 % | 0.70 |
  | meso + routeSampler, no trimming, 6 seeds | 65.6–70.2 % | 15.2–18.2 % | 0.81–0.83 |
  | meso + simulation feedback (3 rounds) | 60 % → 52 % → 32 % | 12–18 % | falls (queues) |
  | meso + one fit over 07:00–09:00, 5 seeds | 76.3–84.7 % | 27.3–39.4 % | 0.93–0.95 |
  | **meso + separate fits per hour (fit2p), 4 seeds** | **96.9–98.5 %** | **42.4–45.5 %** | 0.96–0.97 |
  | meso + routeSampler drawing from the fitted routes (fitA), 4 seeds | 95.4–96.9 % | 39.4–45.5 % | 0.96 |
  | same fitted routes in **micro** SUMO (the app's model), Webster-actuated, 1 run | 76.3 % | 42.4 % | 0.84 |

  In micro the fitted routes reach 76 %, against 48 % before. The rest is lost in jams at a few junctions (72
  teleports, 1,688 vehicles never entered). Meso does not have this junction-geometry problem.

  - **No leakage.** The held-out counts are never used in the fit, the prior scale, the time profile, the KL
    weight or the meso settings. The 33 held-out roads are the same detectors as v3.
  - **Held-out roads still fail on route choice**, not on jams: of the 18 failures, 11 are too low and 7 too
    high (e.g. Avenida de Ramón y Cajal 1,811 vs 819 veh/h, Calle de José Silva 144 vs 955). This matches the
    ~38–41 % that cross-validation predicts for roads the fit has not seen.
- [x] **Milestone frozen (4 November):** everything above (network, fitted demand, targets, settings, scripts,
  per-run results, README with reproduce commands, SHA-256 checksums) is in
  `experiments/madrid/milestones/m1_2026-11-03/` (read-only) and `m1_2026-11-03.zip`.
- [ ] **Push towards 85 % (in progress, 4 November):**
  - **Micro:** two searches of driver and junction-behaviour settings on the fitted routes (32 runs, ranked on
    calibration roads only).
    - Best setting (`micro/best_s1_07_vtype.txt`, Webster-actuated, max factor 2.83): `tau=0.7, minGap=2.21,
      sigma=0.431, accel=3.2, lcStrategic=1.39, lcCooperative=0.81, lcAssertive=2.6, lcSpeedGain=2,
      jmTimegapMinor=0.751, impatience=0.877`.
    - **85.5 %** on calibration roads in its search run (from 76.3 %).
    - Seed check (2 more vehicle draws, 2 more SUMO seeds): 87.0 / 84.7 / 80.2 / 77.9 %, so
      **83.1 % on average (77.9–87.0 %)**. Held-out 36–42 %. 92 % of traffic delivered.
    - All remaining micro failures are too low: queues hold traffic back at a few signals. Example: Víctor de la
      Serna gets 11 s of a 66 s cycle at the Costa Rica cluster.
    - Signal control with the same setting:

      | Control | Calibration | Held-out |
      |---|---|---|
      | Webster-actuated | 81.7 % | 36.4 % |
      | SUMO actuated | 77.1 % | 42.4 % |
      | Fixed Webster | 65.6 % | 33.3 % |
      | Max-pressure | 61.8 % | 30.3 % |

      Webster-actuated stays.
    - Rejected (calibration roads, 5 runs each):

      | Change | Mean |
      |---|---|
      | Sigma 0.2 | 82.9 % |
      | Sigma 0 | 85.5 % (2 runs) |
      | Maximum green capped at 40 s | about 72 % |
      | Maximum green capped at 60 s | about 76 % |
      | Teleport time 120 s | 83.5 % |

      Heavy roads need long greens.
    - **Sensitivity only:** with a 60 s teleport time the five runs reach 86.3–90.1 % (mean 88.6 %), held-out
      39–48 %. But 1.5–2 % of vehicles are teleported, about 420 of them waiting at a signal, so some vehicles
      skip long reds. It is an artefact and not the headline number.
  - **Madrid temporary counts** ([aforos no permanentes](https://datos.madrid.es/dataset/300209-0-aforos-no-permanentes),
    CC BY 4.0): one-week hourly counts by direction, 2023–2025. They are saved in
    `data/raw/madrid/aforos_np/`, mapped with `cal_scripts/aforos_np.py`.
    - About 30 sites a year fall inside the core, giving 14 new site-directions on roads without a counter.
    - They are not used yet. On the 40 roads that also have a 2026 counter, only 30 % agree within GEH 5,
      and some sites differ 2–3× between years.
  - **Day-to-day co-movement** (Hazelton 2003; Shao et al. 2014). Over 88 weekdays, road pairs that share
    many cars in the fit move together after the common day factor is removed: residual correlation 0.59
    when they share over 60 % of their flow, about 0 when they share none. `cal_scripts/od_fit_cov.py` adds
    this to the fit. **Result: no gain.** Cross-validated GEH < 5 on left-out calibration roads (08:00–09:00) was
    38.2 % without it, 38.2 % with weight 0.01, 35.9 % at 0.1 and 32.8 % at 1. So it is not used.
  - **Congestion-aware route prior** (`cal_scripts/due_prior.py`): the same survey trips routed to a dynamic
    user equilibrium with SUMO's `duaIterate` in meso (20 rounds; mean trip time 329 → 277 s), instead of
    free-flow paths.
    - Cross-validation, 08:00–09:00:
      - Prior alone predicts left-out roads better: 26.7 % against 19.1 %.
      - After fitting to counts there is no gain: 37.4 % (37–38 % with the old paths mixed in) against 38.2 %.
    - Note: SUMO 1.27 meso with `--meso-lane-queue` crashes if `--no-internal-links false` is written
      explicitly, which duaIterate does by default. `-I` avoids it.
  - **Large area:** 420 counted roads (3.6 × 3.6 km). Held-out = the same physical detectors, checked by
    detector id. EDM2018 prior: 58,800 veh/h, 7,399 routes with alternatives.
    - KL weight by 5-fold CV on the 420 roads: 0.01 → 39.3 % (0.03: 39.0 %, 0.1: 39.0 %, prior alone: 18.3 %).
    - **On paper it helps the core:** left-out core calibration roads reach **43.4 %**, against 38.2 % with
      the core-only fit. This is the first method that moves this number.
    - Final fits (λ 0.01): 98.1 % / 96.9 % of the 420 roads, 44,000 / 62,300 veh/h.
    - Simulated on the large network in meso it gridlocks: 21,500 of 105,500 vehicles never enter and 4,135
      teleport, at Plaza de Castilla, Castellana and Alberto Alcocer (calibration 30 %, held-out 18 %).
      Meso signal penalties instead of junction control make it worse (19–23 %). The large network needs
      junction checks (likely the Castellana tunnels joined to surface junctions).
    - So the fitted routes are cut down to the core network (`cal_scripts/cut_routes.py`; 1,379 of 1,409
      core edges share ids). On paper they match 96 % of core calibration roads.
    - **Simulated, they do worse:**

      | Model | Calibration | Held-out |
      |---|---|---|
      | Meso, cut routes | 80.2 % | 27.3 % |
      | Micro, cut routes | 76.3 % | 27.3 % |
      | Meso, current fit2p | 98.5 % | 42.4 % |

      The large-area fit puts 79,000 vehicles into the core in 07:00–09:00, against 52,000 in the core-only fit.
      Most are on short corner segments, so 3,500–6,600 never enter. Held-out was evaluated once and not tuned
      on. The large area stays parked until its network is fixed.
    - The large-area baseline run (`big7/base`) stopped at the route-sampling step: my fit read
      `pool.rou.xml` while randomTrips was rewriting it. That file is complete (`tmp.pool.rou.xml` is the same
      plus a header). The baseline is only a comparison and can be rerun.
- [x] **Milestone 2 frozen (4 November):** micro searches, seed checks, signal and teleport tests, and the
  held-out method tests (co-movement, congestion-aware prior, large area) are in
  `experiments/madrid/milestones/m2_2026-11-04/` (read-only, README, SHA-256 checksums) and
  `m2_2026-11-04.zip`.
- [ ] **[Both]** What would still be needed for 85 % on held-out roads (every count-based method tried ends
  at 37–43 % on roads whose count is never seen):
  - **More data.** Turning counts or more counters inside the area.
  - **Bring the experiment into the app** (meso option, corrected count, fitted routes) — only when you say so.
  - **Junction checks.** Check the 52 jam heads one by one against aerial imagery (turn pockets, lanes) and fix
    them in the network.
    - For micro, start with the Costa Rica / Víctor de la Serna / Paraguay cluster, Colombia, Alfonso XIII and
      Plaza de José María Soler.
    - For the large network, start with the Castellana tunnels at Plaza de Castilla.
  - **Other data on uncounted roads.** Probe speeds or travel times (TomTom, HERE, Google: they need an
    account, which only you can create) or turning counts. The literature reports that density and speed data
    help most on unobserved links (e.g. [arXiv 2506.22499](https://arxiv.org/abs/2506.22499)).

---

## 4. Only you or the team

- [ ] **[You]** Split the modules among the team; each member learns and explains their part; fill
      `CONTRIBUTIONS_TEMPLATE.md`; memorise the 30-second pitch and the 5 key numbers (roadmap A).
- [ ] **[Both]** Weekly mock viva with `VIVA_QA.md`.
- [ ] **[You]** Literature survey:
  - search and screen the papers, and record the counts for a PRISMA diagram;
  - grow the comparison table from 13 verified papers to 20-30 (roadmap B).

  Claude verifies every citation.
- [ ] **[You]** Agree on the headline ("Can a city trust AI traffic recommendations?"). Then **[Claude]** rebuilds the
      Home page and Guided demo around it and marks the secondary pages as extra tools (roadmap F).
- [ ] **[You]** 10-12 slide deck that tells the one story.
- [ ] **[You]** GitHub publishing: authors, public or private repo, GitHub Pages; choose a target venue with the guide.
- [ ] **[You]** Greater Noida field survey (`FIELD_SURVEY_GUIDE.md`). After it, **[Claude]** counts vehicles from the
      videos with the UVH-26 models (download needs permission) and calibrates the vehicle mix (roadmap H).
- [ ] **[You]** IUDX sign-up for Lucknow data (Claude does not sign up or accept terms).
- [ ] **[You]** Check the UTD19 email when it arrives.

---

## 5. Housekeeping

- [ ] **[Claude]** After the calibration decision, delete the `experiments/madrid/cal_*` test outputs (about 400 MB),
      keeping only the adopted one.
- [ ] **[You]** Rebuild the Docker image locally only if you need it (`docker build -t urban-digital-twin .`,
      about 4-5 minutes).
- [ ] **[Claude]** Repeat the fresh-virtual-environment install check (last done for version 1).
- **Docker leftovers:** `%LOCALAPPDATA%\Docker\run.stale-*` and `%LOCALAPPDATA%\docker-secrets-engine.stale-*` hold old
  socket files that Windows cannot delete normally. They are tiny and harmless. If Docker shows the
  "sailor-ingest.sock" or "engine.sock" error again, quit Docker (never "Reset to factory defaults") and rename those
  two folders aside again.
- **Known gaps** (from `TEST_REPORT.md` §4):
  - no load test of the web API;
  - long web jobs are tested for input validation only.
