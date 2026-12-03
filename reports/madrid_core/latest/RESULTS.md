# Madrid: day/night and wider-sensor development round

16 November 2026. Application integration remains deferred.

The subsequent junction, regional-prior and route-repair results are in `reports/madrid_core/continuation/RESULTS.md`. This page preserves the preceding development round.

## Day/night uncertainty shortfall addressed in development

The new method separates daytime and nighttime residual distributions while keeping all six point models frozen.
Each forecast uses errors from the preceding seven days whose outcomes occurred before its issue-day midnight.
Across 12 tasks (six forecasts on each of two cohorts), overall, daytime and nighttime coverage is **78.50%-80.09%**.
All 36 prespecified 78%-82% checks pass: **True**.
These are retrospective September development results. The transfer cohort was previously inspected, so this is not a new independent confirmation.
The unchanged v2 rule, point models, inputs and clock handling are registered before October outcomes are inspected.

| Cohort | Target | Ahead | Day coverage | Night coverage | Overall coverage | Day width | Night width |
|---|---|---|---|---|---|---|---|
| core | Traffic count | 15 min | 79.54% | 79.72% | 79.62% | 43.484 | 20.071 |
| core | Traffic count | 30 min | 79.87% | 79.84% | 79.86% | 46.891 | 21.469 |
| core | Occupancy | 15 min | 78.50% | 79.51% | 78.95% | 5.825 | 2.051 |
| core | Occupancy | 30 min | 78.75% | 79.57% | 79.12% | 6.143 | 2.154 |
| core | Reported speed | 15 min | 79.05% | 79.63% | 79.32% | 6.814 | 9.620 |
| core | Reported speed | 30 min | 79.31% | 79.53% | 79.41% | 7.872 | 10.045 |
| transfer | Traffic count | 15 min | 79.73% | 79.98% | 79.84% | 43.668 | 20.790 |
| transfer | Traffic count | 30 min | 79.97% | 80.09% | 80.03% | 46.722 | 22.421 |
| transfer | Occupancy | 15 min | 78.64% | 79.78% | 79.17% | 5.657 | 1.755 |
| transfer | Occupancy | 30 min | 78.78% | 79.83% | 79.26% | 5.932 | 1.840 |
| transfer | Reported speed | 15 min | 78.78% | 79.45% | 79.09% | 7.546 | 9.601 |
| transfer | Reported speed | 30 min | 78.86% | 79.34% | 79.08% | 9.457 | 10.738 |

Widths use vehicles/15 min, occupancy percentage points, or km/h respectively. Count/occupancy ranges become wider in daytime and narrower at night; speed ranges adjust in the other direction.
The CSV includes common-row baseline comparisons, widths, sample sizes and daily-bootstrap uncertainty.

## Additional sensors improve demand estimation, but do not meet the spatial target

The new estimator uses **421 permitted wider-network roads**, excluding the entire wider-road group for each of the 33 held-out roads.
All 1,312 original per-road/per-slot targets were reproduced exactly; the original 131/33 split, observations and GEH<5 threshold were retained.
Count-derived features exclude each road's own label. Five calibration-only folds choose the estimator and auxiliary route-fit weight.

| Stage | Calibration CV GEH pass | Held-out estimated GEH pass | Meaning |
|---|---|---|---|
| Extra-sensor estimator | 41.2% | 42.4% | Predicted counts |
| Route fit with weak predicted counts | 47.3% | 51.5% | Assigned route flows |

These estimates were subsequently tested in SUMO. Estimated and simulated fits are separate results.

## Microscopic simulation and conservative safety checks

The earlier selected route/signal candidate passed 12/33 roads (36.4%) on each seed.
The wider-sensor candidate passed 16/33 roads (48.5%) on each seed, but one repeat recorded a collision event and entry losses increased.
Signal plans, driver settings and repeat seeds were not ranked using held-out-road counts.

