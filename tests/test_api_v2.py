"""Version-2 web API (FastAPI TestClient): configuration, places, analysis tools, report,
calibration and input validation. Read-only; no simulation is started."""
import numpy as np
import pytest

from tests.conftest import ROOT

pytest.importorskip("fastapi")
STUDY_NET = ROOT / "networks" / "greater_noida" / "network.net.xml"
pytestmark = pytest.mark.skipif(not STUDY_NET.exists(), reason="study network not built")
SITE_EDGE = "63223299#0"


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from src.api.server import app

    return TestClient(app)


def _run(client, q=None, animated=False):
    params = {"limit": 50, "only_animated": animated, "network_id": "greater_noida"}
    if q:
        params["q"] = q
    runs = client.get("/api/runs", params=params).json()["runs"]
    if not runs:
        pytest.skip("no matching stored run")
    return runs[0]


def test_v2_config(client):
    c = client.get("/api/v2/config").json()
    assert {p["id"] for p in c["traffic_day"]["packages"]} >= {"morning_rush", "evening_peak", "full_day"}
    assert len(c["traffic_day"]["weekday"]) == 24 and c["traffic_day"]["peak_vph"]["india_mixed"] > 0
    assert abs(sum(c["mixes"]["india_mixed"].values()) - 1) < 1e-9
    assert {w["id"] for w in c["weather"]} == {"clear", "light_rain", "heavy_rain", "fog"}
    assert all(w["source"] for w in c["weather"])
    assert {d["id"] for d in c["disruptions"]} >= {"closure", "lane_closure", "accident", "waterlogging", "vip", "signal_failure"}
    assert "max_pressure" in c["signal_plans"]
    assert any(e["id"] == "expo" for e in c["event_presets"])
    assert c["assumptions"]


def test_places_and_buildings(client):
    pois = client.get("/api/networks/greater_noida/pois").json()["pois"]
    assert any(p["kind"] == "hospital" for p in pois) and any(p["kind"] == "metro" for p in pois)
    assert all(p["edges"] for p in pois)
    b = client.get("/api/networks/greater_noida/buildings").json()
    assert b["features"] and {"h", "est"} <= set(b["features"][0]["properties"])


def test_detour_advisor(client):
    d = client.get("/api/analysis/detours", params={"edge": SITE_EDGE}).json()
    assert d["routes"] and SITE_EDGE not in d["routes"][0]["edges"]
    assert d["routes"][0]["length_m"] >= d["original_m"]
    if d["reference_run"]:
        assert d["routes"][0]["load"] in ("light", "moderate", "heavy")
    assert client.get("/api/analysis/detours", params={"edge": "nope"}).status_code == 404


def test_run_list_tags_and_trajectory_types(client):
    r = _run(client, animated=True)
    assert {"vehicle_mix", "weather", "kinds", "group"} <= set(r)
    raw = client.get(f"/api/runs/{r['run_id']}/trajectories").content
    n_veh, n_pts = np.frombuffer(raw[:8], "<i4")
    base = 8 + 4 * (n_veh + 1) + 16 * n_pts
    assert len(raw) == base + n_veh                       # one vehicle-type byte per vehicle
    types = np.frombuffer(raw[base:], np.uint8)
    assert types.max() <= 5
    win = client.get(f"/api/runs/{r['run_id']}/trajectories", params={"t0": 600, "t1": 900}).content
    w_pts = np.frombuffer(win[4:8], "<i4")[0]
    assert 0 < w_pts < n_pts
    o = 8 + 4 * (np.frombuffer(win[:4], "<i4")[0] + 1)
    t = np.frombuffer(win[o:o + 4 * w_pts], "<f4")
    assert t.min() >= 600 and t.max() <= 900


def test_baseline_modes(client):
    r = _run(client)
    for mode in ("normal", "clear_weather", "no_events", "no_policy", "car_only"):
        b = client.get(f"/api/runs/{r['run_id']}/baseline", params={"mode": mode}).json()
        assert "run_id" in b
    assert client.get(f"/api/runs/{r['run_id']}/baseline", params={"mode": "bogus"}).status_code == 400


