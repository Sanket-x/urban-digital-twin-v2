# Madrid observations, scenario stress tests and local app checks

19 November 2026

The [follow-up validation checks](completion_checks/RESULTS.md) cover the turning movements, vehicle-entry queues, independent-road availability, missing-detector forecasts, and local browser and load tests.

## Measured traffic during rain

The municipal hourly precipitation file was matched to Madrid detector data for April to October 2026. Each wet quarter-hour was compared with the same detector, weekday, month and clock slot on at least two dry days. The primary gauge, J.M.D. Hortaleza, gave 66 matched wet hours on 27 dates at a 0.2 mm/h cutoff.

| Metric | Mean wet minus dry | 95% interval |
|---|---:|---:|
| M-30 reported speed | −3.23 km/h | −4.40 to −2.17 |
| Occupancy | +0.66 percentage points | +0.34 to +1.03 |
| Vehicles per 15 minutes | +1.78 | −0.92 to +4.23 |

Barrio del Pilar also showed lower speed and higher occupancy. Hortaleza's speed difference was −4.85 km/h for hours with at least 1 mm of rain. These comparisons describe observed associations. Incidents, trip choices and rainfall elsewhere in the area can also affect the readings. [Full rain analysis](rain_match_station_107/RESULTS.md)

## Madrid scenario tests

The stress test ran 135 cases on the existing Madrid app network, using three seeds and five conditions. These were clear weather, 10% more demand, 20% more demand, and light and heavy rain presets. The tested closure is on the Calle del Príncipe de Vergara. Each intervention was compared with the reference for the same seed and condition. A win means lower delay and no increase in unserved trips.

| Option | Wins | Worst delay change (veh·h) | Largest increase in unserved trips | Collision events |
|---|---:|---:|---:|---:|
| Actuated signals vs default signals without a closure | 15/15 | −240.49 | 0 | 1 |
| Closure with drivers detouring on arrival vs no closure | 0/15 | −3.00 | 217 | 0 |
| Broadcast vs drivers detouring on arrival | 0/15 | +25.47 | 0 | 0 |
| Divert 25% vs drivers detouring on arrival | 5/15 | +10.50 | 0 | 0 |
| Divert 50% vs drivers detouring on arrival | 2/15 | +18.99 | 0 | 1 |
| Divert 75% vs drivers detouring on arrival | 1/15 | +20.01 | 0 | 0 |
| Divert 100% vs drivers detouring on arrival | 0/15 | +29.69 | 0 | 3 |
| Work-zone slowdown vs no work | 3/15 | +7.17 | 6 | 0 |

On this model the closure with no active rerouting reduced recorded delay while leaving more trips unserved. Actuated signals improved the delay and trip-completion metrics, but one run registered a collision event. The road network and demand are still below the validation target. Rain in these simulations uses the existing preset assumptions. [Scenario scores](scenario_stress/reliability.csv) · [Collision and run quality audit](scenario_stress/run_quality.csv)

## Forecasting coverage and sensor robustness

The six frozen forecasts were also tested on October detectors outside the training cohort. They used the new detectors' pre-August profiles and lagged readings. Count and occupancy had 317–318 eligible detectors per horizon, and reported speed had 20. All six forecasts beat persistence, with **9.0–29.0% lower mean absolute error**. Roads without detectors remain beyond this test. [Transfer evidence](october_transfer/evidence.json)

Four additional fault types were tested against real October labels, including a one-week outage, four six-hour clustered outages, a 15-minute reporting delay and a stuck feed. For the 15-minute count forecast, error on the same week-outage rows rose from **13.71** to **19.40 vehicles per quarter-hour**. An unflagged stuck feed raised it to **52.70**. When the stuck readings were flagged as invalid, the score returned to the outage result. The experiment assumes the invalid-reading flag is available. [Sensor stress results](sensor_stress/scores.csv)

## Local app work and verification

- Madrid Real Traffic now shows September historical forecasts at selected detectors. It displays the 15- or 30-minute estimate, 80% prediction interval and latest reading age. The replay uses the same frozen models and past-only intervals as the benchmark. The replay file contains 1,916,978 evaluated forecasts across 30 days and 177 detectors. [Replay manifest](forecast_replay/manifest.json)
- Control Room, Detour Advisor and Work Zone show paired-seed reliability, worst delay change and the largest increase in unserved trips. Work Zone uses its matching day or night window without works as the reference.
- The Work Zone test exposed shared route files being written simultaneously. Demand now has a per-specification lock and publishes staged files only after successful routing. A regression test covers recovery from a truncated legacy cache and concurrent access. Real Control Room, Detour Advisor and Work Zone jobs finished through the API using an isolated registry. The forecast API also served 24 concurrent in-process requests. [Runtime evidence](forecast_replay/local_api_check.json)
- The frontend build passed and all 15 frontend tests passed. The final Python run had **221 passed and five opt-in browser tests skipped**. The in-process Windows test loop bypassed the environment's unavailable loopback socket. [Python test evidence](forecast_replay/local_tests.xml)

## Remaining validation limits

- The original Madrid simulation benchmark is **14/33 on each of three seeds**, against **29/33** required. An additional check compared its fixed flow with 21 October weekday mornings. Mean daily pass share was about 33% among roads with complete readings. No October day had all 33 roads complete. After excluding roads and sensor aliases already used in fitting, no additional road met the minimum of eight complete mornings for a separate-road test. [October simulation evidence](october_simulation_check/evidence.json)
- Available municipal counters identify some restricted movements, but their exact lane coverage and several merge priorities and signal phases remain unverified. The reviewed survey and permanent station tables have broader zones or road counts. We still need compatible morning turning flows or street-level vehicle origin–destination observations and a larger fresh road set for the spatial validation.
- The app's simulated control effects still need field evidence before they can be presented as measured traffic outcomes.

The replay export is generated with `.venv/Scripts/python.exe scripts/madrid_forecast_replay.py`. Open **Madrid → Real Traffic**, choose a September date, and select a detector. To reproduce the runtime smoke test on this Windows executor, run `.venv/Scripts/python.exe scripts/madrid_local_api_check.py --socketless-windows`.
