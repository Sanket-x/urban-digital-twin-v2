# Madrid spatial validation: additional data and structural correction

16 November 2026. Application integration stays deferred.

**The 85% target is not met**. The unchanged criterion needs at least 29/33 roads with GEH < 5 in every registered seed and zero collision events.
The original 131 calibration roads, 33 held-out roads, observed counts, one-hour warm-up, 0.5-second time step and 300-second teleport timeout were retained.

## What was tested

1. Expanded the regional stage from 174 to **1,833 outside roads**, using 2,070 permitted counters.
   The cached official April-July ZIPs supplied 1,995,729 morning readings after excluding all core detector IDs and core-associated regional roads.
   The route support remains the 2018 survey, with cached free-flow passage times. A larger counter set is not a measured vehicle OD matrix.
   Original calibration-only local CV selected regional share **0%**; the expanded regional update was therefore not adopted.
2. Removed 92 routes that start or end on internal motorway/trunk segments; boundary access remains allowed. Prior mass was preserved.
   The wider restriction on all major streets was also compared and not selected. These are route-endpoint assumptions, not a field survey of access points.
3. Added **4 current counters on 4 unscored boundary roads**. These roads were outside both original scored groups.
   Each source detector needed at least 20 valid observations in every quarter hour. Target numbers on the original 164 roads were not changed.
   Three auxiliary weights were ranked using the same five calibration folds; no held-out counts selected the weight.

| Route fit | Calibration CV GEH pass | Calibration CV MAE (veh/h) |
|---|---|---|
| Original route fit | 47.3% | 218.87 |
| No internal motorway endpoints | 48.9% | 216.07 |
| Added unscored boundary counters | 49.6% | 210.83 |

Before SUMO, the selected route estimates pass **17/33 roads (51.5%)**. Better calibration-fold performance did not close the spatial gap.

4. Tested the outside-city counters directly in the missing-road estimator, with the same six model families and five calibration folds.
   Its best calibration CV was **34.4%**, versus 41.2% for the existing smaller-area estimator. It was rejected without another route fit or simulation.
   This exposes a limitation of simply adding more regional counter rows and coarser geometry; it does not establish that all uses of citywide data must fail.

## Actual microscopic simulation

The selected demand was tested with two signal plans. Candidate selection required zero collisions, then ranked calibration-road fit. Seeds 2 and 3 used the selected plan without retuning.

| Seed | Calibration pass | Held-out pass | Roads passing | Collisions | Teleports | Not inserted | Waiting (veh-h) |
|---|---|---|---|---|---|---|---|
| 1 | 71.0% | 42.4% | 14/33 | 0 | 138 | 5283 | 647.8 |
| 2 | 72.5% | 42.4% | 14/33 | 0 | 131 | 5147 | 636.4 |
| 3 | 66.4% | 45.5% | 15/33 | 0 | 194 | 5315 | 645.8 |

## Decision and remaining dependency

No application model is replaced. Improved calibration CV is not sufficient to pass the held-out-road gate.
The route estimates still disagree on unobserved movements. Further progress needs independent, compatible vehicle OD or turning-flow evidence, or another independently verified network correction.
The existing 33-road set has already been inspected across development rounds; it is not a pristine final test. Any eventual success also needs fresh confirmation.
The measured-data October forecasting confirmations remain valid and are separate from this simulation gap.

Checks: **169 passed, 5 skipped, 0 failed**. API, API-v2, dashboard and realdata runtime test files remain excluded; the five opt-in UI tests are skipped.
All 117 protected application, point-model and frozen-protocol files remain unchanged.

The new tests cover complete spatial indexing, outside/core-road alias exclusion, excluded-label perturbations, temporal boundaries, endpoint rules and equivalence of the matrix-free solver.

## Reproduce

```powershell
.venv/Scripts/python.exe scripts/madrid_citywide_inputs.py
.venv/Scripts/python.exe scripts/madrid_citywide_prior.py
.venv/Scripts/python.exe scripts/madrid_endpoint_fit.py
.venv/Scripts/python.exe scripts/madrid_citywide_local_fit.py
.venv/Scripts/python.exe scripts/madrid_boundary_counter_fit.py
.venv/Scripts/python.exe scripts/madrid_candidate_validate.py --fit-folder reports/madrid_core/boundary_counter_fit --name boundary_counters
.venv/Scripts/python.exe scripts/madrid_spatial_push_report.py
```
