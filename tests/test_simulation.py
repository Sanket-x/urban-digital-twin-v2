"""Simulation start-up, completion, incidents, caching and failure handling."""
import json

import networkx as nx
import pandas as pd
import pytest

from src.simulation.scenario import Incident, Response, ScenarioError
from tests.conftest import grid_scenario, requires_sumo

pytestmark = requires_sumo


def central_edge(cfg):
    import sumolib

    from src.data.network import network_graph

    g = network_graph(sumolib.net.readNet(str(cfg.network_dir("grid_demo") / "network.net.xml")))
    bc = nx.betweenness_centrality(g)
    return max(bc, key=bc.get)


def test_baseline_runs_and_writes_outputs(grid_cfg):
    from src.simulation.runner import run_scenario

    r = run_scenario(grid_cfg, grid_scenario(seed=3))
    assert r.status == "ok", r.error
    m = r.metrics
    assert m["vehicles_loaded"] > 50
    assert m["trips_completed"] + m["trips_unfinished"] + m["stranded_trips"] == m["vehicles_loaded"]
    assert 0 < m["mean_travel_time_s"] < 1200
    assert m["total_delay_veh_h"] >= 0
    for f in ("metrics.json", "scenario.json", "trips.parquet", "timeseries.parquet", "edge_states.parquet"):
        assert (r.output_dir / f).exists()
    es = pd.read_parquet(r.output_dir / "edge_states.parquet")
    assert set(es.columns) >= {"t", "edge", "mean_veh", "mean_halt", "max_halt", "mean_speed", "closed"}
    # cached on second call, identical metrics (SUMO is deterministic for a fixed seed)
    r2 = run_scenario(grid_cfg, grid_scenario(seed=3, name="other name"))
    assert r2.cached and r2.run_id == r.run_id and r2.metrics == m


def test_rerun_is_deterministic(grid_cfg):
    from src.simulation.runner import run_scenario

    a = run_scenario(grid_cfg, grid_scenario(seed=4))
    b = run_scenario(grid_cfg, grid_scenario(seed=4), force=True)
    keys = ["trips_completed", "total_delay_veh_h", "mean_travel_time_s"]
    assert {k: a.metrics[k] for k in keys} == {k: b.metrics[k] for k in keys}


@pytest.mark.parametrize("response", ["none", "broadcast", "dynamic"])
def test_closure_blocks_edge(grid_cfg, response):
    from src.simulation.runner import run_scenario

    edge = central_edge(grid_cfg)
    # closure 2-10 min inside a 15-min demand period, so it must be lifted during the run
    sc = grid_scenario(seed=5, vehicles_per_hour=900, demand_duration=900, max_duration=1500,
                       incident=Incident((edge,), 120, 600), response=Response(response, 1.0, 60, 0.1))
    r = run_scenario(grid_cfg, sc)
    assert r.status == "ok", r.error
    es = pd.read_parquet(r.output_dir / "edge_states.parquet")
    # "closed" is the state at the END of each 60-s interval; the closure lifts at t = 600
    during = es[(es["edge"] == edge) & (es["t"] >= 240) & (es["t"] < 600)]
    assert during["closed"].all()
    assert during["mean_veh"].max() == 0               # nobody enters a closed road
    after = es[(es["edge"] == edge) & (es["t"] >= 660)]
    assert not after["closed"].any()                    # reopened on schedule
    events = json.loads((r.output_dir / "events.json").read_text())
    names = [e["event"] for e in events]
    assert names[0] == "closure_start" and "closure_end" in names
    if response in ("broadcast", "dynamic"):
        assert r.metrics["reroutes"] > 0
    m = r.metrics
    assert m["trips_completed"] + m["trips_unfinished"] + m["stranded_trips"] == m["vehicles_loaded"]


def test_closure_active_at_run_end_is_logged(grid_cfg):
    from src.simulation.runner import run_scenario

    edge = central_edge(grid_cfg)
    r = run_scenario(grid_cfg, grid_scenario(seed=6, incident=Incident((edge,), 120, None)))
    assert r.status == "ok", r.error
    names = [e["event"] for e in json.loads((r.output_dir / "events.json").read_text())]
    assert "closure_end" not in names and names[-1] == "run_end_closure_active"


def test_invalid_plan_and_network(grid_cfg):
    from src.simulation.runner import run_scenario

    with pytest.raises(ScenarioError, match="Signal plan"):
        run_scenario(grid_cfg, grid_scenario(signal_plan="does_not_exist"))
    with pytest.raises(ScenarioError, match="not found"):
        run_scenario(grid_cfg, grid_scenario(network_id="missing_net"))
    with pytest.raises(ScenarioError, match="unknown incident edges"):
        run_scenario(grid_cfg, grid_scenario(incident=Incident(("no_such_edge",), 60, 120)))


def test_predictive_requires_model(grid_cfg):
    from src.simulation.runner import run_scenario

    edge = central_edge(grid_cfg)
    with pytest.raises(ScenarioError, match="trained congestion model"):
        run_scenario(grid_cfg, grid_scenario(incident=Incident((edge,), 60, 300), response=Response("predictive")))


def test_sumo_failure_is_reported_not_raised(grid_cfg, monkeypatch):
    """A crash inside the simulation is captured as a failed run with a log."""
    from src.simulation import runner

    def boom(*a, **k):
        raise RuntimeError("simulated SUMO crash")

    monkeypatch.setattr(runner, "_simulate", boom)
    r = runner.run_scenario(grid_cfg, grid_scenario(seed=99), force=True)
    assert r.status == "failed" and "simulated SUMO crash" in r.error
    assert (r.output_dir / "error.txt").exists()


def test_missing_sumo_is_explained(monkeypatch, tmp_path):
    from src.simulation import sumo_env

    sumo_env.find_sumo.cache_clear()
    monkeypatch.setattr(sumo_env, "_candidate_homes", lambda: [tmp_path])
    with pytest.raises(sumo_env.SumoNotFoundError, match="SUMO_HOME"):
        sumo_env.find_sumo()
    assert sumo_env.sumo_available() is False
    sumo_env.find_sumo.cache_clear()


def test_run_tool_reports_errors():
    import sys

    from src.simulation.sumo_env import run_tool

    with pytest.raises(RuntimeError, match="failed"):
        run_tool([sys.executable, "-c", "import sys; sys.stderr.write('bad'); sys.exit(3)"])
