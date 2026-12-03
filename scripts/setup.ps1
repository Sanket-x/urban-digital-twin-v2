# One-command setup on Windows: Python environment, SUMO (pip), web app build and a quick check.
# Usage:  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
# Then:   .\.venv\Scripts\python.exe cli.py serve      (open http://127.0.0.1:8000)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating Python virtual environment (.venv)"
    python -m venv .venv
}
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt

if (Get-Command npm -ErrorAction SilentlyContinue) {
    Push-Location frontend
    npm ci
    npm run build
    Pop-Location
} else {
    Write-Warning "Node.js/npm not found: the web app cannot be built (install Node 18+). The API and Streamlit console still work."
}

& $py cli.py check
if (-not (Test-Path "networks\greater_noida\pois.json") -and (Test-Path "data\raw\greater_noida.osm")) {
    & $py cli.py build-places
}
Write-Host ""
Write-Host "Ready. Start the web app with:  $py cli.py serve   then open http://127.0.0.1:8000"
