# Madrid final-year project completion plan

Started 16 November 2026. This is an execution plan, not a promise of perfect accuracy.
Existing simulations, local changes and frozen milestones must be preserved.

**User direction (16 November): application updates are deferred until desired results are obtained.**
All current work stays in isolated experiments and reports. Do not change application code, deployed
models, network files, demand files or existing simulation tables during this phase.

## Acceptance criteria

1. Results distinguish measured-data forecasting, calibrated simulation, and field outcomes.
2. Forecasts use chronological train/validation/test partitions, exact time alignment, strong baselines,
   validation-only model selection, and day-level uncertainty. Test data never train the model.
3. Count, occupancy and available M-30 speed forecasts are evaluated in their physical units.
4. Missing observations cannot become zero traffic or be silently bridged by positional shifts.
5. Calibration reports both calibration and held-out roads, all seeds, failures and simulation artefacts.
   The project's existing GEH < 5 / 85% criterion is retained; it is not a universal accuracy percentage.
6. Every released experiment identifies its network, demand, code, data and settings by checksum.
7. Current reports expose validation state and failed checks. Application integration remains deferred.
8. Required Python checks pass. Frontend build checks belong to the deferred application phase.

## Execution order

| Work | Deliverable / check | State |
|---|---|---|
| Preserve and inspect existing work | Existing dirty tree and milestones inspected; no reset or overwrite | Done |
| Real-data forecasting | Reproducible April-July train / August validation / September test benchmark, 15/30 min horizons | Done; six models scored |
| Data quality and robustness | Quality exclusions, exact timestamps, missing-input stress tests, prediction intervals | Done; separate-cohort marginal coverage confirmation passed |
| Calibration audit | Recompute frozen per-road metrics, seed variability, later-day fixed-profile checks and bottleneck list | Done; both spatial gates fail |
| App evidence status | Expose current benchmark and calibration gates in the app | Deferred by user; report-only stale-input checks implemented |
| Micro calibration improvement | Paired signal experiments, compatible time steps, conservative drivers, geometry-only merges, queue repairs and re-fitted route validation | Two rounds complete; spatial gate still fails |
| Final reporting | Machine-readable evidence, generated summary, limitations, figures and reproducible commands | Done for this research round |
| Regression checks | Meaningful validation tests and Python lint/tests | 144 core tests pass, including 19 focused tests; 5 browser skips; app suite incomplete |

## Calibration and intervention release gates

Do not replace the app's network/demand based on calibration fit alone. First freeze a candidate,
evaluate the 33 existing spatial holdouts (now a repeatedly reported validation set, not a pristine final
test), and test later days. Any further tuning must use calibration roads / validation days only.
Report denominator and excluded roads; do not remove difficult roads to raise the headline result.

The mesoscopic and microscopic models have different purposes and must stay separate. Reducing the
teleport timeout to skip queues is a sensitivity experiment, not an accuracy improvement.

If a candidate passes the predeclared checks, install it as a versioned configuration, invalidate affected
simulation caches, retrain simulation models and rerun M0/E1/E1b/E2/E6/E10, then publish only the new tables.
If it fails, keep the candidate isolated and expose the failure. Never relabel existing v3 results.

## Remaining external evidence

Turning counts, trajectories, dated signal timings and current origin/destination observations may reduce
route ambiguity. Public availability and licensing must be checked before download; unavailable records
must remain an explicit data limitation. Real traffic-control benefits require an authorised field trial;
the project can deliver reproducible simulation estimates without claiming deployment outcomes.

## Reproduction

Commands and measured outcomes will be added as the work completes. Generated evidence lives under
`reports/madrid_core/validation/`, separate from the legacy simulation experiment tables.

### Completed measured-data results

September test: MAE reductions versus the August-selected baseline (persistence) are 23.2/36.8%
for traffic counts, 18.2/26.5% for occupancy and 18.9/28.0% for reported speeds (15/30 minutes).
All six have lower daily MAE on 30/30 September days. Counts/occupancy cover 177 detectors;
reported positive speeds cover 20. These are physical-unit forecasts, not the old simulated congestion score.

