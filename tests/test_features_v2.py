"""Version-2 features: scenario fields, 24-hour demand, mixed traffic, weather,
disruptions, events, policies, max-pressure signals, emergency vehicle, split
response, emissions and points of interest."""
import json
import subprocess
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd
import pytest

from src.simulation.scenario import (DemandEvent, Emergency, Incident, Policy, Response, Scenario,
                                     ScenarioError)
from tests.conftest import grid_scenario, requires_sumo

LEGACY = dict(name="x", network_id="n", vehicles_per_hour=1000, seed=1)


# ---------------------------------------------------------------- scenario
def test_legacy_spec_has_no_v2_fields_and_key_is_stable():
    sc = Scenario(**LEGACY, incident=Incident(("b", "a"), 60, 120), response=Response("dynamic", 0.5))
    spec = sc.spec()
    assert set(spec) == {"network_id", "vehicles_per_hour", "seed", "demand_profile", "demand_level",
                         "demand_duration", "max_duration", "incident", "response", "signal_plan"}
    assert spec["incident"] == {"edges": ["a", "b"], "start": 60, "end": 120, "kind": "closure"}
    assert spec["response"] == {"name": "dynamic", "compliance": 0.5, "period": 120, "min_gain": 0.1}
    assert not sc.is_v2


@pytest.mark.parametrize("kw", [dict(vehicle_mix="india_mixed"), dict(weather="fog"), dict(clock_start=8.0),
                                dict(day_type="weekend"), dict(policy=Policy(odd_even=0.2)),
                                dict(events=(DemandEvent("p", 0, 60, 10),)),
                                dict(emergency=Emergency("a", "b", 10))])
def test_v2_fields_change_the_key(kw):
    a = Scenario(**LEGACY)
    b = a.with_(**kw)
    assert b.is_v2 and a.key() != b.key()


def test_round_trip_of_all_nested_fields():
    sc = Scenario(**LEGACY, demand_profile="diurnal", clock_start=7.5, day_type="weekend", vehicle_mix="india_mixed",
                  weather="heavy_rain", incident=Incident(("a",), 10, 50, "lane_closure", lanes=1, speed=5.0),
                  response=Response("split", split=(0.6, 0.2)),
                  extra_incidents=(Incident((), 5, 30, "signal_failure", tls=("t1",)),),
                  events=(DemandEvent("category:school", 0, 100, 20, "both", "feeder"),),
                  policy=Policy(0.2, 0.1, (8.0, 20.0)), emergency=Emergency("a", "b", 30, True))
    back = Scenario.from_dict(json.loads(json.dumps(sc.to_dict())))
    assert back == sc and back.key() == sc.key()


@pytest.mark.parametrize("kw", [
    dict(demand_profile="diurnal"),                                   # no clock
    dict(clock_start=24.0), dict(vehicle_mix="martian"), dict(weather="snow"), dict(day_type="holiday"),
    dict(incident=Incident(("a",), 10, 50, "lane_closure", lanes=0)),
    dict(incident=Incident(("a",), 10, 50, "slowdown")),
    dict(incident=Incident((), 10, 50, "signal_failure")),
    dict(incident=Incident(("a",), 10, 50), response=Response("split", split=(0.8, 0.4))),
    dict(response=Response("split", split=(0.5,))),                   # split without a closure
    dict(events=(DemandEvent("p", 100, 50, 10),)), dict(events=(DemandEvent("p", 0, 50, 10, "sideways"),)),
    dict(policy=Policy(odd_even=0.6, bus_shift=0.5)), dict(policy=Policy(truck_ban=(8.0, 20.0))),
    dict(emergency=Emergency("a", "a", 10)), dict(demand_duration=25 * 3600, max_duration=26 * 3600)])
def test_invalid_v2_scenarios_are_rejected(kw):
    with pytest.raises(ScenarioError):
        Scenario(**LEGACY, **kw).validate()


def test_24h_scenario_is_valid_and_clock_labels():
    sc = Scenario(**{**LEGACY, "demand_profile": "diurnal", "clock_start": 23.5, "demand_duration": 86400,
                     "max_duration": 86400 + 3600})
    sc.validate()
    assert sc.clock_label(0) == "23:30" and sc.clock_label(3600) == "00:30"
    assert Scenario(**LEGACY).clock_label(600) == "10 min"


