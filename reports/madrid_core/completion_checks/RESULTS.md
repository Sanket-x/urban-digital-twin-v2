# Madrid validation and local app checks

19 November 2026

The [Madrid calibration and road validation follow-up](MADRID_CALIBRATION_AND_ROAD_VALIDATION.md) adds an independent M-30 transfer comparison and a source-backed junction-priority test.

## Madrid simulation

The original movement-fit model passed **14 of 33 roads (42.4%) on each of three seeds**. The validation target requires GEH below 5 on **29 of 33 roads** and zero recorded collisions on every seed. The reported scores are tied to the established road set, which has already been inspected during development.

### Turning movements and entry queues

The seed 1 replay traced the five named detector movements through their available network connections and counted vehicles that drove the relevant turns during the evaluation hour. The recorded edge totals reproduced the frozen run. The detector descriptions establish intended movements, while physical lane coverage remains to be verified.

| Detector | Measured vehicles/hour | Simulated vehicles/hour | Split |
|---|---:|---:|---|
| 5592 | 587.25 | 430 | Calibration |
| 11350 | 475.625 | 320 | Calibration |
| 4626 | 122.625 | 94 | Calibration |
| 5545, Alberto Alcocer to Paseo de La Habana | 401.75 | 48 | Calibration |
| 11352, Ramón y Cajal to Alfonso XIII | 340.125 | 334 | Held-out diagnosis |

All **4,834** missed entries among **54,581** scheduled vehicles occurred at seven edges. Avenida de Alberto Alcocer, Avenida de la Gran Vía de Hortaleza and Calle del Príncipe de Vergara accounted for 3,031 of those entries, or 63%. [Movement and entry audit](movement_passages.json)

The first diagnostic replay wrote an edge-output file to the original run directory. The original output was restored and verified against its previously recorded SHA-256. The replay command now redirects edge output into its own directory.

### Entry-lane experiment

I used the seven edges identified by the queue audit to define a separate three-seed experiment. It selected lanes that permit continuation to the next edge for 17,025 scheduled vehicles, using SUMO's `allowed` departure policy. The route lists, departure times, signal program and vehicle parameters were frozen. [SUMO departure lane options](https://sumo.dlr.de/userdoc/Definition_of_Vehicles,_Vehicle_Types,_and_Routes.html#departlane)

| Seed | Roads passing, original → trial | Vehicles waiting to enter, original → trial | Teleports, original → trial | Trial collisions |
|---|---:|---:|---:|---:|
| 1 | 14 → 13 | 4,834 → 5,021 | 134 → 541 | 0 |
| 2 | 14 → 17 | 5,439 → 3,533 | 139 → 134 | 0 |
| 3 | 14 → 15 | 4,797 → 4,337 | 125 → 226 | 0 |

The variant failed the 29-road gate. The worst seed recorded 541 teleports and more vehicles waiting than its original run. [Three-seed results](entry_lane_validation.json)

### Independent road availability

The additional 21-morning run compared a fixed simulated hour against later October readings. About one-third of roads with complete records passed on an average day. No date had complete readings for all 33 roads. An expanded September and October screen, excluding previously used roads and sensor aliases, yielded **zero of eight candidate roads** with eight complete nonholiday weekday mornings from 08:00 to 09:00. The best road had six. [October comparison](../october_simulation_check/evidence.json) · [Fresh-road audit](fresh_road_check.json)