def test_ai_report_and_map(client):
    r = _run(client, q="Showcase peak closure")
    rep = client.get(f"/api/report/{r['run_id']}").json()
    assert rep["scenario_text"] and rep["metrics"] and rep["assumptions"]
    assert any("closed" in s.lower() for s in rep["scenario_text"])
    png = client.get(f"/api/report/{r['run_id']}/map.png")
    assert png.status_code == 200 and png.content[:4] == b"\x89PNG"


def test_departure_advisor(client):
    r = _run(client)
    d = client.get("/api/analysis/departure", params={"run_id": r["run_id"], "origin": "1224011864",
                                                      "destination": "-87159138#3", "step_min": 15})
    if d.status_code == 404:
        pytest.skip("no route in this run")
    d = d.json()
    assert d["rows"] and d["best"]["travel_time_s"] <= d["worst"]["travel_time_s"]
    assert d["path"][0] == "1224011864" and d["path"][-1] == "-87159138#3"
    assert d["free_flow_s"] <= d["best"]["travel_time_s"] + 1e-6


def test_geh_statistic_and_calibration_validation(client):
    from src.api.features import geh

    assert geh(100, 100) == 0
    assert float(geh(150, 100)) == pytest.approx(np.sqrt(2 * 50 ** 2 / 250))
    assert client.get("/api/calibration/template").text.strip().endswith("edge,begin_s,end_s,count")
    r = _run(client)
    bad = client.post("/api/calibration/geh", json={"run_id": r["run_id"], "csv_text": "a,b\n1,2\n"})
    assert bad.status_code == 422


def test_calibration_preserves_edge_ids_and_rejects_bad_intervals(client, monkeypatch, tmp_path):
    import pandas as pd

    from src.api import server

    monkeypatch.setattr(server, "run_folder", lambda _run_id: tmp_path)
    pd.DataFrame({"edge": [SITE_EDGE], "begin": [0], "end": [900], "entered": [50]}).to_parquet(
        tmp_path / "edge_counts.parquet", index=False,
    )
    header = "# Use the complete SUMO edge ID\nedge,begin_s,end_s,count\n"
    data = {"run_id": "demo", "csv_text": header + f"{SITE_EDGE},0,900,50\n"}
    good = client.post("/api/calibration/geh", json=data)
    assert good.status_code == 200
    [row] = good.json()["rows"]
    assert (row["edge"], row["observed_vph"], row["simulated_vph"], row["geh"]) == (SITE_EDGE, 200, 200, 0)
    for fields in ("bad,900,50", "0,900,nan", "900,0,50", "0,900,-10"):
        bad_row = {**data, "csv_text": header + f"{SITE_EDGE},{fields}\n"}
        bad = client.post("/api/calibration/geh", json=bad_row)
        assert bad.status_code == 422
        assert "CSV row 2" in bad.json()["detail"]


def test_v2_scenario_validation(client):
    bad = [
        {"package": "no_such_package"},
        {"level": "peak", "disruptions": [{"kind": "meteor", "edges": [SITE_EDGE]}]},
        {"level": "peak", "disruptions": [{"kind": "signal_failure", "tls": ["nope"]}]},
        {"level": "peak", "disruptions": [{"kind": "lane_closure", "edges": ["nope"]}]},
        {"level": "peak", "weather": "snow"},
        {"level": "peak", "vehicle_mix": "rockets"},
        {"level": "peak", "response": "split", "split": [0.5], "disruptions": [{"kind": "accident", "edges": [SITE_EDGE]}]},
        {"level": "peak", "emergency": {"origin": SITE_EDGE, "destination": SITE_EDGE}},
        {"level": "peak", "policy": {"odd_even": 0.95}},
        {"level": "peak", "baseline_mode": "bogus"},
    ]
    for body in bad:
        assert client.post("/api/runs", json=body).status_code == 422, body


def test_analysis_input_validation(client):
    assert client.post("/api/analysis/workzone", json={"edges": ["nope"]}).status_code == 422
    assert client.post("/api/analysis/workzone", json={"edges": [SITE_EDGE], "hours": 30}).status_code == 422
    assert client.post("/api/control/incident", json={"disruption": {"kind": "meteor", "edges": [SITE_EDGE]}}).status_code == 422
    assert client.post("/api/networks/build", json={"name": "x", "bbox": [77.0, 28.0, 77.5, 28.5]}).status_code == 422
    assert client.post("/api/networks/build", json={"name": "x", "bbox": [1, 2]}).status_code == 422


