"""City registry and measured-traffic API (Madrid open data).

Read-only. The Madrid tests need the local counts parquet (gitignored, built from the
Ayuntamiento de Madrid monthly files) and are skipped when it is missing.
"""
import pytest

from tests.conftest import ROOT

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
COUNTS = ROOT / "data" / "processed" / "madrid_core_counts.parquet"
MADRID_NET = ROOT / "networks" / "madrid_core" / "network.net.xml"


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from src.api.server import app

    return TestClient(app)


def test_cities_registry(client):
    cities = {c["id"]: c for c in client.get("/api/cities").json()["cities"]}
    assert "greater_noida" in cities
    gn = cities["greater_noida"]
    assert gn["kind"] == "demo" and gn["has_real_data"] is False
    assert gn["simulation_ready"] == (gn["runs"] > 0)
    if "madrid_core" in cities:
        assert cities["madrid_core"]["kind"] == "real"


def test_config_follows_the_city(client):
    gn = client.get("/api/config").json()
    assert gn["network_id"] == "greater_noida" and gn["demand_source"] == "synthetic"
    assert {lv["id"] for lv in gn["levels"]} == {"low", "medium", "peak"}
    assert client.get("/api/config?network_id=no_such_city").status_code == 404
    obs = ROOT / "networks" / "madrid_core" / "observed_demand.json"
    if not obs.exists():
        pytest.skip("Madrid demand files not built (scripts/madrid_demand.py)")
    m = client.get("/api/config?network_id=madrid_core").json()
    assert m["demand_source"] == "observed"
    assert not {s["edge"] for s in m["sites"]} & {s["edge"] for s in gn["sites"]}      # own sites or none
    v2 = client.get("/api/v2/config?network_id=madrid_core").json()
    assert len(v2["traffic_day"]["weekday"]) == 24 and max(v2["traffic_day"]["weekday"]) == 1.0
    assert any("real detector counts" in a for a in v2["assumptions"])
    city = {c["id"]: c for c in client.get("/api/cities").json()["cities"]}["madrid_core"]
    assert city["demand"] == "observed" and city["calibration"]["target_share"] == 0.85


def test_demo_city_has_no_observed_data(client):
    assert client.get("/api/networks/greater_noida/observed/days").status_code == 404
    assert client.get("/api/networks/no_such_city/observed/days").status_code == 404


@pytest.mark.skipif(not (COUNTS.exists() and MADRID_NET.exists()), reason="Madrid counts not built")
def test_madrid_detectors_and_days(client):
    d = client.get("/api/networks/madrid_core/detectors").json()
    assert d["total"] >= d["matched"] > 0.9 * d["total"]
    one = d["detectors"][0]
    assert {"id", "lon", "lat", "edge", "completeness", "weekday_peak_vph", "has_speed"} <= set(one)
    assert all(x["completeness"] is None or 0 <= x["completeness"] <= 1 for x in d["detectors"])
    days = client.get("/api/networks/madrid_core/observed/days").json()["days"]
    assert len(days) > 100 and days[0]["date"] < days[-1]["date"]


@pytest.mark.skipif(not (COUNTS.exists() and MADRID_NET.exists()), reason="Madrid counts not built")
def test_madrid_observed_day_shapes(client):
    day = client.get("/api/networks/madrid_core/observed/days").json()["days"][-1]["date"]
    o = client.get(f"/api/networks/madrid_core/observed?date={day}").json()
    n = len(o["detectors"])
    assert n > 0 and len(o["count"]) == len(o["occupancy"]) == len(o["speed"]) == len(o["total_by_slot"]) == 96
    assert all(len(row) == n for row in o["count"])
    # total per slot equals the sum of valid detector counts
    s = sum(v for v in o["count"][34] if v is not None)
    assert abs((o["total_by_slot"][34] or 0) - s) <= 1
    assert client.get("/api/networks/madrid_core/observed?date=1999-01-01").status_code == 404


@pytest.mark.skipif(not (COUNTS.exists() and MADRID_NET.exists()), reason="Madrid counts not built")
def test_madrid_profile_weekday_peak_above_weekend(client):
    p = client.get("/api/networks/madrid_core/observed/profile").json()
    assert len(p["weekday"]) == len(p["weekend"]) == 96
    assert p["weekday"][34] > p["weekend"][34]          # 08:30: commuter peak on weekdays


def test_observed_cache_refreshes_when_counts_are_replaced(client, monkeypatch, tmp_path):
    import os

    import pandas as pd

    from src.api import realdata

    path = tmp_path / "counts.parquet"
    monkeypatch.setattr(realdata, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(realdata, "cities", lambda: [{"id": "test_city", "counts": path.name}])
    day_url = "/api/networks/test_city/observed"
    days_url = f"{day_url}/days"

    for count in (17, 43):
        pending = tmp_path / "counts-new.parquet"
        pd.DataFrame({"id": [5], "fecha": pd.to_datetime(["2026-09-30 08:30"]),
                      "count": [count], "ocupacion": [10], "vmed": [0], "valid": [True]}).to_parquet(pending)
        if path.exists():
            old_mtime = path.stat().st_mtime_ns
            os.utime(pending, ns=(old_mtime + 1_000_000, old_mtime + 1_000_000))
        pending.replace(path)
        assert client.get(days_url).json()["days"][0]["vehicles"] == count
        payload = client.get(day_url, params={"date": "2026-09-30"}).json()
        assert payload["count"][34] == [count]
        assert payload["speed"][34] == [None]
