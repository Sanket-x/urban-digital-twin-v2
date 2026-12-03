# Live demonstration guide (about 10 minutes)

## Milestone 2 presentation

On the prepared laptop, double-click `site/Start_Urban_Digital_Twin.cmd` in Windows File Explorer.
The launcher opens the live dashboard in its own Chrome or Edge window with the local simulation backend.
Keep its terminal open during the demo. Real Traffic and Live Twin open at city scale. Use **Study area**
to zoom into the highlighted detector or simulation coverage and rotate the 3D map. Offline coverage includes
Madrid's regional streets and central Greater Noida. The basemap button adds wider OpenFreeMap data when connected.
If you need a regular HTTP server, run `python cli.py serve --open-browser` in the activated Python environment.
The read-only backup can be started with `site/Start_Urban_Digital_Twin_Backup.cmd` at `http://127.0.0.1:8001`.

1. Open **Start here**, then **Open forecast example**. The app selects Madrid, detector **6650** and
   **30 September 2026 at 08:30**. Switch from +15 to +30 minutes and point out the changed target time and
   prediction interval. In the backup, choose **Open the saved forecast example** on Real Traffic.
2. Return to **Start here** and open the traffic replay. Choose a saved **Showcase peak closure (none)** run.
   Select **Study area**, then use the timeline to show the closure and upstream queues.
3. Open **Compare saved runs** from **Start here**. The example pairs the closure with its baseline using the
   same demand and seed. Read trips finished alongside total delay. Use **Scenario Lab** or **Work Zone**
   if time allows for a new job.

### Explain the two Madrid tests

The forecast starts with real previous detector readings and predicts the next reading. On the frozen
October test, its 30-minute count error was **14.20 vehicles per 15 minutes**, compared with **21.43** when
using the latest reading as the prediction. This is **33.7% lower mean absolute error**.

The SUMO test starts with estimated trips, routes and signal settings. It checks how many simulated vehicles
actually reach each validation road. The frozen microscopic candidate passed **14 of 33 roads per seed**,
against a target of **29**. Some trips never entered and some routes assigned too little traffic to particular
movements. Use Madrid’s intervention results as simulated what-if evidence.

[Forecast validation](../reports/madrid_core/confirmation_october/RESULTS.md) ·
[Independent road-count check](../reports/madrid_core/completion_checks/MADRID_CALIBRATION_AND_ROAD_VALIDATION.md)

## Before the viva (the day before)

1. `.\.venv\Scripts\Activate.ps1`, then `python cli.py check`. All lines should read `[ok]`.
2. Make sure the experiment outputs exist (`reports/tables/*.csv`, `experiments/models/congestion_model.joblib`).
   If not: `powershell -ExecutionPolicy Bypass -File scripts\reproduce.ps1` (about 1 to 1.5 hours).
3. Build the web app once: `cd frontend; npm install; npm run build; cd ..`
4. Record the animated runs used in the demo, so they open instantly:
   ```powershell
   python cli.py run --level peak --seed 1 --closure 63223299#0 --start 600 --end 2400 --response none --trajectories --name "Showcase peak closure (none)"
   python cli.py run --level peak --seed 1 --closure 63223299#0 --start 600 --end 2400 --response predictive --compliance 0.75 --period 180 --trajectories --name "Showcase peak closure (ML-predictive)"
   python cli.py run --level peak --seed 1 --closure 1392918733#0 --start 600 --end 2400 --response none --trajectories --name "Showcase severe closure (none)"
   python cli.py run --level peak --seed 1 --trajectories --name "Showcase peak baseline"
   ```
5. Run `python -m pytest -q` and note the pass count.
6. Plug the laptop in and set Windows power mode to *Best performance*. Close heavy apps.
7. The demo works offline. Without internet the map background is plain dark, while roads, vehicles and closures
   are still drawn from local data.

## Demo script (web app: `python cli.py serve`, then open http://127.0.0.1:8000)

