# October temporal confirmation

Chrome and its connected extension were verified. The official October ZIP was downloaded through the browser after the local downloader's DNS failure.
The archive contributes **532,053 readings from 184 original-cohort detectors**, spanning all 31 October days.
The frozen clock rule excluded 728 readings with ambiguous Madrid clock labels; no DST fold was guessed.
Both protocols were registered before the archive import. **6/6** original marginal checks and **18/18** day/night-method overall/period checks passed their fixed 78%-82% coverage gates.
Day/night-method coverage ranged **79.64%-80.19%**. Every task and period spans 31 evaluation days.
The two frozen runners agree exactly on the original method's sample counts, marginal coverage and interval widths.

| Quantity | Ahead | Detectors | Original overall | Day/night overall | Daytime | Night | Day/night width |
|---|---|---|---|---|---|---|---|
| Traffic count | 15 min | 178 | 80.02% | 80.03% | 79.98% | 80.10% | 34.408 |
| Traffic count | 30 min | 178 | 80.04% | 80.06% | 79.97% | 80.16% | 37.448 |
| Occupancy | 15 min | 178 | 80.06% | 80.09% | 80.04% | 80.15% | 4.458 |
| Occupancy | 30 min | 178 | 80.07% | 80.09% | 80.00% | 80.19% | 4.679 |
| Reported speed | 15 min | 20 | 79.92% | 79.86% | 80.06% | 79.64% | 8.780 |
| Reported speed | 30 min | 20 | 79.87% | 79.82% | 79.97% | 79.65% | 9.705 |

Widths use vehicles/15 min, percentage points and km/h for count, occupancy and reported speed, respectively.
The original global-radius method still has uneven day/night coverage despite passing its marginal target; the separate day/night method passes both periods.
Coverage is empirical on this month and cohort. It is not a guarantee for every detector or under future distribution shift.

### Prespecified secondary check: point forecasts versus persistence

Persistence uses the latest valid reading, with the frozen historical-profile fallback when it is missing. Both methods use exactly the primary check's scored rows.
The interval check does not retrain or select the point models. Daily paired-bootstrap intervals describe model MAE minus persistence MAE.

| Quantity | Ahead | MAE unit | Frozen model MAE | Persistence MAE | MAE reduction | Daily difference 95% interval |
|---|---|---|---|---|---|---|
| Traffic count | 15 min | vehicles/15 min | 12.683 | 16.141 | 21.4% | -3.860 to -2.935 |
| Traffic count | 30 min | vehicles/15 min | 14.197 | 21.428 | 33.7% | -8.160 to -5.962 |
| Occupancy | 15 min | percentage points | 1.927 | 2.330 | 17.3% | -0.456 to -0.332 |
| Occupancy | 30 min | percentage points | 2.034 | 2.715 | 25.1% | -0.791 to -0.540 |
| Reported speed | 15 min | km/h | 3.304 | 3.955 | 16.5% | -0.747 to -0.519 |
| Reported speed | 30 min | km/h | 3.750 | 4.979 | 24.7% | -1.430 to -0.942 |

All **117** protected application, point-model and protocol files match the pre-validation hashes.
This is fresh temporal confirmation at known Madrid detectors. The reported-speed task covers only positive source-reported speeds; it does not validate all urban roads.
It does not establish unseen-road traffic-flow accuracy or real-world traffic-control benefit. The 85% simulation gate remains unmet.

Full sample sizes, widths, daily-bootstrap intervals and point-error diagnostics are in `reports/madrid_core/confirmation_october/secondary_diagnostics.json` and `reports/madrid_core/stratified_intervals/october_evidence.json`.

Reproduce without retraining or application integration:

```powershell
.venv/Scripts/python.exe scripts/madrid_october_resume.py
.venv/Scripts/python.exe scripts/madrid_october_diagnostics.py
.venv/Scripts/python.exe scripts/madrid_continuation_report.py
```
