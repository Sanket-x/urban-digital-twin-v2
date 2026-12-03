# Reproduce all experiments, figures and tests from a fresh checkout (Windows PowerShell).
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\reproduce.ps1 [-Workers 8]
param([int]$Workers = 8)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
}
$py = ".\.venv\Scripts\python.exe"
& $py cli.py check
if (-not (Test-Path "networks\greater_noida\network.net.xml")) { & $py cli.py build-network }

# Version 1: baseline, forecasting, signals, incident response (E0-E3)
& $py cli.py experiment baseline --workers $Workers
& $py cli.py experiment ml --workers $Workers
& $py cli.py experiment signals --workers $Workers
& $py cli.py experiment signals-robust --workers $Workers
& $py cli.py experiment incidents --workers $Workers

# Version 2: weather calibration, mixed traffic (E0b), max-pressure (E4), ambulance (E5),
# shadow twin (E6), weather (E7), detour overload (E8), policies (E9), playbook (E10),
# multi-horizon forecasting (E1b) and the 24-hour showcase day
& $py scripts\calibrate_weather.py
& $py cli.py experiment v2 --workers $Workers
& $py cli.py run --scenario-json scenarios\showcase\day24_mixed.json --trajectories --source showcase

& $py cli.py report
& $py -m pytest -q
Write-Host "Done. Tables: reports\tables  Figures: reports\figures  Summary: reports\results_summary.md"