An exploratory past-only, seven-day residual adaptation brings interval coverage to 79.0-79.8%
against a nominal 80%, versus 74.7-84.2% for fixed August radii. This was proposed after inspecting
initial September coverage. It does not retrain point models or use unavailable future residuals.
It has now passed a preregistered separate-detector confirmation: 78.94%-80.00% marginal coverage
on 321 additional count/occupancy detectors and 20 additional speed detectors. The same calendar
month and historical-profile input context remain limitations. Day/night conditional coverage is not 80%.
The first rule's day/night shortfall is addressed by a separately registered stratified development method;
see the latest-round report. Independent-month confirmation is ready but blocked by the local downloader's DNS/network failure.
See `reports/madrid_core/followup/RESULTS.md` and `reports/madrid_core/interval_confirmation/RESULTS.md`.

### Additional defect found and isolated

The old best micro setting has tau=0.7s but a 1s simulation step. Its stored safety statistics contain
104,046 collision events. This is a simulator diagnostic, not real-world accident data.
Time-step compatibility tests are now separate from signal-allocation experiments. A candidate must
pass a zero-collision-events quality check as well as spatial validation before it can be proposed for release.
The existing 300s teleport timeout is retained. SUMO explanation:
https://sumo.dlr.de/docs/Simulation/Safety.html

### Completed simulation findings

- The signal-deficit plan improved some calibration fits on paired seeds but did not resolve held-out-road fit.
- Compatible time steps reduced collision events to 8-19; conservative junction settings left 5-9 events.
- A geometry-only rule converted eight short lane-reducing merges to zipper junctions in an isolated network.
  It produced **zero collision events on seeds 1, 2 and 3** without shortening the teleport timeout.
- Its calibration-road GEH pass shares were **64.9%, 54.2%, 58.8%**. The spatial release gate still fails.
  This is a simulation-consistency improvement, not proof of real Madrid priority rules or readiness for integration.
- Queued vehicles, hundreds of teleports, entry losses, demand ambiguity and real merge-rule verification remain open.
  The next calibration work must address these with independent validation; do not trade overlap for an inflated fit score.

Reproduce this round with the commands in `reports/madrid_core/validation/SUBMISSION_STATUS.md`.

### Second follow-up round

- Calibration-selected free departure lanes and cooperative lane-changing settings preserve all
  51,972 original vehicles, paths and departure times. Three paired seeds reduce waiting by about
  69% and teleports by about 75%, with zero collision events. Entry loss worsens on one seed.
- A convex dual route-flow solver fixes convergence failures and provides numerical optimality
  certificates. Eight older temporary counter locations are used only as weak priors, excluding all
  permanent held-out roads. Calibration-road cross-validation selects their weight.
- The resulting selected microscopic signal/route candidate passes zero-collision checks and
  improves calibration-road fit (77.1-84.0% across seeds), but passes only 36.4% of the spatial
  validation roads. It is not adopted. The 85% spatial target remains unmet and application updates stay deferred.
- Capacity-bounded route-flow range diagnostics show the known counters leave all 33 withheld-road
  flows substantially ambiguous in the current route pool. Ranges are not confidence intervals or
  proof that no future estimator could work. Additional independent turn/route information remains needed.
- October data protocol, code, model checksums and daylight-saving handling are registered and ready.
  Save the official archive as `data/raw/madrid/traffic/10-2026.zip` and run
  `.venv/Scripts/python.exe scripts/madrid_october_confirm.py` to unblock the independent-month check.

### Two-day submission priorities

- **16 November:** complete isolated real-data evidence, data-quality checks, calibration audit and
  the first physically consistent micro experiments. Preserve all successes and failures.
- **17 November:** repeat any physically acceptable candidate on independent seeds; prioritise route
  identification and external turning/journey observations if available. Freeze the evidence and
  submission narrative rather than selecting parameters against repeatedly inspected held-out roads.