# ------------------------------------------------------------------ demand
def test_diurnal_multiplier_hits_hour_midpoints_and_wraps():
    from src.data.demand import diurnal_multiplier

    curve = list(np.linspace(0.1, 1.0, 24))
    t = np.array([0.5, 9.5, 23.5]) * 3600
    assert np.allclose(diurnal_multiplier(curve, 0.0, t), [curve[0], curve[9], curve[23]])
    # 23:30 + 1 h = 00:30 (wraps around midnight)
    assert np.isclose(diurnal_multiplier(curve, 23.5, np.array([3600.0]))[0], curve[0])


def test_mix_shares_and_vtype_weather():
    from src.config import load_config
    from src.simulation.vtypes import WEATHER, mix_shares, vtype_attrs

    raw = load_config().raw
    s = mix_shares(raw, "india_mixed")
    assert abs(sum(s.values()) - 1) < 1e-9 and s["two_wheeler"] > s["car"] > 0
    assert mix_shares(raw, "car_only") == {"car": 1.0}
    clear, rain = vtype_attrs("car"), vtype_attrs("car", "heavy_rain")
    assert "speedFactor" not in clear and float(rain["speedFactor"]) == pytest.approx(1 - WEATHER["heavy_rain"].speed_reduction)
    assert float(rain["tau"]) > 1.0


def test_weather_calibration_matches_published_capacity_reductions():
    from src.simulation.vtypes import WEATHER, calibration_path

    cal = json.loads(calibration_path().read_text(encoding="utf-8"))["presets"]
    for wid, w in WEATHER.items():
        if wid != "clear":
            assert abs(cal[wid]["capacity_reduction_achieved"] - w.capacity_reduction) < 0.015


# -------------------------------------------------------------- controllers
def test_yellow_transition_states():
    from src.simulation.controllers import yellow_between

    assert yellow_between("GGrr", "rrGG") == "yyrr"
    assert yellow_between("GgrG", "GrGr") == "Gyry"


# --------------------------------------------------------------------- POIs
def test_poi_classification_and_heights():
    from src.data.pois import _kind, estimated_height, resolve_poi_edges

    assert _kind({"name": "India Expo Mart", "shop": "retail"}) == "expo"
    assert _kind({"name": "India Expo Mart Road", "highway": "primary"}) is None
    assert _kind({"name": "Kailash Hospital", "amenity": "hospital"}) == "hospital"
    assert _kind({"name": "Pari Chowk", "railway": "station"}) == "metro"
    assert estimated_height({"building:levels": "4"}, 300) == (pytest.approx(12.8), False)
    assert estimated_height({"building": "yes"}, 100)[1] is True
    pois = [{"id": "a", "kind": "school", "edges": ["e1"]}, {"id": "b", "kind": "college", "edges": ["e2"]}]
    assert resolve_poi_edges(pois, "category:school,college") == [["e1"], ["e2"]]
    with pytest.raises(ValueError):
        resolve_poi_edges(pois, "category:hospital")


def test_spanish_place_names():
    from src.data.pois import _kind

    es = ("centro comercial", "mall")
    assert _kind({"name": "Plaza de Castilla", "railway": "station"}, es) == "metro"
    assert _kind({"name": "Plaza Mayor", "tourism": "attraction"}, es) is None    # a square, not a mall
    assert _kind({"name": "Centro Comercial ABC Serrano"}, es) == "mall"
    assert _kind({"name": "Gaur City Plaza"}) == "mall"                            # default words unchanged


