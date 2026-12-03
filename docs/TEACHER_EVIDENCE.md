# Urban Digital Twin Evidence for Capstone Evaluation

CSET400C Capstone · Bennett University · 20 November 2026

The Urban Digital Twin combines road-network simulation, measured traffic replay, short-horizon forecasts, and scenario comparison. Madrid provides measured detector data for evaluating forecasts. Greater Noida uses an OpenStreetMap road network with synthetic demand for simulation experiments. Madrid's simulator is available for scenario exploration, and its current held-out road-count calibration remains below target.

## 1. Demonstration sequence

| Show | What to explain | Saved evidence |
|---|---|---|
| Madrid → Real Traffic | Play the observed series, select a detector, and switch from a 15-minute to a 30-minute forecast. Explain mean absolute error (MAE) and show the October validation below. | [Observed traffic and 15-minute forecast](../evidences/03_Madrid_measured_traffic_forecast_15min.png) · [October forecast errors](../evidences/21_Madrid_October_forecast_MAE_vs_persistence.png) · [Interval coverage](../evidences/22_Madrid_October_prediction_interval_coverage.png) |
| Madrid → Live Twin | Open **Showcase evening peak (measured curve)**. Identify the map animation, clock, queue and speed as SUMO replay outputs. Show the stored run response in section 3. | [Madrid closure replay](../evidences/08_Madrid_Live_Twin_closure_replay.png) |
| Scenario Lab → Compare | Show a completed road closure and compare it with the baseline. Check completed and unfinished trips alongside delay before drawing a conclusion. | [Completed what-if](../evidences/36_Scenario_Lab_completed_what_if.png) · [Baseline and closure metrics](../evidences/06_Madrid_baseline_vs_closure_metrics.png) |
| Control Room, Detour Advisor and Work Zone Planner | Open saved results to show how the backend ranks incident responses, detours and work-zone options. Describe the rankings as simulation outputs for the tested conditions. | [Incident ranking](../evidences/11_Control_Room_completed_incident_ranking.png) · [Detour ranking](../evidences/12_Detour_Advisor_completed_option_ranking.png) · [Work-zone options](../evidences/13_Work_Zone_Planner_completed_options.png) |
| Backend proof | Show the architecture, raw API responses, saved automated test output and API load record. | [Architecture diagram](../evidences/31_Report_system_architecture.png) · [Data flow and database diagram](../evidences/33_Report_data_flow_and_database_design.png) · [Backend test output](../evidences/test-outputs/backend-pytest.txt) |

## 2. How the backend works

1. **Data and networks.** OpenStreetMap supplies road geometry and connectivity. The Madrid data path reads municipal 15-minute detector measurements and serves observed traffic and forecasts. Greater Noida generates synthetic origin–destination demand for its demonstration network. [Architecture](ARCHITECTURE.md)
2. **Scenario execution.** FastAPI accepts a scenario, validates its inputs and queues work. The worker invokes the CLI in a separate process and runs Eclipse SUMO through libsumo, with TraCI available as a fallback. Scenarios specify demand, a random seed and any intervention, such as a road closure. [API implementation](../src/api/server.py) · [Simulation runner](../src/simulation/runner.py)
3. **Results and replay.** The SQLite registry tracks runs. Stored outputs provide metrics, events and time series. The trajectory endpoint serves packed binary data for animated vehicle playback. A job ID lets the frontend poll for status while a simulation runs. [Registry](../src/storage/registry.py) · [Architecture](ARCHITECTURE.md)
4. **Forecasting and decision support.** The measured-data pipeline forecasts count, occupancy and reported speed. Scenario tools simulate and compare interventions. An intervention ranking represents outcomes in the modeled network under the tested settings. [Measured-data API](../src/api/realdata.py) · [Scenario analysis API](../src/api/features.py)

## 3. Backend response excerpts

The local dashboard backend returned HTTP 200 for each request below on 20 November 2026. The health response is shown in full. The other responses are excerpts.

**Service health** · `GET /api/health`

```json
{"status":"ok","jobs_active":0}
```

**City registry and active Madrid calibration** · `GET /api/cities`

```json
{
  "cities": [
    {"id":"greater_noida","runs":3087,"demand":"synthetic"},
    {
      "id":"madrid_core",
      "runs":743,
      "demand":"observed",
      "calibration":{"calibrated":false,"geh_lt5_share":0.12121212121212122,"target_share":0.85}
    }
  ]
}
```

The active Madrid run configuration achieves **12.1% of held-out detectors with GEH below 5**, against an **85% target**. GEH measures the discrepancy between observed and simulated traffic volumes. Use this simulation for indicative what-if analysis. [Calibration development results](../reports/madrid_core/latest/RESULTS.md)

**Stored Madrid evening-peak run** · `GET /api/runs/madrid_core-78a1c22d1c20`

```json
{
  "run_id":"madrid_core-78a1c22d1c20",
  "scenario":{"name":"Showcase evening peak (measured curve)","vehicles_per_hour":6300,"seed":11},
  "metrics":{
    "vehicles_loaded":20121,
    "trips_completed":19537,
    "trips_unfinished":584,
    "stranded_trips":0,
    "mean_travel_time_s":332.2637047653171,
    "teleports":53
  },
  "animated":true,
  "backend":"libsumo"
}
```