- **Before the 18 November submission:** check reproducibility and consistency of reported figures.
  If spatial calibration remains below criterion, retain it as a visible limitation and lead with the
  independently measured forecasting contribution. Do not claim field-control benefits or perfect accuracy.
- **Application integration:** still deferred. It is not part of this execution phase.

### Latest development round (16 November)

- Separate daytime/nighttime residual calibration keeps all point models frozen and uses only prior
  observed errors. All 36 prespecified checks across 12 tasks pass, with 78.50%-80.09% empirical coverage.
  Daytime count/occupancy intervals are wider and nighttime intervals narrower. Both September cohorts
  had already been inspected, so this is retrospective development; October confirmation remains pending.
- The wider 2026 sensor dataset reproduces all 1,312 original target rows exactly. A new estimator
  excludes all 33 held-out wide-road groups, uses 421 permitted road references, and excludes each
  training road's own count from count-derived features. Calibration-only CV chooses its settings.
- Weak predicted counts improve route-estimation CV from 38.2% to 47.3%; held-out assigned-flow fit
  reaches 51.5%. These are estimates, not simulated or measured improvements.
- In actual SUMO runs, the selected wider-sensor candidate passes 16/33 held-out roads (48.5%) on all
  three seeds, versus the previous 12/33 (36.4%). One seed has a collision event, another has substantially
  more teleports, and entry losses worsen. This candidate does not pass the physical/release gates.
- One-sided entry-capacity penalties converge but do not improve calibration-fold selection. Their
  unpenalised baseline is retained. Calibration-selected conservative driver settings produce zero
  collision events across three seeds, with held-out-road fit **45.5%, 51.5%, 42.4%** (seeds 1, 2, 3).
  Their entry losses and queues worsen; this is not an overall validated replacement. Full seed results
  are recorded in `reports/madrid_core/latest/RESULTS.md`.
- Core regression checks: **152 passed, 5 skipped**. The known API test runtime exclusion remains.
- Newer ESM2024 survey reports and the Calle 30 journey-time service were reviewed. They are not
  treated as street-level measured turning volumes. See `reports/madrid_core/EXTERNAL_DATA_REVIEW.md`.
- Eight exact merge locations and map links are saved in `reports/madrid_core/merge_verification_sites.json`.
  The map links locate the hypotheses; they do not verify the actual right-of-way rules.
- **Release decision:** 85% held-out-road fit and real-world validation remain unmet. Application
  integration stays deferred. Do not relabel retrospective development or assigned flows as independent
  validation, and do not present simulated benefits as measured Madrid traffic improvements.

### Reconnected continuation (16 November)

- Audited all eight merge sites against source OSM tags and the municipal signal inventory. Seven
  have an eligible signal head within 15m; none have field-verified movement priorities or timings.
  Balanced and route-weighted assumed signal phases worsen fit and queues and are not adopted.
- Regional route sampling weights match all 8,312 saved records exactly. A fit using 202 outside
  counters on 174 roads excludes the complete core detector cohort and all core-matched regional roads.
  Its updated prior fails to improve local calibration CV; the selected regional mixture is 0%.
- Legal route-cycle repair preserves endpoint roads, permits only existing turns and conserves prior
  mass. Its slight CV MAE change does not translate into a physical improvement: the selected micro
  candidate passes 14/33 roads (42.4%) on each seed, with zero collisions but worse entry losses.
  Its alternative retimed plan has a collision event and is rejected before count-based selection.
- No candidate from this continuation replaces the preceding experimental result. The 85% gate
  remains false, with the same 33 road groups and original observations.
- Core tests: **163 passed, 5 skipped**. New tests cover route legality, phase exclusivity, timestamp
  availability, sample reconstruction, excluded-label isolation and wrong-month ZIP rejection.
- October direct downloading still fails DNS resolution. Save the official ZIP in Downloads and run
  `.venv/Scripts/python.exe scripts/madrid_october_resume.py`; it checks/copies the file and invokes
  both unchanged confirmation runners. No October outcome or successful temporal pass is claimed.
- Full continuation evidence: `reports/madrid_core/continuation/RESULTS.md`.