| Candidate | Seed | Calibration GEH pass | Held-out pass | Passing roads | Collision events | Teleports | Not inserted | Waiting (veh-h) |
|---|---|---|---|---|---|---|---|---|
| Previous routes | 1 | 84.0% | 36.4% | 12/33 | 0 | 100 | 2018 | 234.2 |
| Previous routes | 2 | 77.1% | 36.4% | 12/33 | 0 | 95 | 2286 | 302.9 |
| Previous routes | 3 | 80.2% | 36.4% | 12/33 | 0 | 96 | 1860 | 290.1 |
| Wider sensors | 1 | 76.3% | 48.5% | 16/33 | 0 | 112 | 3116 | 406.6 |
| Wider sensors | 2 | 64.1% | 48.5% | 16/33 | 0 | 357 | 3060 | 603.4 |
| Wider sensors | 3 | 76.3% | 48.5% | 16/33 | 1 | 114 | 3004 | 371.9 |
| Conservative drivers | 1 | 73.3% | 45.5% | 15/33 | 0 | 114 | 3204 | 468.2 |
| Conservative drivers | 2 | 67.9% | 51.5% | 17/33 | 0 | 197 | 4614 | 701.2 |
| Conservative drivers | 3 | 69.5% | 42.4% | 14/33 | 0 | 181 | 5206 | 819.4 |

Conservative-driver selection: **tau12_sigma03**; zero collision events on all three seeds: **True**.
Spatial target passed: **False**. At least 29/33 roads must pass to exceed 85%.
All runs use a compatible 0.5-second step, unchanged 300-second teleport timeout and 60-minute warm-up. Remaining collisions, teleports, entry losses and seed sensitivity are reported.
The eight zipper-merge changes remain a geometry-based hypothesis; actual Madrid merge priorities have not been verified.
The spatial test has been inspected across several development rounds; a future stronger claim also needs fresh spatial/temporal confirmation.

## Capacity hypothesis tested and rejected

A second convex dual solver adds one-sided penalties for exceeding geometry-based entry capacity. Independent scalar tests check active and inactive bounds.
All three penalty strengths converged, but calibration-fold selection chose weight **0** (no extra entry penalty).
This does not support replacing the previous route fit, and no duplicate simulation was run for identical fitted flows. Junction interactions and routing remain unresolved.

## Pending data and next actions

1. Obtain the official October archive and run both frozen interval confirmations. Local DNS still fails; desktop/browser control is unavailable in this session, so no download or unseen-month pass is claimed.
2. Obtain compatible morning vehicle turning/OD observations, and verify the eight merge priorities against an authoritative road source. Exact sites and map links are in `reports/madrid_core/merge_verification_sites.json`; map links alone are not verification. Do not fit the withheld counter labels directly or through derived features.
3. Refit and repeat the same 33-road test only after adding defensible information or a justified structural correction. Keep physical checks and a fresh confirmation set.
4. Keep application updates deferred. For submission, report measured-data forecasting separately from the incompletely calibrated simulation.

Official archive: https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico/resource/208627-162-transporte-ptomedida-historico/download/208627-162-transporte-ptomedida-historico.zip
Save as `data/raw/madrid/traffic/10-2026.zip`. External-source findings: `reports/madrid_core/EXTERNAL_DATA_REVIEW.md`.

## Reproduction and checks

Latest core checks: **163 passed, 5 skipped, 0 failures/errors**. App API/dashboard modules are excluded because the existing Windows event-loop diagnostic hangs before request handling.
```powershell
.venv/Scripts/python.exe scripts/madrid_stratified_intervals.py
.venv/Scripts/python.exe scripts/madrid_wide_sensor_fit.py
.venv/Scripts/python.exe scripts/madrid_wide_route_fit.py
.venv/Scripts/python.exe scripts/madrid_wide_route_validate.py
.venv/Scripts/python.exe scripts/madrid_capacity_fit.py
.venv/Scripts/python.exe scripts/madrid_wide_safety_check.py
.venv/Scripts/python.exe scripts/madrid_latest_report.py
```

After the archive is available:

```powershell
.venv/Scripts/python.exe scripts/madrid_october_confirm.py
.venv/Scripts/python.exe scripts/madrid_stratified_intervals.py --month october --cohort core
```