def test_buildings_from_relations_parts_and_local_levels(tmp_path):
    from src.data.pois import extract_buildings, local_levels

    def square(i, x, y, d=0.0003):
        return [(f"{i}1", x, y), (f"{i}2", x + d, y), (f"{i}3", x + d, y + d), (f"{i}4", x, y + d)]

    nodes, ways, rels = [], [], []
    a = square(1, 0.0, 0.0)                               # outline with a 9-level part inside
    b = square(2, 0.001, 0.0)                             # multipolygon split into two open ways
    p = square(3, 0.0001, 0.0001, 0.0001)
    for sq in (a, b, p):
        nodes += sq
    def ref(sq, idx):
        return "".join(f'<nd ref="{sq[i][0]}"/>' for i in idx)

    ways.append(f'<way id="10">{ref(a, [0, 1, 2, 3, 0])}<tag k="building" v="yes"/></way>')
    ways.append(f'<way id="11">{ref(b, [0, 1, 2])}</way><way id="12">{ref(b, [2, 3, 0])}</way>')
    ways.append(f'<way id="13">{ref(p, [0, 1, 2, 3, 0])}<tag k="building:part" v="yes"/>'
                '<tag k="building:levels" v="9"/></way>')
    rels.append('<relation id="20"><member type="way" ref="11" role="outer"/>'
                '<member type="way" ref="12" role="outer"/><tag k="type" v="multipolygon"/>'
                '<tag k="building" v="apartments"/></relation>')
    xml = ('<?xml version="1.0"?><osm>' + "".join(f'<node id="{i}" lon="{x}" lat="{y}"/>' for i, x, y in nodes)
           + "".join(ways) + "".join(rels) + "</osm>")
    (tmp_path / "x.osm").write_text(xml, encoding="utf-8")
    fc = extract_buildings(tmp_path / "x.osm", (-1, -1, 1, 1))
    hs = sorted((f["properties"]["kind"], f["properties"]["h"], f["properties"]["est"]) for f in fc["features"])
    assert hs[0][0] == "apartments" and hs[0][2] is True                       # the relation became a building
    assert hs[1] == ("yes", pytest.approx(28.8), False)                        # height of the part inside
    assert local_levels([(100.0, 6.0)] * 50) is None                           # too few tagged buildings
    lv = local_levels([(100.0, 6.0)] * 60 + [(1000.0, 8.0)] * 45)
    assert lv[0] == 6.0 and lv[1] is None and lv[2] == 8.0


def test_event_presets_follow_the_city():
    from src.api.features import _event_presets

    pois = [{"id": "m1", "kind": "metro"}, {"id": "m2", "kind": "metro"}, {"id": "h", "kind": "hospital"}]
    india, spain = _event_presets(pois), _event_presets(pois, india=False)
    assert "Aqua Line" in india[0]["label"] and india[0]["events"][0]["mix"] == "feeder"
    assert "Aqua Line" not in spain[0]["label"] and spain[0]["events"][0]["mix"] == "default"
    assert "2 stations" in spain[0]["desc"] and "1 hospitals" in spain[1]["desc"]


# --------------------------------------------------------- simulations (grid)
pytestmark_sim = requires_sumo


def _grid_edges(cfg):
    import sumolib

    net = sumolib.net.readNet(str(cfg.network_dir("grid_demo") / "network.net.xml"), withPrograms=True)
    return net


@requires_sumo
def test_emission_device_does_not_change_dynamics(grid_cfg, tmp_path):
    from src.data.demand import DemandSpec, build_demand
    from src.simulation.sumo_env import find_sumo

    net = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    routes, _ = build_demand(net, DemandSpec(800, 600, 9), tmp_path)
    out = {}
    for tag, extra in (("plain", []), ("emis", ["--device.emissions.probability", "1"])):
        f = tmp_path / f"ti_{tag}.xml"
        subprocess.run([str(find_sumo().binary("sumo")), "-n", str(net), "-r", str(routes), "--seed", "9",
                        "--tripinfo-output", str(f), "--no-step-log", "--no-warnings", *extra], check=True,
                       capture_output=True)
        out[tag] = {e.get("id"): (e.get("arrival"), e.get("timeLoss")) for e in ET.parse(f).getroot().iter("tripinfo")}
    assert out["plain"] == out["emis"] and len(out["plain"]) > 50


@requires_sumo
def test_mixed_traffic_diurnal_run(grid_cfg):
    from src.simulation.runner import run_scenario

    sc = grid_scenario(seed=11, vehicles_per_hour=900, demand_profile="diurnal", clock_start=8.0,
                       vehicle_mix="india_mixed")
    r = run_scenario(grid_cfg, sc, record_trajectories=True)
    assert r.status == "ok", r.error
    m = r.metrics
    assert m["demand_two_wheeler"] > 0 and m["demand_car"] > 0
    assert m["co2_kg"] > 0 and m["trips_completed"] + m["trips_unfinished"] + m["stranded_trips"] == m["vehicles_loaded"]
    trips = pd.read_parquet(r.output_dir / "trips.parquet")
    assert {"two_wheeler", "car"} <= set(trips["vtype"])
    ids = pd.read_parquet(r.output_dir / "vehicle_ids.parquet")
    assert ids["vtype"].nunique() >= 3
    assert (r.output_dir / "edge_counts.parquet").exists()
    assert "co2_g" in pd.read_parquet(r.output_dir / "edge_states.parquet")


