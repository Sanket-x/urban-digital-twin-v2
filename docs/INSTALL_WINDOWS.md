# Installation and troubleshooting (Windows 11)

Tested on Windows 11 Home 64-bit, Python 3.11.9, Acer Nitro V 15 (12-thread CPU, 16 GB RAM). No GPU is needed;
SUMO and scikit-learn run on the CPU.

## 1. Prerequisites

| Item | Version | Notes |
|---|---|---|
| Python | 3.10 to 3.12 (3.11 tested) | From python.org. Tick "Add python.exe to PATH" during install |
| Disk | about 1.5 GB free | venv ≈ 900 MB (SUMO wheel included); generated data ≈ 0.5 GB after all experiments |
| Internet | first install only | pip packages; optional OSM re-download. The demo runs offline afterwards |
| Node.js | 18.x LTS or newer (18.20.7 tested) | only to build the React web app once (`npm install`, `npm run build`); not needed at run time |
| Git | any | optional |

You do **not** need the SUMO Windows installer, admin rights, Docker or a GPU. The `eclipse-sumo` pip wheel contains
`sumo.exe`, `netconvert.exe`, `duarouter.exe`, `netgenerate.exe` and the SUMO tools.

## 2. Install

Open **PowerShell** in the project folder (`urban-digital-twin`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
pip install -r requirements.txt
python cli.py check
```

Expected output of `check`:

```
[ok] SUMO found: ...\.venv\Lib\site-packages\sumo
     Eclipse SUMO sumo 1.27.1
[ok] control interface: libsumo
[ok] network 'greater_noida': ...\networks\greater_noida\network.net.xml
[ok] network 'grid_demo': ...
```

If your C: drive is nearly full, keep pip's cache off it: `pip install --no-cache-dir -r requirements.txt`.

## 3. First run

```powershell
python cli.py run --level peak --seed 1           # one simulation (about 5 to 10 s)
```

### Web app (React)

```powershell
cd frontend
npm install          # about 4 min, about 600 packages (EBADENGINE / deprecation warnings are harmless)
npm run build        # type-checks (tsc) and bundles into frontend/dist
cd ..
python cli.py serve  # open http://127.0.0.1:8000
```

The home page and Live Twin animate runs that have recorded trajectories. Record one showcase run:

```powershell
python cli.py run --level peak --seed 1 --closure 63223299#0 --start 600 --end 2400 --response none --trajectories --name "Showcase peak closure (none)"
```

Any stored run can also be animated from the web app ("Generate vehicle animation"). Runs started from the
Scenario Lab are always recorded.

Optional Streamlit analyst console: `streamlit run app.py` (http://localhost:8501).

To regenerate all results (about 35 to 45 min with 8 worker processes):

```powershell
python cli.py experiment all --workers 8
python cli.py report
```

To rebuild the network from OpenStreetMap (needs internet):

```powershell
python cli.py build-network --download
```

`build-network` without `--download` rebuilds from the committed clipped extract and needs no internet.

## 4. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `SUMO was not found` | eclipse-sumo not installed in the active venv | Activate the venv; `pip install -r requirements.txt`. With a system SUMO install, set `SUMO_HOME` |
| `cli.py check` shows `control interface: traci` or runs are about 10× slower | libsumo failed to load. On Windows this happens if Python's `sqlite3` DLL was loaded first (a different `sqlite3.dll` than SUMO's) | Always import the project package (`import src`) before `sqlite3`; `cli.py` and `app.py` already do this. Check the warning text: `libsumo unavailable (...)` |
| `Unable to find a usable engine; tried using: 'pyarrow'` | pyarrow imported *after* libsumo (Arrow DLL clash) or wrong pyarrow version | Keep `pyarrow==23.0.1` (matches libsumo 1.27.1); `src/__init__.py` imports pyarrow first |
| `Warning! pyarrow ... might be incompatible with libsumo` at install | pip pulled a newer pyarrow | `pip install pyarrow==23.0.1` |
| Overpass / OSM download fails (HTTP 429/504) | public API busy or rate-limited | Retry later; the committed `data/processed/greater_noida_clipped.osm` and network work offline |
| Simulations slow while the laptop is on battery or another app is in front | Windows power throttling of background processes | Plug in; set Windows power mode to *Best performance*. The code also opts its own processes out of EcoQoS throttling |
| Streamlit says port 8501 is in use | another Streamlit instance | `streamlit run app.py --server.port 8502` |
| Map background is blank | basemap tiles need internet | Expected offline; roads, vehicles and closures are drawn from local data. In the web app pick Basemap → "Offline" |
| Web app shows only "API only" / 404 at `/` | frontend not built | `cd frontend && npm install && npm run build` |
| Web map stays empty, console shows WebGL errors | GPU/driver blocks WebGL | Update the graphics driver or enable hardware acceleration in the browser (deck.gl needs WebGL2) |
| `npm` not found | Node.js not installed or not on PATH | Install Node.js LTS from nodejs.org and reopen PowerShell |
| `PermissionError` when deleting `experiments/runs/...` | a SUMO process still has files open | Close the dashboard or experiment, then delete |
| `Activate.ps1 cannot be loaded` | PowerShell execution policy | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, or use `.venv\Scripts\activate.bat` in cmd |

## 5. Running the tests

```powershell
python -m pytest -q
```

The suite builds a small grid network in a temporary folder and runs short simulations (about 2 to 4 minutes in
total). Results of the last execution are in `docs/TEST_REPORT.md`.
