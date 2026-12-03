"""Export a static, read-only copy of the web app (for a public demo link, e.g. GitHub Pages).

The exporter calls the real API in-process (FastAPI TestClient) and writes every
response the static site needs into ``<out>/static-api/``; the React build is
copied next to it with ``window.__UDT_STATIC__ = true`` so the frontend reads
those files instead of a live server. Every city with simulations is exported:
its showcase runs (and, optionally, the 24-hour day in 30-minute windows), its
experiment tables, models' reports and the AI forecasts of its showcase closure; a real-data city (Madrid) also gets its
detectors and the last ``REAL_DAYS`` measured days. Simulation jobs (Scenario
Lab, Control Room, ...) need the local installation.

    python cli.py export-static --out site [--with-day]
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlencode

from src.config import PROJECT_ROOT

DIST = PROJECT_ROOT / "frontend" / "dist"
REAL_DAYS = 28                                # measured days exported per real-data city (about 0.25 MB each)
MADRID_FORECAST_DEMO = {"day": "2026-09-30", "detector": 6650}
LONG_RUN_S = 3 * 3600                         # longer runs are replayed in windows (LONG_RUN_S in useReplay.ts)
CHUNK_S = 1800


def static_path(url: str) -> str:
    """Same mapping as ``apiUrl`` in frontend/src/lib/api.ts."""
    path, _, qs = url.partition("?")
    p = re.sub(r"^/api/", "static-api/", path)
    if p.endswith("/trajectories"):
        q = dict(x.split("=", 1) for x in qs.split("&") if "=" in x)
        return f"{p}_{q['t0']}_{q['t1']}.bin" if "t0" in q else f"{p}.bin"
    if p.endswith(".png"):
        return p
    if p == "static-api/runs":                # one run list per city; other filters are ignored
        nid = dict(x.split("=", 1) for x in qs.split("&") if "=" in x).get("network_id")
        return f"{p}__network_id_{re.sub(r'[^A-Za-z0-9]+', '_', nid)}.json" if nid else p + ".json"
    if qs:
        p += "__" + re.sub(r"[^A-Za-z0-9]+", "_", qs)
    return p + ".json"


def _write_static_shell(out: Path) -> None:
    html = (DIST / "index.html").read_text(encoding="utf-8")
    html = re.sub(r'<base href="/"\s*/?>\s*', "", html, count=1)
    html = html.replace("<head>", "<head><script>window.__UDT_STATIC__=true</script>", 1)
    html = html.replace('="/assets/', '="./assets/').replace('href="/favicon', 'href="./favicon')
    (out / "index.html").write_text(html, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / "404.html").write_text(html, encoding="utf-8")


def export(out: Path, with_day: bool = False, max_runs: int = 12) -> dict:
    from fastapi.testclient import TestClient

    from src.api.server import app

    if not (DIST / "index.html").exists():
        raise FileNotFoundError("frontend/dist missing: run 'npm run build' in frontend/ first")
    out = Path(out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(DIST, out)
    c = TestClient(app)
    written = 0

    def save(url: str, *, require_rows: bool = False) -> bool:
        nonlocal written
        r = c.get(url)
        if r.status_code != 200 or (require_rows and not r.json().get("rows")):
            return False
        f = out / static_path(url)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(r.content)
        written += 1
        return True

    def write(url: str, data) -> None:
        f = out / static_path(url)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(data), encoding="utf-8")

    for url in ("/api/status", "/api/cities", "/api/networks", "/api/experiments", "/api/experiments/tables",
                "/api/ml/report"):
        save(url)
    for name in c.get("/api/experiments/tables").json()["tables"]:      # the default city's tables, no query
        save(f"/api/experiments/tables/{name}")
    cities = c.get("/api/cities").json()["cities"]
    keep, by_city = [], {}
    for city in cities:
        nid = city["id"]
        q = urlencode({"network_id": nid})
        for url in (f"/api/networks/{nid}/geometry", f"/api/networks/{nid}/buildings", f"/api/networks/{nid}/pois",
                    f"/api/networks/{nid}/map-context", f"/api/networks/{nid}/context-buildings"):
            save(url)
        if city.get("kind") == "real":
            for url in (f"/api/networks/{nid}/detectors", f"/api/networks/{nid}/observed/profile"):
                save(url)
            days = c.get(f"/api/networks/{nid}/observed/days").json()["days"][-REAL_DAYS:]
            days = [d for d in days if save(f"/api/networks/{nid}/observed?{urlencode({'date': d['date']})}")]
            observed_index = {"days": days}
            if nid == "madrid_core" and any(d["date"] == MADRID_FORECAST_DEMO["day"] for d in days):
                forecasts = []
                for metric in ("flow", "occupancy", "speed"):
                    for horizon in (15, 30):
                        query = urlencode({**MADRID_FORECAST_DEMO, "metric": metric, "horizon": horizon})
                        forecasts.append(save(f"/api/networks/{nid}/observed/forecast?{query}", require_rows=True))
                if all(forecasts):
                    observed_index["forecast_replay"] = MADRID_FORECAST_DEMO
            write(f"/api/networks/{nid}/observed/days", observed_index)
        if not city.get("simulation_ready"):
            continue
        for url in (f"/api/config?{q}", f"/api/v2/config?{q}", f"/api/control/playbook?{q}", f"/api/ml/report?{q}",
                    f"/api/experiments/tables?{q}"):
            save(url)
        for name in c.get("/api/experiments/tables", params={"network_id": nid}).json()["tables"]:
            save(f"/api/experiments/tables/{name}?{q}")
        runs = c.get("/api/runs", params={"only_animated": True, "limit": 500, "network_id": nid}).json()["runs"]
        show = [r for r in runs if r["name"].startswith("Showcase")]
        day = [r for r in show if r.get("clock_start") == 0]
        mine = [r for r in show if r not in day][:max_runs] + (day if with_day else [])
        write(f"/api/runs?{q}", {"runs": mine})          # run list restricted to the exported runs
        by_city.update({r["run_id"]: nid for r in mine})
        keep += mine
        # AI forecasts of the closure run the guided demo and the Live Twin show first, every minute
        fc = next((r for r in mine if r["name"].startswith("Showcase peak closure (none)")), None)
        for h in (5, 15, 30) if fc else ():
            for t in range(300, 3601, 60):
                if not save(f"/api/ml/forecast?{urlencode({'run_id': fc['run_id'], 't': t, 'horizon': h})}"):
                    break                          # no model for this city or horizon
    ids = set(by_city)
    for r in keep:
        rid = r["run_id"]
        for suffix in ("", "/edges", "/timeseries", "/signals"):
            save(f"/api/runs/{rid}{suffix}")
        save(f"/api/report/{rid}")
        save(f"/api/report/{rid}/map.png")
        for mode in ("normal",):
            save(f"/api/runs/{rid}/baseline?{urlencode({'mode': mode})}")
        dur = c.get(f"/api/runs/{rid}").json()["scenario"]["max_duration"]
        if dur > LONG_RUN_S:                   # the same windows as windowFor() in useReplay.ts
            for w0 in [max(0, k * CHUNK_S - 300) for k in range(int(dur // CHUNK_S) + 1)]:
                save(f"/api/runs/{rid}/trajectories?t0={w0}&t1={w0 + CHUNK_S + 600}")
        else:
            save(f"/api/runs/{rid}/trajectories")
        edge = (r.get("incident_edges") or "").split(",")[0]
        if edge:
            nid = by_city[rid]
            save(f"/api/networks/{nid}/detour?{urlencode({'edge': edge})}")
            save(f"/api/analysis/detours?{urlencode({'edge': edge, 'k': 3, 'network_id': nid})}")
    # showcase comparisons: every exported run against its normal baseline when that run is exported too
    for r in keep:
        b = c.get(f"/api/runs/{r['run_id']}/baseline", params={"mode": "normal"}).json()
        if b.get("run_id") in ids and b["run_id"] != r["run_id"]:
            save(f"/api/compare?{urlencode({'base': b['run_id'], 'other': r['run_id']})}")
    figs = PROJECT_ROOT / "reports" / "figures"
    for f in sorted(figs.glob("*.png")) if figs.exists() else []:
        save(f"/api/figures/{f.name}")
    _write_static_shell(out)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    return {"out": str(out), "runs": [r["name"] for r in keep], "files": written, "size_mb": round(size / 1e6, 1)}
