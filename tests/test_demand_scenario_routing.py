import networkx as nx
import numpy as np
import pytest

from src.data.demand import DemandSpec, departure_times, profile_multiplier
from src.simulation.routing import EdgeRouter
from src.simulation.scenario import Incident, Response, Scenario, ScenarioError
from tests.conftest import grid_scenario, requires_sumo


# ------------------------------------------------------------------ demand
def test_profile_mean_is_one():
    spec = DemandSpec(1000, 3600, 1, "peaked")
    t = np.linspace(0, 3600, 10001)
    assert np.trapezoid(profile_multiplier(spec, t), t) / 3600 == pytest.approx(1.0, abs=1e-3)


def test_departure_count_matches_rate():
    counts = [len(departure_times(DemandSpec(1200, 3600, s, "peaked"), np.random.default_rng(s)))
              for s in range(30)]
    assert np.mean(counts) == pytest.approx(1200, rel=0.03)      # Poisson mean
    assert np.std(counts) == pytest.approx(np.sqrt(1200), rel=0.4)


def test_demand_spec_validation():
    with pytest.raises(ValueError):
        DemandSpec(0, 3600, 1).validate()
    with pytest.raises(ValueError):
        DemandSpec(100, 3600, 1, "weekend").validate()


def test_demand_cache_repairs_partial_routes_with_concurrent_callers(tmp_path, monkeypatch):
    import time
    import xml.etree.ElementTree as ET
    from concurrent.futures import ThreadPoolExecutor

    from src.data import demand

    spec = DemandSpec(600, 600, 3, weather="light_rain")
    tag = demand.spec_tag(spec)
    routes = tmp_path / f"routes_{tag}.rou.xml"
    routes.write_text("<routes><vehicle", encoding="utf-8")
    (tmp_path / f"stats_{tag}.json").write_text('{"routed": 1}', encoding="utf-8")
    generated = []

    def make_trips(_net, _spec, path):
        generated.append(path)
        path.write_text('<routes><vehicle id="v"/></routes>', encoding="utf-8")
        time.sleep(.12)
        return {"total": 1}

    def route_trips(_net, trips, out, _seed):
        out.write_bytes(trips.read_bytes())
        return {"trips": 1, "routed": 1, "dropped": 0}

    monkeypatch.setattr(demand, "generate_trips_v2", make_trips)
    monkeypatch.setattr(demand, "route_trips", route_trips)

    def build(_):
        path, info = demand.build_demand(tmp_path / "net.xml", spec, tmp_path)
        assert ET.parse(path).getroot()[0].get("id") == "v"
        return path, info

    with ThreadPoolExecutor(max_workers=4) as workers:
        results = list(workers.map(build, range(4)))
    assert len(generated) == 1
    assert all(path == routes and info == results[0][1] for path, info in results)
    assert results[0][1]["generation"] == {"total": 1}


@requires_sumo
def test_trips_deterministic_and_routable(grid_cfg, tmp_path):
    import sumolib
    import xml.etree.ElementTree as ET

    from src.data.demand import generate_trips
    from src.data.network import network_graph

    net_path = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    a, b, c = tmp_path / "a.xml", tmp_path / "b.xml", tmp_path / "c.xml"
    spec = DemandSpec(500, 600, 7, min_trip_distance=100)
    generate_trips(net_path, spec, a)
    generate_trips(net_path, spec, b)
    generate_trips(net_path, DemandSpec(500, 600, 8, min_trip_distance=100), c)
    assert a.read_text() == b.read_text()            # same seed -> identical demand
    assert a.read_text() != c.read_text()            # different seed -> different demand
    router = EdgeRouter(network_graph(sumolib.net.readNet(str(net_path))))
    for trip in ET.parse(a).getroot().iter("trip"):
        assert router.shortest_path(trip.get("from"), trip.get("to")) is not None


