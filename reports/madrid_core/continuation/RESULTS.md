# Madrid continuation: completed validation and spatial target

16 November 2026. No application integration or installed-model replacement.

**The 85% held-out-road requirement remains unmet.** The existing 33 road groups and observed targets were retained.

## Junction source audit and actual simulation

All eight proposed zipper merges were audited against the source OSM ways and municipal signal inventory. **7/8** have a signal head within 15 metres whose installation predates April 2026.
This supports a signal-association hypothesis. It does not establish which movement the head controls, its timing, or the merge's actual right-of-way.
The source distinguishes circular junctions from roundabouts; generic zipper behaviour is not independently verified.
Seven isolated signal-controlled versions were tested with balanced and route-weighted exclusive approach phases, amber clearance and all-red time.
The phases are explicit assumptions, not measured Madrid programmes. Calibration-only selection chose the balanced plan; its repeated fit and queues were worse, so it is not adopted.

| Junction | Nearest eligible head (m) | Municipal crossing | Signal association |
|---|---|---|---|
| 1506821254 | 5.47 | 220 | True |
| 102582373 | 11.77 | 815 | True |
| 4539460337 | 58.87 | 1585 | False |
| 616736700 | 6.38 | 801 | True |
| 25925691 | 6.16 | 815 | True |
| 25925621 | 10.80 | 815 | True |
| 98989162 | 6.24 | 801 | True |
| 102582376 | 13.71 | 815 | True |

## Regional route-information experiment

The cached regional routing's survey trip/point/weight correspondence was recovered exactly for **8,312** saved core-crossing records.
A regional fit used **202 outside counters on 174 roads**, excluding every core detector and every regional road matched to a core detector.
It covered 60,535 sampled regional trips and matched 82.4% of the original local prior's weight by endpoint-road pair.
Neither local calibration counts nor held-out counts fitted or selected the regional stage. Outside-road cross-validation selected its regularisation.
Regional estimates remain weak: their timestamps are cached free-flow passage estimates and the route support comes from the 2018 survey.
The updated prior was then compared with the original and a 50/50 mixture using five original calibration-road folds. True held-out counts did not rank cases.

| Regional share | Pseudo-count weight | Calibration CV GEH pass | CV MAE (veh/h) |
|---|---|---|---|
| 0% | 3 | 38.2% | 249.33 |
| 0% | 30 | 47.3% | 218.87 |
| 50% | 3 | 37.4% | 243.70 |
| 50% | 30 | 45.8% | 220.02 |
| 100% | 3 | 38.2% | 239.11 |
| 100% | 30 | 45.0% | 221.19 |

Selected regional share: **0%**. The updated regional prior did not improve local CV and is not adopted.

## Route-quality and physical checks

Legal shortest paths were audited while retaining each route's exact first and last road. Unsupported turns were forbidden and total prior vehicle mass was preserved.
Cycle repair tied the original calibration-CV GEH share and slightly lowered CV MAE; it was therefore tested in SUMO.
Two signal plans were evaluated with the same fixed conservative driver settings. The retimed plan recorded one collision event and was rejected before count-based ranking.
The remaining plan was repeated on seeds 2 and 3. These results do not improve the previous candidate sufficiently for replacement.

| Candidate | Seed | Calibration pass | Held-out pass | Roads passing | Collisions | Teleports | Not inserted | Waiting (veh-h) |
|---|---|---|---|---|---|---|---|---|
| Earlier routes | 1 | 84.0% | 36.4% | 12/33 | 0 | 100 | 2018 | 234.2 |
| Earlier routes | 2 | 77.1% | 36.4% | 12/33 | 0 | 95 | 2286 | 302.9 |
| Earlier routes | 3 | 80.2% | 36.4% | 12/33 | 0 | 96 | 1860 | 290.1 |
| Previous conservative | 1 | 73.3% | 45.5% | 15/33 | 0 | 114 | 3204 | 468.2 |
| Previous conservative | 2 | 67.9% | 51.5% | 17/33 | 0 | 197 | 4614 | 701.2 |
| Previous conservative | 3 | 69.5% | 42.4% | 14/33 | 0 | 181 | 5206 | 819.4 |
| Assumed city signals | 1 | 53.4% | 39.4% | 13/33 | 0 | 373 | 6301 | 1131.9 |
| Assumed city signals | 2 | 58.8% | 42.4% | 14/33 | 0 | 321 | 5775 | 1110.5 |
| Assumed city signals | 3 | 54.2% | 45.5% | 15/33 | 0 | 467 | 5812 | 1150.8 |
| Route-cycle repair | 1 | 68.7% | 42.4% | 14/33 | 0 | 186 | 3932 | 656.3 |
| Route-cycle repair | 2 | 64.1% | 42.4% | 14/33 | 0 | 231 | 5314 | 879.4 |
| Route-cycle repair | 3 | 70.2% | 42.4% | 14/33 | 0 | 171 | 5167 | 860.5 |
| Boundary counter candidate | 1 | 71.0% | 42.4% | 14/33 | 0 | 138 | 5283 | 647.8 |
| Boundary counter candidate | 2 | 72.5% | 42.4% | 14/33 | 0 | 131 | 5147 | 636.4 |
| Boundary counter candidate | 3 | 66.4% | 45.5% | 15/33 | 0 | 194 | 5315 | 645.8 |

