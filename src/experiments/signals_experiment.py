"""E2 - Traffic-signal timing optimisation.

1. Fixed reference plans: ``default`` (netconvert), ``webster`` (Webster's
   method on peak-hour training flows), ``actuated`` (SUMO gap-based).
2. Proposed: Cross-Entropy Method (CEM) search over common cycle, offsets
   and splits, minimising J = delay + teleport penalty on the TRAIN seeds at
   peak demand.
3. Evaluation of all plans on the held-out TEST seeds at all demand levels
   (paired by seed).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd

from src.config import AppConfig
from src.data.demand import DemandSpec, build_demand
from src.data.network import NET_FILE
from src.experiments.common import level_scenario, paired_comparison, results_frame, summarize
from src.optimization.signals import (CEMSettings, SignalPlanSpace, cross_entropy_optimise, make_actuated_plan,
                                      make_webster_plan, plan_objective, plans_dir, read_templates,
                                      save_optimised_plan, vector_hash, write_plan)
from src.simulation.parallel import run_many

log = logging.getLogger(__name__)


def ensure_reference_plans(cfg: AppConfig, network_id: str, level: str = "peak") -> None:
    net_path = cfg.network_dir(network_id) / NET_FILE
    spec = DemandSpec(cfg.demand.levels[level], cfg.simulation.demand_duration, cfg.seeds["train"][0],
                      cfg.demand.profiles[level], cfg.demand.fringe_factor, cfg.demand.min_trip_distance,
                      cfg.demand.peak_profile)
    routes, _ = build_demand(net_path, spec, cfg.paths.synthetic_dir / network_id)
    make_webster_plan(cfg, network_id, routes)
    make_actuated_plan(cfg, network_id)


def optimise(cfg: AppConfig, network_id: str | None = None, level: str = "peak",
             settings: CEMSettings | None = None, workers: int | None = None,
             seeds: tuple[int, ...] | None = None, progress=None, name: str | None = None,
             x0: np.ndarray | None = None, teleport_penalty_s: float | None = None
             ) -> tuple[Path, list[dict]]:
    network_id = network_id or cfg.study_area.id
    settings = settings or CEMSettings()
    seeds = seeds or cfg.seeds["train"]
    space = SignalPlanSpace(read_templates(cfg.network_dir(network_id) / NET_FILE), cfg.signals.min_green,
                            cfg.signals.cycle_bounds)
    pdir = plans_dir(cfg, network_id)
    evaluated: list[dict] = []

    def evaluate(batch: list[np.ndarray]) -> list[float]:
        names, files = [], []
        for x in batch:
            name = f"_cand_{vector_hash(x)}"
            path = pdir / f"{name}.add.xml"
            write_plan(space.decode(x), path, program_id="cand")
            names.append(name)
            files.append(path)
        scen = [level_scenario(cfg, level, s, network_id=network_id, name=f"E2 cand {n} s{s}", signal_plan=n)
                for n in names for s in seeds]
        res = run_many(scen, cfg=cfg, workers=workers, source="optimizer")
        by_plan: dict[str, list[float]] = {}
        pen = {} if teleport_penalty_s is None else {"teleport_penalty_s": teleport_penalty_s}
        for r in res:
            j = plan_objective(r.metrics, **pen) if r.status == "ok" else 1e6
            by_plan.setdefault(r.scenario.signal_plan, []).append(j)
        for f in files:
            f.unlink(missing_ok=True)
        scores = [float(np.mean(by_plan[n])) for n in names]
        evaluated.extend({"plan": n, "objective": s} for n, s in zip(names, scores))
        return scores

    start = x0 if x0 is not None else space.encode_default()
    best_x, best_j, history = cross_entropy_optimise(space, evaluate, settings, x0=start, log_fn=progress)
    name = name or f"cem_{level}"
    path = save_optimised_plan(cfg, network_id, space, best_x, name,
                               {"objective_train_mean": best_j, "train_seeds": list(seeds), "level": level,
                                "teleport_penalty_s": teleport_penalty_s or 300.0,
                                "start": "given vector" if x0 is not None else "default plan",
                                "settings": settings.__dict__, "evaluations": len(evaluated) * len(seeds),
                                "dimension": space.dim, "cycle_bounds": [space.c_min, space.c_max]})
    hist_path = cfg.paths.reports_dir / "tables" / (f"E2_cem_history_{level}.csv" if name == f"cem_{level}"
                                                     else f"E2_cem_history_{name}.csv")
    hist_path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(history).to_csv(hist_path, index=False)
    return path, history


def evaluate_plans(cfg: AppConfig, plans: list[str], network_id: str | None = None,
                   workers: int | None = None, seed_set: str = "test", tag: str = "E2",
                   experiment: str = "E2-signal-plans") -> dict[str, pd.DataFrame]:
    network_id = network_id or cfg.study_area.id
    scen = [level_scenario(cfg, lvl, s, network_id=network_id, name=f"{tag} {p} {lvl} s{s}", signal_plan=p)
            for p in plans for lvl in cfg.demand.levels for s in cfg.seeds[seed_set]]
    res = run_many(scen, cfg=cfg, workers=workers, experiment=experiment, role_fn=lambda sc: sc.signal_plan)
    df = results_frame(res)
    df["objective"] = [plan_objective(m) for m in df.to_dict("records")]
    out = cfg.paths.reports_dir / "tables"
    df.to_csv(out / f"{tag}_signal_runs.csv", index=False)
    summ = pd.concat([summarize(df, ["demand_level", "signal_plan"], k).assign(metric=k)
                      for k in ("objective", "total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h",
                                "mean_halting_veh", "teleports")], ignore_index=True)
    summ.to_csv(out / f"{tag}_signal_summary.csv", index=False)
    paired = pd.concat([paired_comparison(df, ["demand_level"], "signal_plan", base, "objective")
                        for base in ("default", "actuated") if base in plans], ignore_index=True)
    paired.to_csv(out / f"{tag}_signal_paired.csv", index=False)
    return {"runs": df, "summary": summ, "paired": paired}


ROBUST_PENALTY_S = 1800.0


def run_robust(cfg: AppConfig, workers: int | None = None, settings: CEMSettings | None = None) -> dict:
    """E2b (post-hoc, reported as such): robust CEM motivated by the E2 failure analysis.

    Differences to E2: 6 training seeds instead of 3, teleport penalty 1800 s
    instead of 300 s, warm start from the Webster plan. Because the E2 test
    seeds were already inspected, ALL plans are re-evaluated on a fresh,
    never-used seed set (``test_b``).
    """
    nid = cfg.study_area.id
    ensure_reference_plans(cfg, nid)
    space = SignalPlanSpace(read_templates(cfg.network_dir(nid) / NET_FILE), cfg.signals.min_green,
                            cfg.signals.cycle_bounds)
    x0 = space.encode_plan(plans_dir(cfg, nid) / "webster.add.xml")
    settings = settings or CEMSettings(population=16, iterations=6, seed=1)
    path, history = optimise(cfg, nid, "peak", settings, workers, seeds=cfg.seeds["train_robust"],
                             name="cem_robust_peak", x0=x0, teleport_penalty_s=ROBUST_PENALTY_S)
    out = evaluate_plans(cfg, ["default", "webster", "actuated", "cem_peak", "cem_robust_peak"], nid, workers,
                         seed_set="test_b", tag="E2b", experiment="E2b-robust-signal-plans")
    out.update({"history": history})
    return out


def run(cfg: AppConfig, workers: int | None = None, settings: CEMSettings | None = None) -> dict:
    nid = cfg.study_area.id
    ensure_reference_plans(cfg, nid)
    path, history = optimise(cfg, nid, "peak", settings, workers)
    meta = json.loads(path.with_suffix("").with_suffix(".json").read_text(encoding="utf-8"))
    out = evaluate_plans(cfg, ["default", "webster", "actuated", "cem_peak"], nid, workers)
    out.update({"history": history, "plan_meta": meta})
    return out
