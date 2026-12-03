"""Web API tests (FastAPI TestClient).

Read-only against the committed study network and the local run registry; no
simulation is started (job creation is only tested for input validation).
"""
import subprocess

import numpy as np
import pandas as pd
import pytest

from tests.conftest import ROOT

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
STUDY_NET = ROOT / "networks" / "greater_noida" / "network.net.xml"
pytestmark = pytest.mark.skipif(not STUDY_NET.exists(), reason="study network not built")


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from src.api.server import app

    return TestClient(app)


def test_status_and_config(client):
    s = client.get("/api/status").json()
    assert {"sumo", "backend", "networks", "runs_total", "model_trained"} <= set(s)
    c = client.get("/api/config").json()
    assert [lv["id"] for lv in c["levels"]] == ["low", "medium", "peak"]
    assert {r["id"] for r in c["responses"]} == {"none", "broadcast", "dynamic", "predictive"}
    assert len(c["sites"]) == 3


def test_status_recovers_from_sumo_version_timeout(client, monkeypatch):
    from src.simulation import sumo_env

    class SlowSumo:
        def get_version(self, timeout):
            raise subprocess.TimeoutExpired("sumo --version", timeout)

    monkeypatch.setattr(sumo_env, "find_sumo", SlowSumo)
    response = client.get("/api/status")
    assert response.status_code == 200
    assert response.json()["sumo"] == {"ok": False, "version": "SUMO version check timed out"}


def test_geometry_matches_network(client):
    g = client.get("/api/networks/greater_noida/geometry").json()
    info = [n for n in client.get("/api/networks").json()["networks"] if n["id"] == "greater_noida"][0]
    assert len(g["edges"]) == info["edges"]
    lon0, lat0, lon1, lat1 = g["bounds"]
    assert 77.4 < lon0 < lon1 < 77.6 and 28.4 < lat0 < lat1 < 28.6
    for e in g["edges"][:20]:
        assert len(e["path"]) >= 2 and e["lanes"] >= 1
    assert g["links"] and all(len(link["pos"]) == 2 for link in g["links"])


def test_unknown_network_and_bad_names(client):
    assert client.get("/api/networks/nope/geometry").status_code == 404
    assert client.get("/api/networks/_var_x/geometry").status_code == 400     # not a valid network id
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/api/no-such-route").status_code == 404                 # not the SPA page
    assert client.get("/api/runs/..%5Csecret").status_code in (400, 404)
    assert client.get("/api/experiments/tables/notes.txt").status_code == 400
    assert client.get("/api/figures/x.svg").status_code == 400


def _some_run(client, animated=False):
    runs = client.get("/api/runs", params={"only_animated": animated, "limit": 5,
                                           "network_id": "greater_noida"}).json()["runs"]
    if not runs:
        pytest.skip("no stored runs")
    return runs[0]["run_id"]


def test_run_search_treats_punctuation_literally(client):
    for query in ("[", "(measured curve)"):
        res = client.get("/api/runs", params={"q": query})
        assert res.status_code == 200
        assert all(query in run["name"].casefold() or query in run["run_id"] for run in res.json()["runs"])


def test_run_data_shapes(client):
    rid = _some_run(client)
    d = client.get(f"/api/runs/{rid}").json()
    assert d["scenario"]["network_id"] == "greater_noida"
    e = client.get(f"/api/runs/{rid}/edges").json()
    assert len(e["rel"]) == len(e["times"]) == len(e["halt"]) == len(e["closed"])
    assert all(len(row) == len(e["edges"]) for row in e["rel"])
    assert all(-1 <= v <= 150 for row in e["rel"] for v in row)
    ts = client.get(f"/api/runs/{rid}/timeseries").json()
    assert len(ts["time"]) == len(ts["running"]) == len(ts["halting"])
    b = client.get(f"/api/runs/{rid}/baseline").json()
    assert b["scenario"]["incident"] is None and b["scenario"]["signal_plan"] == "default"