| Step | Page | Do | Say (key message) |
|---|---|---|---|
| 1 | Home | let the hero replay run | "This is a real Greater Noida network from OpenStreetMap. Every dot is a simulated car in SUMO. Demand is synthetic, and the site says so everywhere." |
| 2 | Live Twin | pick "Showcase peak closure (none)", play at 30× | "Road colours show simulated speed against the limit. Watch minute 10: the closure appears, queues build upstream, and the violet line is the detour." |
| 3 | Live Twin | toggle *Queue heatmap*, then *Signal heads*; drag the timeline | "The signal heads are the actual recorded signal states. The right panel shows live counts synced to the clock." |
| 4 | Scenario Lab | click a road on the map → red pulse and detour preview; choose peak + ML-predictive → **Run simulation** | "Inputs are validated. SUMO runs in a separate process with live progress, and a matching baseline is run automatically." |
| 5 | Scenario Lab | result cards → **Side-by-side vs baseline** | "Every delta is relative to the same demand and seed without the closure." |
| 6 | Compare | both maps play in sync; show the delta table and the queue chart | "Left: no incident. Right: closure plus response. The difference is the cost of the incident." |
| 7 | AI Lab → Forecasting | KPIs, then move the forecast slider | "On 10 held-out runs at unseen closure locations: 25% lower error than persistence, 4% lower than historical averages, calibrated 80% intervals. Left is the prediction, right is what the simulation then did." |
| 8 | AI Lab → Signal timing | per-seed dot plot | "Our optimiser won on training seeds but gridlocked on 2 of 10 unseen seeds. Actuated control is consistently best. We report that and tested a robust variant on fresh seeds." |
| 9 | AI Lab → Incident response | bar chart, medium vs peak | "ML-predictive rerouting cut peak delay by about 23% at the moderate site on all 10 seeds, but every intervention made the Pari Chowk exit worse. Hence site-specific contingency plans." |
| 10 | Experiments | run history, CSV, figures | "Every number comes from these stored runs." |
| 11 | Terminal (optional) | `python -m pytest -q` | "Automated tests, including an end-to-end test and API tests." |

## If something goes wrong

| Problem | Fallback |
|---|---|
| A new run is slow | Use the pre-recorded showcase runs (step 4 above) |
| Web app does not start | `python cli.py serve --port 8010`; or use the Streamlit console `streamlit run app.py` |
| Map is black, no roads | WebGL problem: try Chrome/Edge with hardware acceleration on; fall back to the Streamlit console |
| SUMO error in a job | The error and log are shown; run the same scenario with `python cli.py run ...` |
| Need to show without the OSM network | All pages also work with the `grid_demo` network through the CLI and the Streamlit console |

## Version 2 demo (about 12 minutes)

Before the viva, also record the v2 showcase runs. The experiment queue does this, or run each command manually:

```powershell
python cli.py run --scenario-json scenarios\showcase\day24_mixed.json --trajectories --source showcase
python cli.py run --scenario-json scenarios\showcase\ambulance_corridor.json --trajectories --source showcase
python cli.py run --scenario-json scenarios\showcase\monsoon_evening_mixed.json --trajectories --source showcase
python cli.py run --scenario-json scenarios\showcase\expo_fair_mixed.json --trajectories --source showcase
```

| Step | Page | Do | Key message |
|---|---|---|---|
| 1 | Sidebar → **Guided demo** | let it auto-play (← → to skip, Esc to exit) | "A two-minute story from stored runs and experiment tables: no hard-coded numbers." |
| 2 | **Traffic Day** | jump to Morning rush, set 300× | "24 hours of mixed Indian traffic. The day curve and vehicle mix are assumptions until field counts exist." |
| 3 | **Control Room** | click the moderate site, Road closed, 3 seeds → Analyse | "The twin tests every response in parallel and warns when one makes things worse." |
| 4 | **Detour Advisor** | click the severe site | "Short detours help when some drivers use them; here the only detour is 6.7 km, and sending more drivers makes it worse (E8)." |
| 5 | **Work Zone Planner** | pick a road, 4 h, 30 days | "People affected per day, day vs night work, and which measure hurts least." |
| 6 | **Scenario Lab** | heavy rain + waterlogging + ambulance corridor | "Published weather factors; ambulance pre-emption on the route." |
| 7 | **AI Lab → New experiments** | E4, E5, E7, E8, E9, E1b, E6 tabs | "Every claim is tested on held-out seeds, including failures such as max-pressure gridlocking on one peak seed." |
| 8 | **AI report** | from any run → Print / save PDF | "Rule-based text over measured numbers; no language model, so nothing is invented." |

Press **P** for presentation mode (larger text, higher contrast) on a projector.
