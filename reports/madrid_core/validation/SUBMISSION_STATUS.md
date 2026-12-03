# Madrid submission evidence and remaining work

Application updates remain deferred at the user's request.

## Verified new result: real-data forecasting

These forecasts are tested against real September detector readings, rather than simulated labels.
April-July trains the models; August chooses between two predeclared tree candidates; September scores them.
The scope is unseen dates at known detectors, not prediction on uninstrumented roads.

| Quantity | Ahead | Model MAE | Baseline MAE | Reduction | Days with lower MAE |
|---|---|---|---|---|---|
| Traffic count (vehicles/15min) | 15 min | 12.272 | 15.987 | 23.2% | 30/30 |
| Traffic count (vehicles/15min) | 30 min | 13.370 | 21.169 | 36.8% | 30/30 |
| Occupancy (percentage points) | 15 min | 1.878 | 2.298 | 18.2% | 30/30 |
| Occupancy (percentage points) | 30 min | 1.973 | 2.684 | 26.5% | 30/30 |
| Reported speed (km/h (reported speeds)) | 15 min | 3.168 | 3.906 | 18.9% | 30/30 |
| Reported speed (km/h (reported speeds)) | 30 min | 3.578 | 4.968 | 28.0% | 30/30 |

Every chosen baseline was persistence. Historical average and previous-week baselines are also reported.
Count/occupancy tests cover 177 detectors; reported positive-speed tests cover 20 detectors.
All paired daily-MAE bootstrap intervals favor the selected model on this test month.
These intervals resample days, not individual correlated road records; they do not prove cross-city performance.

## Robustness and uncertainty

| Quantity | Ahead | Normal MAE | 10% missing-input MAE | 20% missing-input MAE | Nominal 80% coverage |
|---|---|---|---|---|---|
| Traffic count | 15 min | 12.272 | 14.137 | 16.009 | 79.0% |
| Traffic count | 30 min | 13.370 | 15.557 | 17.764 | 84.2% |
| Occupancy | 15 min | 1.878 | 1.962 | 2.045 | 74.7% |
| Occupancy | 30 min | 1.973 | 2.053 | 2.127 | 76.6% |
| Reported speed | 15 min | 3.168 | 4.094 | 5.043 | 78.1% |
| Reported speed | 30 min | 3.578 | 4.145 | 4.755 | 78.9% |

Missing-input tests mask dynamic features in randomly selected detector/issuance rows; these are not long station outages.
Some intervals under-cover, especially occupancy. Do not claim guaranteed 80% reliability under seasonal drift.

## Calibration is still an open limitation

Meso held-out-road GEH pass share averages 43.9%; micro averages 39.4%. The target remains 85%.
The fixed April-July micro profile also performs worse on September weekdays; this check is not a day-specific replay.
The frozen micro best run has tau=0.7s with a 1s step and records 104,046 collision events.
These are simulator events, not real accident counts. A high calibration fit does not override this defect.
Compatibility tests use tau >= the time step, keep the 300s teleport timeout, and report physical quality separately.
The collision-free flag checks the collision-event counter only; it does not erase teleports, entry losses or topology uncertainty.
Official explanation: https://sumo.dlr.de/docs/Simulation/Safety.html

## Exploratory uncertainty correction

exploratory; proposed after inspecting the original September coverage

80th percentile of last 7 days' observed absolute residuals; daily update before issuance day; no future labels

| Quantity | Ahead | Fixed coverage | Adaptive coverage | Adaptive mean width |
|---|---|---|---|---|
| Traffic count | 15 min | 79.0% | 79.6% | 32.472 |
| Traffic count | 30 min | 84.2% | 79.8% | 34.966 |
| Occupancy | 15 min | 74.7% | 79.0% | 3.820 |
| Occupancy | 30 min | 76.6% | 79.2% | 4.020 |
| Reported speed | 15 min | 78.1% | 79.3% | 7.982 |
| Reported speed | 30 min | 78.9% | 79.4% | 8.859 |

Nominal coverage is 80%; all adaptive coverages are 79.0-79.8% on this month.
This uses only residuals whose targets are already observed at each issue-day boundary.
No point forecast is retrained. Confirmation on a new period is still needed.

## Independent confirmation of the uncertainty method

All six predeclared separate-detector checks passed: **True**.
The previously exploratory rule was subsequently evaluated on detector IDs outside the entire core cohort,
with the model files and method frozen before prediction. The new cohort has 321 usable count/occupancy
detectors and 20 usable positive-speed detectors. Marginal coverage is 78.94%-80.00%.
This confirms spatial transfer within Madrid for the same month; independent-month confirmation is still pending.
Day/night conditional coverage is reported separately and is not guaranteed to be 80%.