@requires_sumo
def test_diurnal_curve_controls_volume(grid_cfg):
    """Night (02:00) produces far fewer trips than the morning peak (09:00) for the same rate."""
    from src.data.demand import generate_trips_v2
    from src.simulation.runner import demand_spec

    net = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    counts = {}
    for h in (2.0, 9.0):
        sc = grid_scenario(seed=2, vehicles_per_hour=2000, demand_profile="diurnal", clock_start=h)
        counts[h] = generate_trips_v2(net, demand_spec(grid_cfg, sc), grid_cfg.paths.synthetic_dir / f"t{h}.xml")["total"]
    assert counts[2.0] < 0.2 * counts[9.0]


@requires_sumo
def test_weather_slows_traffic(grid_cfg):
    from src.simulation.runner import run_scenario

    base = grid_scenario(seed=12, vehicles_per_hour=900)
    a = run_scenario(grid_cfg, base)
    b = run_scenario(grid_cfg, base.with_(weather="heavy_rain"))
    assert a.run_id != b.run_id
    assert b.metrics["mean_travel_time_s"] > a.metrics["mean_travel_time_s"]


@requires_sumo
def test_disruption_kinds(grid_cfg):
    from tests.test_simulation import central_edge

    from src.simulation.runner import run_scenario

    edge = central_edge(grid_cfg)
    tls = _grid_edges(grid_cfg).getTrafficLights()
    extra = (Incident((edge,), 60, 400, "slowdown", speed=2.0),)
    if tls:
        extra += (Incident((), 60, 300, "signal_failure", tls=(tls[0].getID(),)),)
    sc = grid_scenario(seed=13, vehicles_per_hour=800, incident=Incident((edge,), 100, 500, "lane_closure", lanes=1),
                       response=Response("dynamic", 0.5, 60, 0.1), extra_incidents=extra)
    r = run_scenario(grid_cfg, sc)
    assert r.status == "ok", r.error
    ev = [e["event"] for e in json.loads((r.output_dir / "events.json").read_text())]
    for name in ("lane_closure_start", "lane_closure_end", "slowdown_start", "slowdown_end"):
        assert name in ev
    if tls:
        assert "signal_failure_start" in ev and "signal_failure_end" in ev


@requires_sumo
def test_max_pressure_controller_switches_and_completes(grid_cfg):
    from src.simulation.runner import list_signal_plans, run_scenario

    assert "max_pressure" in list_signal_plans(grid_cfg, "grid_demo")
    if not _grid_edges(grid_cfg).getTrafficLights():
        pytest.skip("grid has no signals")
    r = run_scenario(grid_cfg, grid_scenario(seed=14, vehicles_per_hour=800, signal_plan="max_pressure"))
    assert r.status == "ok", r.error
    assert r.metrics["max_pressure_switches"] > 0 and r.metrics["completion_rate"] > 0.9


@requires_sumo
def test_emergency_vehicle_with_and_without_preemption(grid_cfg):
    from src.simulation.runner import run_scenario

    net = _grid_edges(grid_cfg)
    edges = sorted(e.getID() for e in net.getEdges() if e.getFunction() == "")
    em = Emergency(edges[0], edges[-1], 120, False)
    a = run_scenario(grid_cfg, grid_scenario(seed=15, vehicles_per_hour=800, emergency=em))
    b = run_scenario(grid_cfg, grid_scenario(seed=15, vehicles_per_hour=800,
                                             emergency=Emergency(em.origin, em.destination, 120, True)))
    for r in (a, b):
        assert r.status == "ok", r.error
        assert r.metrics["ambulance_arrived"] and r.metrics["ambulance_travel_time_s"] > 0
    # the ambulance is not counted as a demand trip
    assert a.metrics["vehicles_loaded"] == run_scenario(grid_cfg, grid_scenario(seed=15, vehicles_per_hour=800)).metrics["vehicles_loaded"]
    assert b.metrics["ambulance_preemptions"] >= a.metrics["ambulance_preemptions"] == 0