The stored run completed 97.1% of its loaded trips. The trip accounting balances: 19,537 completed + 584 unfinished + 0 stranded = 20,121 loaded. The 53 teleports are SUMO events and are reported as a separate simulation diagnostic. The 6,300 vehicles/hour value is a scenario input.

## 4. Madrid measured forecast validation

The October 2026 archive contributed **532,053 readings from 184 original-cohort detectors** across 31 days. The point models were frozen before October evaluation. The comparison used the same scored rows for the model and persistence, which carries forward the latest valid reading with a historical-profile fallback. [October validation protocol and results](../reports/madrid_core/confirmation_october/RESULTS.md)

| Forecast target | Horizon | Model MAE | Persistence MAE | Reduction |
|---|---:|---:|---:|---:|
| Count (vehicles per 15 min) | 15 min | 12.683 | 16.141 | 21.4% |
| Count (vehicles per 15 min) | 30 min | 14.197 | 21.428 | 33.7% |
| Occupancy (percentage points) | 15 min | 1.927 | 2.330 | 17.3% |
| Occupancy (percentage points) | 30 min | 2.034 | 2.715 | 25.1% |
| Reported speed (km/h) | 15 min | 3.304 | 3.955 | 16.5% |
| Reported speed (km/h) | 30 min | 3.750 | 4.979 | 24.7% |

- **Prediction intervals.** Day/night interval coverage ranged from **79.64% to 80.19%** across the October checks. All **18 of 18** overall and period-specific checks met the prespecified 78%–82% band. Speed results apply to positive source-reported speed observations. [October confirmation](../reports/madrid_core/confirmation_october/RESULTS.md)
- **Transfer to different detectors.** All six marginal coverage checks passed on an independent Madrid detector cohort, with **78.94% to 80.00%** coverage. The frozen models used historical input profiles at transfer detectors. [Transfer results](../reports/madrid_core/interval_confirmation/RESULTS.md) · [Transfer chart](../evidences/25_Madrid_independent_M30_transfer_check.png)
- **Simulation calibration remains open.** October confirms forecast performance on the measured detector series. Separate Madrid microscopic trials with a conservative driver setup achieved **42.4% to 51.5%** held-out road-count agreement across three seeds, with zero recorded collisions and remaining teleports and insertion losses. That development candidate was separate from the active dashboard configuration above. [Three-seed development results](../reports/madrid_core/latest/RESULTS.md)
- **Greater Noida intervention evidence.** In paired synthetic-demand runs at the moderate closure site, predictive rerouting reduced the study objective J by **23.5% at peak** versus no response and improved it on **10 of 10 seeds**. Results at the severe site were harmful. Report the tested site and demand level when presenting the improvement. [Experiment results](RESULTS.md) · [Paired rerouting evidence](../evidences/28_Greater_Noida_paired_rerouting_results.png)

## 5. Saved test and performance evidence

| Check | Recorded result | Evidence |
|---|---|---|
| Backend pytest | **223 passed, 5 skipped, 1 warning** in 52.68 seconds. The skipped tests were opt-in browser cases. | [Terminal output](../evidences/test-outputs/backend-pytest.txt) · [JUnit XML](../evidences/test-outputs/backend-pytest.junit.xml) |
| Frontend Vitest | **15 tests passed** across 3 files. | [Terminal output](../evidences/test-outputs/frontend-vitest.txt) |
| Browser workflows | Recorded city switching, observed traffic playback, Live Twin replay, comparison and completed incident and detour jobs. | [Recorded checks](../evidences/test-outputs/recorded-presentation-browser.json) · [Browser evidence](../evidences/17_Presentation_browser_feature_checks.png) |
| Local API load | **1,277 requests**, 12 concurrent clients, approximately 60 seconds and zero recorded failures. Endpoint p95 latency ranged from **328 to 578 ms** in this in-process ASGI test. | [Raw load record](../evidences/test-outputs/recorded-local-api-load.json) · [Latency chart](../evidences/20_Local_API_load_and_latency.png) |

## 6. Commands for the evaluation

Run the backend commands from the project root in PowerShell. The first command starts the HTTP server. In a second terminal, use the local endpoints to show the raw responses from section 3. FastAPI also exposes interactive API documentation at `http://127.0.0.1:8000/docs`.

```powershell
.venv/Scripts/python.exe cli.py serve

Invoke-RestMethod http://127.0.0.1:8000/api/health
Invoke-RestMethod http://127.0.0.1:8000/api/cities | ConvertTo-Json -Depth 8
Invoke-RestMethod http://127.0.0.1:8000/api/runs/madrid_core-78a1c22d1c20 | ConvertTo-Json -Depth 8
.venv/Scripts/python.exe -m pytest -q
npm.cmd --prefix frontend test
```

If the live demo is unavailable during evaluation, open the saved screenshots and raw outputs linked above. The evidence links resolve from this file inside the project.