## Signal-allocation experiment

Release gate passed: **False**.
Full reproducible details: `signal_search.json`.

## Time-step compatibility experiment

Release gate passed: **False**.
Full reproducible details: `timestep_search.json`.

| Case | Seed | Calibration GEH pass | Held-out GEH pass | Collision events | Teleports | Not inserted |
|---|---|---|---|---|---|---|
| dt10_tau10 | 1 | 67.2% | 33.3% | 19 | 203 | 845 |
| dt05_original | 1 | 75.6% | 39.4% | 10 | 139 | 1117 |
| dt05_tau10 | 1 | 72.5% | 45.5% | 8 | 99 | 1455 |

## Conservative junction-behaviour experiment

Release gate passed: **False**.
Full reproducible details: `strict_timestep_search.json`.

| Case | Seed | Calibration GEH pass | Held-out GEH pass | Collision events | Teleports | Not inserted |
|---|---|---|---|---|---|---|
| strict_tau10 | 1 | 74.8% | 42.4% | 9 | 119 | 1080 |
| strict_tau07 | 1 | 61.8% | 36.4% | 5 | 696 | 1788 |

## Short-merge topology sensitivity

Release gate passed: **False**.
Full reproducible details: `merge_search.json`.

Hypothesis only: real junction priority rules need independent verification

| Case | Seed | Calibration GEH pass | Held-out GEH pass | Collision events | Teleports | Not inserted |
|---|---|---|---|---|---|---|
| merge_tau10 | 1 | 64.9% | 45.5% | 0 | 348 | 2263 |

## Independent seed checks for the merge hypothesis

Release gate passed: **False**.
Full reproducible details: `merge_seed_checks.json`.

Zipper priorities are a geometry sensitivity hypothesis; real junction rules remain unverified

| Case | Seed | Calibration GEH pass | Held-out GEH pass | Collision events | Teleports | Not inserted |
|---|---|---|---|---|---|---|
| merge_tau10 | 1 | 64.9% | 45.5% | 0 | 348 | 2263 |
| merge_tau10 | 2 | 54.2% | 39.4% | 0 | 379 | 1309 |
| merge_tau10 | 3 | 58.8% | 42.4% | 0 | 379 | 2446 |

## Latest follow-up

See `reports/madrid_core/followup/RESULTS.md` for the paired queue fixes,
convex route-solver correction, independent detector-cohort confirmation and remaining spatial-validation failure.

## Submission decisions

1. Use the real-data forecasting result as direct measured-data evidence.
2. Describe traffic-control and rerouting results as simulation experiments until calibration passes.
3. Keep the failed calibration criterion visible; do not present training fit as unseen-road accuracy.
4. Preserve all seeds, failed candidates and physical diagnostics. Application integration remains deferred.
5. A field trial and new turning/trajectory data cannot be replaced by software tuning.

## Reproduction

```powershell
.venv/Scripts/python.exe scripts/madrid_validate.py
.venv/Scripts/python.exe scripts/madrid_audit.py
.venv/Scripts/python.exe scripts/madrid_calibration_search.py --workers 3
.venv/Scripts/python.exe scripts/madrid_micro_timestep.py --workers 3
.venv/Scripts/python.exe scripts/madrid_micro_strict.py --workers 2
.venv/Scripts/python.exe scripts/madrid_merge_trial.py
.venv/Scripts/python.exe scripts/madrid_merge_check.py
.venv/Scripts/python.exe scripts/madrid_online_intervals.py
.venv/Scripts/python.exe scripts/madrid_evidence_report.py
```

Code/data hashes accompany each result; the report generator refuses stale measured-data/audit inputs.
Model files live under this report folder, separate from application models.

## Latest development round

See `reports/madrid_core/latest/RESULTS.md` for day/night uncertainty calibration,
the additional-sensor route estimator, repeated microscopic checks and remaining failed gates.

## Checks

Original focused evaluation and experiment tests: 11; initial follow-up conservation/solver/clock tests: 8.
Latest core regression counts and exclusions are recorded in CHECKS.md and core_tests.xml.
Application API and dashboard checks are outside the completed core run; the broad suite did not finish.
A bounded API diagnostic blocked inside Windows asyncio socketpair/accept before request handling and timed out at 60s.
No frontend checks are claimed because application updates were explicitly deferred.
