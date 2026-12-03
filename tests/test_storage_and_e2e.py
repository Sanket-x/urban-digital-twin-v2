"""Registry round-trip and an end-to-end test of the main workflow:

configure scenario -> validate -> simulate (baseline + closure with response)
-> extract metrics -> store -> retrieve -> compare.
"""
import json

import pytest

from src.simulation.runner import RunResult
from src.simulation.scenario import Incident, Response
from src.storage.registry import Registry
from tests.conftest import grid_scenario, requires_sumo


def test_registry_roundtrip(tmp_path):
    reg = Registry(tmp_path / "r.sqlite")
    sc = grid_scenario(incident=Incident(("e1",), 60, 120), response=Response("dynamic", 0.5, 60, 0.1))
    res = RunResult("grid_demo-abc", sc, "ok", tmp_path, metrics={"total_delay_veh_h": 1.5, "teleports": 0})
    reg.record_run(res, source="test", experiment="EXP", role="dynamic")
    reg.record_run(res, source="test", experiment="EXP", role="dynamic")        # idempotent
    runs = reg.runs()
    assert len(runs) == 1 and runs.iloc[0]["response"] == "dynamic"
    assert reg.get_run("grid_demo-abc")["metrics"]["total_delay_veh_h"] == 1.5
    wide = reg.runs_with_metrics()
    assert wide.iloc[0]["total_delay_veh_h"] == 1.5
    assert reg.experiment_runs("EXP")["role"].tolist() == ["dynamic"]
    assert json.loads(runs.iloc[0]["scenario_json"])["incident"]["edges"] == ["e1"]
    failed = RunResult("grid_demo-bad", sc, "failed", tmp_path, error="boom")
    reg.record_run(failed)
    assert set(reg.runs(status="failed")["run_id"]) == {"grid_demo-bad"}
    assert reg.completed_counts() == {sc.network_id: 1}
    reg.delete_run("grid_demo-bad")
    assert reg.get_run("grid_demo-bad") is None


@requires_sumo
def test_end_to_end_workflow(grid_cfg):
    import networkx as nx
    import sumolib

    from src.data.network import network_graph
    from src.metrics.extract import compare_metrics
    from src.simulation.runner import run_scenario
    from src.ui.page_compare import comparability_warnings

    net = sumolib.net.readNet(str(grid_cfg.network_dir("grid_demo") / "network.net.xml"))
    g = network_graph(net)
    bc = nx.betweenness_centrality(g)
    edge = max(bc, key=bc.get)

    base_sc = grid_scenario(name="e2e baseline", seed=21, vehicles_per_hour=1200)
    inc_sc = base_sc.with_(name="e2e closure", incident=Incident((edge,), 120, 900),
                           response=Response("dynamic", 0.5, 60, 0.1))
    inc_sc.validate({e.getID() for e in net.getEdges()})
    reg = Registry(grid_cfg.paths.registry_db)
    results = [run_scenario(grid_cfg, sc) for sc in (base_sc, inc_sc)]
    for r in results:
        assert r.status == "ok", r.error
        reg.record_run(r, source="test", experiment="E2E")
    stored = reg.runs_with_metrics().set_index("run_id")
    b, i = (stored.loc[r.run_id] for r in results)
    assert b["total_delay_veh_h"] == pytest.approx(results[0].metrics["total_delay_veh_h"])
    table = compare_metrics(results[0].metrics, results[1].metrics)
    assert {"total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h"} <= set(table["key"])
    assert comparability_warnings(base_sc, inc_sc) == []
    assert comparability_warnings(base_sc, base_sc.with_(seed=22))      # warns on different seeds
    assert results[1].metrics["reroutes"] > 0