@requires_sumo
def test_route_table_demand_keeps_observed_routes(grid_cfg, tmp_path):
    """Networks with real counts draw whole routes from their route table, and routing keeps them."""
    import csv
    import xml.etree.ElementTree as ET

    import sumolib

    from src.data.demand import build_demand
    from src.data.network import network_graph

    net_path = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    router = EdgeRouter(network_graph(sumolib.net.readNet(str(net_path))))
    edges = sorted(router.g.nodes)
    table = []
    for o, d in [(edges[0], edges[-1]), (edges[3], edges[-5]), (edges[7], edges[2])]:
        p = router.shortest_path(o, d)
        if p and len(p) >= 2:
            table.append(" ".join(p))
    assert table
    f = tmp_path / "routes.csv"
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["edges", "weight"])
        w.writerows([(r, 10.0 * (i + 1)) for i, r in enumerate(table)])
    spec = DemandSpec(600, 600, 3, od_file=str(f), od_sha="test")
    assert not spec.legacy() and DemandSpec(600, 600, 3).legacy()      # synthetic networks are unchanged
    routes, info = build_demand(net_path, spec, tmp_path / "out")
    got = [v.find("route").get("edges") for v in ET.parse(routes).getroot().iter("vehicle")]
    assert len(got) == info["generation"]["total"] > 50
    assert set(got) <= set(table)                                      # every route comes from the table


# ---------------------------------------------------------------- scenario
def test_scenario_key_ignores_name_and_irrelevant_response():
    a = grid_scenario(name="a")
    b = grid_scenario(name="b", response=Response("dynamic", 0.3))
    assert a.key() == b.key()                       # no incident -> response irrelevant
    inc = Incident(edges=("x",), start=60, end=300)
    assert a.with_(incident=inc).key() != a.with_(incident=inc, response=Response("dynamic")).key()


def test_scenario_roundtrip():
    sc = grid_scenario(incident=Incident(("e1", "e2"), 60, 300), response=Response("dynamic", 0.5, 120, 0.2))
    assert Scenario.from_dict(sc.to_dict()) == sc


@pytest.mark.parametrize("kw", [
    dict(vehicles_per_hour=0), dict(seed=-1), dict(demand_profile="random"), dict(max_duration=100),
    dict(incident=Incident(("a",), 100, 50)), dict(incident=Incident((), 100, 200)),
    dict(incident=Incident(("a",), 5000, None)), dict(response=Response("teleport")),
    dict(incident=Incident(("a",), 60, 120), response=Response("dynamic", compliance=1.5)),
    dict(signal_plan="../../etc"), dict(signal_plan="a/b"),
])
def test_invalid_scenarios_rejected(kw):
    with pytest.raises(ScenarioError):
        grid_scenario(**kw).validate()


def test_unknown_incident_edge_rejected():
    with pytest.raises(ScenarioError, match="unknown incident edges"):
        grid_scenario(incident=Incident(("nope",), 60, 120)).validate({"a", "b"})


# ----------------------------------------------------------------- routing
def _toy_router():
    #   a -> b -> d
    #   a -> c -> d ; c is slower
    g = nx.DiGraph()
    for e, tt in {"a": 10, "b": 10, "c": 30, "d": 10}.items():
        g.add_node(e, travel_time=tt)
    g.add_edges_from([("a", "b"), ("b", "d"), ("a", "c"), ("c", "d")])
    return EdgeRouter(g)


def test_router_shortest_and_closure():
    r = _toy_router()
    assert r.shortest_path("a", "d") == ["a", "b", "d"]
    r.set_closed({"b"})
    assert r.shortest_path("a", "d") == ["a", "c", "d"]
    assert r.path_cost(["a", "b", "d"]) == float("inf")
    r.set_closed({"b", "c"})
    assert r.shortest_path("a", "d") is None
    r.set_closed({"d"})
    assert r.shortest_path("a", "d") is None          # destination itself closed


def test_router_uses_measured_costs():
    r = _toy_router()
    r.update_costs({"b": 200.0}, alpha=1.0)           # b is congested
    assert r.shortest_path("a", "d", use_free_flow=False) == ["a", "c", "d"]
    assert r.shortest_path("a", "d", use_free_flow=True) == ["a", "b", "d"]
    r.update_costs({"b": 1.0}, alpha=1.0)             # never below free-flow time
    assert r.costs[r.index["b"]] == 10


def test_router_alternatives():
    r = _toy_router()
    alts = r.alternatives("a", "d", k=3)
    assert alts[0] == ["a", "b", "d"] and ["a", "c", "d"] in alts