def test_trajectories_binary_format(client):
    rid = _some_run(client, animated=True)
    raw = client.get(f"/api/runs/{rid}/trajectories").content
    n_veh, n_pts = np.frombuffer(raw[:8], "<i4")
    off = np.frombuffer(raw[8:8 + 4 * (n_veh + 1)], "<i4")
    o = 8 + 4 * (n_veh + 1)
    t = np.frombuffer(raw[o:o + 4 * n_pts], "<f4")
    lon = np.frombuffer(raw[o + 4 * n_pts:o + 8 * n_pts], "<f4")
    lat = np.frombuffer(raw[o + 8 * n_pts:o + 12 * n_pts], "<f4")
    assert len(raw) in (o + 16 * n_pts, o + 16 * n_pts + n_veh)      # optional trailing vehicle-type bytes
    assert off[0] == 0 and off[-1] == n_pts and np.all(np.diff(off) > 0)
    for v in range(min(int(n_veh), 50)):                  # time increases within each vehicle
        assert np.all(np.diff(t[off[v]:off[v + 1]]) > 0)
    assert 77.4 < lon.min() and lon.max() < 77.6 and 28.4 < lat.min() and lat.max() < 28.6


def test_missing_trajectories_is_404(client):
    runs = client.get("/api/runs", params={"limit": 300}).json()["runs"]
    plain = [r for r in runs if not r["animated"]]
    if not plain:
        pytest.skip("all runs are animated")
    assert client.get(f"/api/runs/{plain[0]['run_id']}/trajectories").status_code == 404


def test_create_run_validates_input(client):
    r = client.post("/api/runs", json={"level": "peak", "closure_edge": "no_such_edge"})
    assert r.status_code == 422 and "unknown incident edges" in r.json()["detail"]
    r = client.post("/api/runs", json={"level": "peak", "closure_edge": "652138105", "closure_start": 1200,
                                       "closure_end": 600})
    assert r.status_code == 422 and "end must be after" in r.json()["detail"]
    r = client.post("/api/runs", json={"level": "peak", "response": "teleport", "closure_edge": "652138105"})
    assert r.status_code == 422
    assert client.get("/api/jobs/doesnotexist").status_code == 404


def test_compare_and_detour(client):
    runs = client.get("/api/runs", params={"limit": 50}).json()["runs"]
    if len(runs) < 2:
        pytest.skip("need two runs")
    c = client.get("/api/compare", params={"base": runs[0]["run_id"], "other": runs[1]["run_id"]}).json()
    assert {r["key"] for r in c["rows"]} >= {"total_delay_veh_h", "mean_travel_time_s"}
    d = client.get("/api/networks/greater_noida/detour", params={"edge": "1392918733#0"}).json()
    assert d["routes"] and d["routes"][0]["length_m"] > 1000
    assert "1392918733#0" not in d["routes"][0]["edges"]


def test_site_plans_selects_lowest_training_objective():
    from src.experiments.incident_experiment import site_plans

    df = pd.DataFrame([
        dict(site="a", demand_level="peak", response="none", compliance=None, period=None, min_gain=None, objective=10.0),
        dict(site="a", demand_level="peak", response="none", compliance=None, period=None, min_gain=None, objective=12.0),
        dict(site="a", demand_level="peak", response="dynamic", compliance=0.5, period=180, min_gain=0.1, objective=9.0),
        dict(site="a", demand_level="peak", response="broadcast", compliance=1.0, period=120, min_gain=0.1, objective=10.5),
        dict(site="b", demand_level="peak", response="predictive", compliance=0.75, period=180, min_gain=0.1, objective=20.0),
        dict(site="b", demand_level="peak", response="none", compliance=None, period=None, min_gain=None, objective=15.0),
    ])
    plans = site_plans(df)
    assert plans[("a", "peak")].name == "dynamic" and plans[("a", "peak")].compliance == 0.5
    assert plans[("b", "peak")].name == "none"


def test_job_queue_limits(monkeypatch):
    """At most MAX_PARALLEL_JOBS run, the rest wait as queued, and a full queue answers 429."""
    import threading
    import time

    from fastapi import HTTPException

    from src.api import server

    gate = threading.Event()
    monkeypatch.setattr(server, "JOBS", {})
    monkeypatch.setattr(server, "MAX_QUEUED_JOBS", server.MAX_PARALLEL_JOBS + 1)
    try:
        ids = [server.submit_job({"job_id": f"t{i}"}, gate.wait) for i in range(server.MAX_PARALLEL_JOBS + 1)]
        with pytest.raises(HTTPException) as exc:
            server.submit_job({"job_id": "overflow"}, gate.wait)
        assert exc.value.status_code == 429
        time.sleep(0.2)
        status = [server.JOBS[i]["status"] for i in ids]
        assert status.count("running") == server.MAX_PARALLEL_JOBS and status.count("queued") == 1
    finally:
        gate.set()