All experiments retained the 300-second teleport timeout, 0.5-second step and 60-minute warm-up.
At least 29/33 held-out roads must pass to meet the declared 85% gate. Latest gate passed: **False**.
The spatial set has been inspected across development rounds; a stronger eventual claim also needs fresh confirmation.

## October uncertainty confirmation

The six forecasting models and both interval protocols remain frozen. Their stored hashes match the current files.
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

## Additional attempt: wider current data and route-endpoint correction

The regional fit was expanded to **2,070 outside counters on 1,833 roads** using the cached official April-July data. All core detector IDs and associated regional roads were excluded.
Original calibration-only local CV selected **0%** regional share, so the new regional prior was not adopted.
The route pool was then restricted to remove internal motorway/trunk starts and ends while retaining boundary access and preserving prior mass.
Four previously unused current counters on 4 unscored boundary roads were added. They are outside both original scored road groups.
Calibration-only CV increased from **47.3% to 49.6%**. This did not establish held-out success.
The selected demand and signal plan were run on the registered three seeds, without further tuning. Actual results appear in the simulation table above.
The direct citywide missing-road estimator was also rejected: calibration CV 34.4%, versus 41.2% previously.
The 85% spatial gate passed: **False**. The existing road targets and scoring rule were not changed.
The full new experiment, convergence certificates, counter provenance and remaining route failures are in `reports/madrid_core/spatial_push/RESULTS.md`.

## Checks and submission decision

Core regression suite: **169 passed, 5 skipped, 0 failed**. The known API/dashboard runtime exclusions remain; no successful app API test is claimed.
This run excludes `test_api.py`, `test_api_v2.py`, `test_dashboard.py` and `test_realdata.py`; the five opt-in browser tests are skipped.
New tests cover exclusive merge phases, legal endpoint-preserving paths, exact sample-weight reconstruction, entry-time boundaries, excluded-label isolation and wrong-month archive rejection.
The contribution supported by measured data remains forecasting. Simulation calibration is incomplete; simulated traffic-control outcomes must not be described as measured improvements in Madrid.
Application integration stays deferred. Further route calibration needs defensible current turn/OD information or a verified structural correction; repeated tuning of the already inspected spatial set is not independent validation.

```powershell
.venv/Scripts/python.exe scripts/madrid_city_junctions.py
.venv/Scripts/python.exe scripts/madrid_route_quality_fit.py
.venv/Scripts/python.exe scripts/madrid_regional_prior.py
.venv/Scripts/python.exe scripts/madrid_regional_local_fit.py
.venv/Scripts/python.exe scripts/madrid_candidate_validate.py
.venv/Scripts/python.exe scripts/madrid_continuation_report.py
```
## Latest retry: route consistency and movement counters (17 November 2026)

The next isolated attempt audited explicit-turn counters, tested OD-group route consistency and tested movement-aware calibration constraints. No grouping/quarantine case beat the calibration control. The movement-aware fit tied its 49.6% CV pass rate and reduced CV MAE from 210.83 to 210.20 veh/h.

Actual selected-plan results: **seed 1: 14/33, seed 2: 14/33, seed 3: 14/33**. The unchanged 85% gate passed: **False**. All 164 scored roads and their original targets were retained. Detector lane-coverage assumptions are not field verified.

Latest regression checks: **177 passed, 5 skipped** with the same runtime-test exclusions. All 117 protected files remain unchanged. Application integration remains deferred.

Full evidence and reproducible commands: `reports/madrid_core/structural_retry/RESULTS.md`.