The [Madrid municipal signal inventory](https://datos.madrid.es/dataset/300275-0-cruces-semaforizados) lists crossing locations and initial installation dates. External evidence still needed for the simulation includes morning turn counts or suitable origin–destination observations, detector lane assignments, merge priorities, actual phase timings and a fresh road set with sufficient readings.

## Forecasting

| Check | Result | Coverage |
|---|---|---|
| October detectors outside core training | Six point forecasts beat persistence by 9% to 29% in mean absolute error | 317–318 count and occupancy detectors, 20 speed detectors. Local readings and historical profiles were available. |
| Roads treated as unsensed | Six forecasts beat nearby-sensor persistence by 1.2% to 6.6%. Mean errors were about 52 vehicles per 15 minutes, 4.3 occupancy percentage points and 14 km/h. | 147 of 309 eligible count and occupancy detectors and 12 of 20 speed detectors. The detector used as the scoring reference supplied no readings or history to the forecast. |
| Rain | Six frozen point forecasts beat persistence by 9.2% to 34.0%. Errors rose for all six when compared with matched dry hours. | 28 observed wet hours on 10 dates, using the Hortaleza rain gauge and comparable dry detector time slots. |
| Sensor failure | Tested a week-long outage, neighbouring detectors failing together, reporting delays and stuck feeds. For 15-minute counts, mean error reached 19.40 during the outage and 52.70 with a stuck feed. | Actual October labels. Flagging stuck values restored the corresponding outage-case error. |

[October detector transfer](../october_transfer/evidence.json) · [Roads treated as unsensed](unsensed_forecast.json) · [Rain forecast stress](forecast_rain_stress.json) · [Sensor failure scores](../sensor_stress/scores.csv)

The nearby-sensor check estimates performance at locations with available validation readings and two or more matching core donors. Cross-city performance still needs a compatible external benchmark. The [METR-LA archive page](https://zenodo.org/records/5146275) identifies a benchmark for Los Angeles speed. The data download was blocked by the local executor's network and unavailable browser connection.

## Scenario and recommendation evidence

- Madrid's measured rain analysis covered 66 matched wet hours. On those hours, M-30 speed averaged **3.23 km/h lower** and detector occupancy **0.66 percentage points higher** than comparable dry hours. The estimated change in volume was uncertain. [Rain analysis](../rain_match_station_107/RESULTS.md)
- The existing **135 SUMO runs** covered the baseline, incident, detour participation through 100%, the work zone, higher demand and two rain presets. Paired results report the number of wins, delay changes, trips left unserved and collision events. Actuated signals improved delay without increasing unserved trips in 15 of 15 comparisons, and one run recorded a collision. The 100% detour and broadcast arms won zero of 15 each. Rain and driver response are simulated presets. [Scenario reliability](../scenario_stress/reliability.csv) · [Run quality](../scenario_stress/run_quality.csv)
- **20 more SUMO runs** tested traffic levels estimated from 75 reporting detectors on two October mornings, 14 October and 3 October. The weekday and weekend cases used about 6,300 and 1,409 simulated departures per hour, respectively. Routing and weather presets were fixed. The four actuated-signal runs lowered delay while maintaining or increasing the number of completed trips, and recorded zero collisions. Their average delay improvement was 132.55 vehicle-hours and their smallest improvement was 14.14 vehicle-hours. The 25% diversion completed more trips in all four comparisons and increased delay in all four. The work-zone slowdown increased delay in all four. [Demand selection](observed_day_scenarios/protocol.json) · [Paired scores](observed_day_scenarios/paired.csv)
- Control Room, Detour Advisor and Work Zone display reliability across matched seeds, worst delay change and the largest increase in unserved trips. Measured intervention effects require a field evaluation. [Paired app and API results](../forecast_replay/local_api_check.json)

## Local app and performance

- **Forecast replay** shows estimates for both forecast horizons, the 80% prediction interval and the age of the most recent input. The detector can be selected from the map or using the keyboard. Chrome verified that switching horizons advanced the displayed target time by 15 minutes and received replies from the built map worker. [Browser replay check](browser_replay.json) · [Forecast replay inputs](../forecast_replay/manifest.json)
- **Long job from the UI.** Chrome selected the work-zone road on the map, submitted the job, polled to completion and displayed five result options. The run took 189 seconds. Control Room and Detour Advisor were also exercised end to end through their real API handlers. [Chrome job evidence](browser_focused.json) · [API job evidence](../forecast_replay/local_api_check.json)
- **Concurrent requests.** The local ASGI test served **1,277 requests in 60 seconds from 12 clients without errors**. The city selector now counts completed runs directly in SQLite. Concurrent first geometry requests share a single network read and coordinate conversion. Final 95th-percentile response times were 328 ms for cities, 578 ms for geometry, 422 ms for observed day data and 423 ms for forecasts. These are local in-process measurements. [Baseline load](sustained_load.json) · [Final load](sustained_load_final.json)
- **Regression checks.** The frontend production build and 15 unit tests passed. The backend suite passed 221 tests and skipped five opt-in tests. A separate Chrome run checked 28 routes across both cities, eight narrow layouts, both report pages and the invalid-city fallback. [Backend results](python.xml) · [Chrome smoke checks](browser.json)

Local browser checks route requests from a real Chrome build to the FastAPI application over a test bridge. Third-party map tiles and fonts are stubbed. Work Zone uses an isolated experiment registry. The usual five opt-in browser tests require a socket-enabled loopback server.

## Reproduction

Run the following commands from the project root on this Windows executor. The experiment artifacts and reports contain their input hashes.

```powershell
.venv/Scripts/python.exe scripts/madrid_movement_passages.py
.venv/Scripts/python.exe scripts/madrid_entry_lane_validation.py
.venv/Scripts/python.exe scripts/madrid_fresh_road_check.py
.venv/Scripts/python.exe scripts/madrid_virtual_unsensed.py
.venv/Scripts/python.exe scripts/madrid_forecast_rain_stress.py
.venv/Scripts/python.exe scripts/madrid_observed_day_scenarios.py
.venv/Scripts/python.exe scripts/madrid_sustained_load.py --socketless-windows --name sustained_load_final
npm.cmd --prefix frontend run build
& .venv/Lib/site-packages/playwright/driver/node.exe scripts/madrid_browser_check.cjs
```
