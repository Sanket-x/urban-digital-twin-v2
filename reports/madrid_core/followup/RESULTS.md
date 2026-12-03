# Madrid follow-up: fixes, independent confirmation and remaining blocker

Application code, installed models and network files remain unchanged.

For the subsequent day/night interval and wider-sensor experiments, see `reports/madrid_core/latest/RESULTS.md`. This page preserves the preceding round.

## Uncertainty method: independent-cohort confirmation passed

The 7-day past-only residual rule and six point models were fixed before this separate-cohort evaluation.
All original core detector IDs were excluded. April-July historical profiles at transfer detectors are input context, not a refit of the frozen point models.

| Quantity | Ahead | Additional detectors | Coverage | 95% daily-bootstrap interval | Mean width |
|---|---|---|---|---|---|
| Traffic count | 15 min | 321 | 79.80% | 79.0%-80.7% | 32.521 |
| Traffic count | 30 min | 321 | 80.00% | 79.2%-81.0% | 34.949 |
| Occupancy | 15 min | 321 | 79.16% | 77.6%-81.3% | 3.524 |
| Occupancy | 30 min | 321 | 79.29% | 77.7%-81.4% | 3.701 |
| Reported speed | 15 min | 20 | 78.94% | 76.0%-81.8% | 8.407 |
| Reported speed | 30 min | 20 | 79.06% | 76.0%-82.0% | 10.010 |

All six predeclared 78%-82% marginal-coverage checks passed across 30 September days.
The original exploratory finding now has confirmation on a separate detector cohort within Madrid.
This is spatial transfer within the same calendar period, not independent-month or universal coverage validation.

Conditional coverage still differs by time of day (the primary target was marginal coverage):

| Quantity | Ahead | Daytime coverage | Night coverage |
|---|---|---|---|
| Traffic count | 15 min | 72.3% | 88.6% |
| Traffic count | 30 min | 72.7% | 88.6% |
| Occupancy | 15 min | 69.2% | 90.7% |
| Occupancy | 30 min | 69.4% | 91.0% |
| Reported speed | 15 min | 81.0% | 76.4% |
| Reported speed | 30 min | 79.9% | 78.0% |

Do not interpret 80% marginal coverage as an 80% guarantee for every road or time of day.

## Queue and teleport fixes

Departure-lane choice, cooperative lane changing and driver randomness were tested with the same 51,972 trips, departure times and routes. Candidate selection used calibration counts only; seeds 2/3 did not retune parameters.
Across three paired seeds, simulated waiting time fell **68.7%** and teleports fell **74.9%**.
Collision events remained zero. Entry losses improved on average but worsened on seed 2.

| Seed | Waiting before (veh-h) | Waiting after | Teleports before | Teleports after | Not inserted before | Not inserted after |
|---|---|---|---|---|---|---|
| 1 | 826.7 | 278.7 | 348 | 87 | 2263 | 2006 |
| 2 | 909.4 | 273.4 | 379 | 103 | 1309 | 1850 |
| 3 | 948.2 | 287.2 | 379 | 88 | 2446 | 1917 |

These are paired simulation results on the isolated merge-topology hypothesis, not measured road benefits.
The existing 300-second teleport timeout was retained. Remaining teleports and entry losses are not hidden.

## Route optimiser corrected

The older log-route-flow optimisation hit its iteration limit. The new convex dual formulation solves one variable per counter rather than one per route and reports a primal-dual optimality certificate.
Eight additional historical counter locations constrain routes as weak priors. None are the held-out 2026 roads.
Calibration-fold year scaling and weight selection do not read held-out counts.
After selection: estimated calibration count fit **100.0%**; estimated held-out fit **48.5%**. These are route estimates, not simulation results.

## Full microscopic validation: 85% spatial target still fails

The route fit was simulated with original and retimed signal plans. Calibration-road fit alone selected the plan.
The following table contains the selected plan and its independent seeds:

| Seed | Calibration roads passing GEH | Held-out roads passing GEH | Collisions | Teleports | Not inserted |
|---|---|---|---|---|---|
| 1 | 84.0% | 36.4% | 0 | 100 | 2018 |
| 2 | 77.1% | 36.4% | 0 | 95 | 2286 |
| 3 | 80.2% | 36.4% | 0 | 96 | 1860 |

Spatial target passed: **False**. Application integration remains deferred.
Several alternative flow/corridor estimators were also evaluated in calibration-road CV and rejected as weaker.

## Why the spatial gap remains

A route-flow identifiability check fits all 131 known counters within GEH<5 while imposing nonnegative flows, a demand cap and generous per-road capacity upper bounds (2,200 veh/h/lane).
Within that declared model, **33/33** missing-road flow ranges are wider than 200 veh/h. Median range width: **2901 veh/h**.
Thus the known counters allow materially different route allocations on the unobserved roads. These are feasible count-model ranges, not confidence intervals or proof that every future estimator must fail.
More independent route/turn-flow information or a justified current OD prior is needed to constrain this model; parameter tuning cannot be reported as having resolved that missing information.

## October temporal confirmation

The protocol and model checksums were registered before downloading October outcomes. The local execution environment cannot resolve datos.madrid.es, so the independent-month test is blocked rather than marked passed.
The ready runner also excludes ambiguous Madrid daylight-saving clock labels instead of guessing their order.

Official archive: https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico/resource/208627-162-transporte-ptomedida-historico/download/208627-162-transporte-ptomedida-historico.zip
Save as `data/raw/madrid/traffic/10-2026.zip`, then run:

```powershell
.venv/Scripts/python.exe scripts/madrid_october_confirm.py
```

## Checks and reproduction

Latest core checks: **163 passed, 5 skipped, 0 failed/errors**. App API/dashboard tests remain outside this core run.
```powershell
.venv/Scripts/python.exe scripts/madrid_interval_confirmation.py
.venv/Scripts/python.exe scripts/madrid_queue_repair.py
.venv/Scripts/python.exe scripts/madrid_queue_seed_check.py
.venv/Scripts/python.exe scripts/madrid_temporary_count_dual.py
.venv/Scripts/python.exe scripts/madrid_route_validation.py
.venv/Scripts/python.exe scripts/madrid_identifiability_capacity.py
.venv/Scripts/python.exe scripts/madrid_followup_report.py
```
