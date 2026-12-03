import numpy as np
import pytest

from src.optimization.signals import (CEMSettings, SignalPlanSpace, TlsTemplate, cross_entropy_optimise,
                                      is_green_phase, plan_objective, validate_plan)
from tests.conftest import grid_scenario, requires_sumo


def _templates():
    return [TlsTemplate("t1", ["GGrr", "yyrr", "rrGG", "rryy"], [40, 3, 40, 3], [0, 2], 6),
            TlsTemplate("t2", ["GrG", "yry", "rGr", "ryr", "GGr", "yyr"], [20, 3, 20, 3, 20, 3], [0, 2, 4], 9)]


def test_green_phase_detection():
    assert is_green_phase("GGrr") and is_green_phase("gr")
    assert not is_green_phase("yyrr") and not is_green_phase("Gyrr") and not is_green_phase("rrrr")


@pytest.mark.parametrize("seed", range(5))
def test_decoder_always_feasible(seed):
    space = SignalPlanSpace(_templates(), min_green=7, cycle_bounds=(40, 150))
    for x in np.random.default_rng(seed).uniform(-0.5, 1.5, (100, space.dim)):   # even out-of-box inputs
        plans = space.decode(x)
        assert validate_plan(plans, 7, (40, 150)) == []
        cycles = {p["cycle"] for p in plans.values()}
        assert len(cycles) == 1                                          # common cycle
        for t in _templates():
            p = plans[t.tls_id]
            fixed = [d for i, d in enumerate(p["durations"]) if i not in t.green_idx]
            assert fixed == [d for i, d in enumerate(t.durations) if i not in t.green_idx]


def test_cycle_lower_bound_respects_min_green():
    space = SignalPlanSpace(_templates(), min_green=30, cycle_bounds=(40, 150))
    assert space.c_min >= 9 + 3 * 30          # t2 needs 3 greens of 30 s plus 9 s transitions
    assert validate_plan(space.decode(np.zeros(space.dim)), 30, (40, 150)) == []


def test_validate_plan_detects_violations():
    bad = {"t": {"cycle": 60, "offset": 70, "durations": [3, 3, 50], "states": ["Gr", "yr", "rG"]}}
    errs = validate_plan(bad, 7, (40, 150))
    assert any("green" in e for e in errs) and any("offset" in e for e in errs) and any("sum" in e for e in errs)


def test_cem_minimises_quadratic():
    space = SignalPlanSpace(_templates(), 7, (40, 150))
    target = np.linspace(0.2, 0.8, space.dim)

    def evaluate(batch):
        return [float(((x - target) ** 2).sum()) for x in batch]

    x, j, hist = cross_entropy_optimise(space, evaluate, CEMSettings(population=30, iterations=25, seed=1))
    assert j < 0.01
    assert hist[-1]["best_so_far"] <= hist[0]["best_so_far"]


def test_objective_penalises_teleports():
    assert plan_objective({"total_delay_veh_h": 10.0, "teleports": 12}) == pytest.approx(11.0)


@requires_sumo
def test_signal_plans_run_in_sumo(grid_cfg):
    """Decoded, actuated and default plans are all accepted by SUMO."""
    from src.optimization.signals import make_actuated_plan, plans_dir, read_templates, write_plan
    from src.simulation.runner import run_scenario

    net = grid_cfg.network_dir("grid_demo") / "network.net.xml"
    space = SignalPlanSpace(read_templates(net), 7, (40, 150))
    write_plan(space.decode(np.full(space.dim, 0.3)), plans_dir(grid_cfg, "grid_demo") / "test_plan.add.xml", "tp")
    make_actuated_plan(grid_cfg, "grid_demo")
    results = {p: run_scenario(grid_cfg, grid_scenario(seed=2, signal_plan=p)) for p in
               ("default", "test_plan", "actuated")}
    assert all(r.status == "ok" for r in results.values()), {p: r.error for p, r in results.items()}
    assert len({r.run_id for r in results.values()}) == 3            # plan content is part of the run id