@requires_sumo
def test_split_response_uses_detours(grid_cfg):
    from tests.test_simulation import central_edge

    from src.simulation.runner import run_scenario

    edge = central_edge(grid_cfg)
    sc = grid_scenario(seed=16, vehicles_per_hour=900, demand_duration=900, max_duration=1500,
                       incident=Incident((edge,), 120, 600), response=Response("split", split=(1.0,)))
    r = run_scenario(grid_cfg, sc)
    assert r.status == "ok", r.error
    start = [e for e in json.loads((r.output_dir / "events.json").read_text()) if e["event"] == "closure_start"][0]
    assert start["detours"] and r.metrics["reroutes"] > 0


@requires_sumo
def test_events_and_policies_change_demand(grid_cfg):
    from src.data.demand import generate_trips_v2
    from src.simulation.runner import demand_spec

    net_dir = grid_cfg.network_dir("grid_demo")
    import sumolib

    net = sumolib.net.readNet(str(net_dir / "network.net.xml"))
    e = sorted(x.getID() for x in net.getEdges() if x.getFunction() == "")[len(net.getEdges()) // 3]
    (net_dir / "pois.json").write_text(json.dumps({"pois": [{"id": "expo_test", "name": "Test venue", "kind": "expo",
                                                              "lon": 0, "lat": 0, "edges": [e]}]}))
    try:
        base = grid_scenario(seed=17, vehicles_per_hour=1200, vehicle_mix="india_mixed", clock_start=8.0)
        ev = base.with_(events=(DemandEvent("expo_test", 0, 300, 50, "to"),))
        pol = base.with_(policy=Policy(odd_even=0.5, truck_ban=(8.0, 8.1)))
        out = grid_cfg.paths.synthetic_dir
        g0 = generate_trips_v2(net_dir / "network.net.xml", demand_spec(grid_cfg, base), out / "a.xml")
        g1 = generate_trips_v2(net_dir / "network.net.xml", demand_spec(grid_cfg, ev), out / "b.xml")
        g2 = generate_trips_v2(net_dir / "network.net.xml", demand_spec(grid_cfg, pol), out / "c.xml")
        assert g1["event_trips"] == 50 and g1["total"] == g0["total"] + 50
        assert g2["odd_even_removed"] > 0 and g2["total"] < g0["total"]
        assert g2["truck_delayed"] + g2["truck_dropped"] > 0
        to_expo = [t for t in ET.parse(out / "b.xml").getroot().iter("trip") if t.get("to") == e]
        assert len(to_expo) >= 50
    finally:
        (net_dir / "pois.json").unlink()


def test_supervised_target_window_at_horizon():
    """window=w averages the last w intervals before the horizon; window=None keeps the E1 target."""
    import numpy as np

    from src.features.build import _window_mean

    veh = np.ones((40, 2))
    rel = np.tile(np.arange(40, dtype=float)[:, None], (1, 2))
    ti, h, w = 10, 15, 5
    full = _window_mean(rel * veh, veh, ti + 1, ti + 1 + h)
    last = _window_mean(rel * veh, veh, ti + 1 + h - w, ti + 1 + h)
    assert np.allclose(full, np.mean(np.arange(11, 26)))
    assert np.allclose(last, np.mean(np.arange(21, 26)))


def test_edge_state_aggregator_records_nox():
    import numpy as np

    from src.simulation.runner import EdgeStateAggregator

    agg = EdgeStateAggregator(["a", "b"], np.array([100.0, 200.0]), np.ones(2), np.full(2, 13.9), interval=60)
    one = np.ones(2)
    agg.add(one, one * 0, one * 10, co2=np.array([1000.0, 0.0]), nox=np.array([5.0, 0.0]))
    agg.flush(60.0, np.zeros(2, dtype=bool))
    f = agg.frame()
    assert {"co2_g", "nox_mg"} <= set(f.columns)
    assert f["nox_mg"].tolist() == [300.0, 0.0]          # 5 mg/s x 60 s