def test_playbook_endpoint(client):
    p = client.get("/api/control/playbook").json()
    assert "rows" in p


def test_forecast_horizons(client):
    run = _run(client, q="Showcase peak baseline")
    assert client.get("/api/ml/forecast", params={"run_id": run["run_id"], "t": 1200, "horizon": 7}).status_code == 400
    for h in (5, 15, 30):
        r = client.get("/api/ml/forecast", params={"run_id": run["run_id"], "t": 1200, "horizon": h})
        if r.status_code == 404:
            continue                                  # that horizon's model is not trained here
        d = r.json()
        assert d["horizon_min"] == h and len(d["pred"]) == len(d["actual"]) == len(d["edges"]) > 0
        assert h in d["available_horizons"] and d["actual_complete"] is True


def test_rank_puts_options_that_abandon_more_trips_last():
    import pandas as pd

    from src.api.features import _rank

    rows = []
    for s in (1, 2):
        rows += [{"option": "nothing", "seed": s, "run_id": f"a{s}", "delay": 60.0, "travel_time": 1, "stranded": 140,
                  "teleports": 0, "co2_kg": None},
                 {"option": "broadcast", "seed": s, "run_id": f"b{s}", "delay": 140.0, "travel_time": 1, "stranded": 14,
                  "teleports": 0, "co2_kg": None},
                 {"option": "reference", "seed": s, "run_id": f"r{s}", "delay": 50.0, "travel_time": 1, "stranded": 0,
                  "teleports": 0, "co2_kg": None}]
    ranking = _rank(pd.DataFrame(rows), "nothing", ignore=("reference",))
    order = [r["option"] for r in ranking]
    assert order.index("broadcast") < order.index("nothing")
    assert next(r for r in ranking if r["option"] == "nothing")["strands_more"]
    assert not next(r for r in ranking if r["option"] == "reference")["strands_more"]


def test_detours_suggest_diversion_boards(client):
    d = client.get("/api/analysis/detours", params={"edge": SITE_EDGE, "k": 3}).json()
    edges = {e["id"] for e in client.get("/api/networks/greater_noida/geometry").json()["edges"]}
    best = d["routes"][0]
    assert best["diversion_edge"] in best["edges"] and best["diversion_edge"] in edges
    assert best["rejoin_edge"] in best["edges"] and best["board_text"]
    # the board sits where the detour leaves the normal route: the closed road is not on the detour
    assert SITE_EDGE not in best["edges"]


def test_ml_follows_the_city(client):
    """Forecasting models are trained per city; the ML options appear only where a model exists."""
    from src.api.server import CFG

    for nid in ("greater_noida", "madrid_core"):
        if not CFG.network_dir(nid).exists():
            continue
        has = (CFG.models_dir_for(nid) / "congestion_model.joblib").exists()
        assert client.get("/api/ml/report", params={"network_id": nid}).status_code == (200 if has else 404)
        v2 = client.get("/api/v2/config", params={"network_id": nid}).json()
        assert next(r for r in v2["responses"] if r["id"] == "predictive")["disabled"] is (not has)
    assert client.get("/api/ml/report", params={"network_id": "no_such_city"}).status_code == 404


def test_detour_dead_end_is_explained(client):
    """A road fed only from the edge of the modelled area has no detour inside the twin; the API says why
    instead of reporting a 0 km normal path."""
    from src.api.server import CFG

    if not CFG.network_dir("madrid_core").exists():
        pytest.skip("Madrid network not built")
    d = client.get("/api/analysis/detours", params={"edge": "4297189", "network_id": "madrid_core"}).json()
    assert d["routes"] == [] and d["original_m"] is None
    assert "edge of the modelled area" in d["no_route_reason"]
    d = client.get("/api/analysis/detours", params={"edge": SITE_EDGE}).json()
    assert d["routes"] and d["no_route_reason"] is None
