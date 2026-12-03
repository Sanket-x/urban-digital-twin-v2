"""Madrid AI experiments, made the same way as the Greater Noida ones (they never overwrite them).

Demand comes from the files scripts/madrid_demand.py writes (routes fitted to real counts); low /
medium / peak come from scripts/madrid_runs.py (M0 sweep). Outputs go to experiments/models/madrid_core/
and reports/madrid_core/tables/ (config/madrid.yaml).

Stages (in this order; every simulation is cached, so a stage can be re-run):
    roads     E10 candidates: the busiest roads at peak. They and the showcase closure become the held-out
              incident sites (scenarios/incident_sites_madrid_core.yaml), so the forecasting models never
              train on a closure that the playbook tests
    ml        E1 dataset and 5-minute model, then E1b 15- and 30-minute models
    playbook  E10 incident playbook, with ML-predictive rerouting as one more option
    webster   Webster signal plan from the peak demand (SUMO tlsCycleAdaptation)
    signals   E2 for Madrid: CEM signal timing at peak (warm start from Webster, teleport penalty 1800 s as in
              Greater Noida's E2b), then default / Webster / actuated / max-pressure / CEM on the test seeds

    sensors   E6 shadow twin, plus Madrid's real detector roads as one more sensor set: how well can the twin
              reconstruct the speed on every road from the roads the city actually measures?

    python scripts/madrid_ml.py roads ml playbook webster signals sensors --workers 6
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NET = "madrid_core"
SHOWCASE = ROOT / "config" / "madrid_showcase.json"
SITES = ROOT / "scenarios" / f"incident_sites_{NET}.yaml"


def madrid_config():
    """config/madrid.yaml with the demand levels of the M0 sweep."""
    from src.config import load_config

    cfg = load_config(ROOT / "config" / "madrid.yaml")
    obs = json.loads((cfg.network_dir(NET) / "observed_demand.json").read_text(encoding="utf-8"))
    return load_config(ROOT / "config" / "madrid.yaml",
                       overrides={"demand": {"levels": obs["levels"], "profiles": obs["profiles"]}})


def roads(cfg, workers: int | None) -> None:
    import yaml

    from src.experiments.v2_experiments import playbook_roads

    net, _, score, cand = playbook_roads(cfg, workers)
    closure = json.loads(SHOWCASE.read_text(encoding="utf-8"))["closure_edges"][0]
    sites = []
    for i, e in enumerate([closure] + [c for c in cand if c != closure]):
        E = net.getEdge(e)
        x, y = E.getShape()[len(E.getShape()) // 2]
        lon, lat = net.convertXY2LonLat(x, y)
        sites.append({"id": "showcase" if i == 0 else f"busy_{i}", "edge": e,
                      "label": f"{E.getName() or E.getType().replace('highway.', '')} ({E.getLength():.0f} m)",
                      "lat": round(lat, 5), "lon": round(lon, 5), "start": 600, "end": 2400})
    head = ("# Madrid incident sites, held out from the forecasting data (E1): the showcase closure and\n"
            "# the busiest roads at peak (E10 candidates). Written by scripts/madrid_ml.py roads.\n")
    SITES.write_text(head + yaml.safe_dump({"network_id": NET, "sites": sites}, sort_keys=False, allow_unicode=True),
                     encoding="utf-8")
    print(f"{len(sites)} held-out sites -> {SITES}")


def ml(cfg, workers: int | None) -> None:
    from src.experiments import ml_experiment, v2_ml

    if not SITES.exists():
        raise SystemExit("run the 'roads' stage first (held-out incident sites)")
    out = ml_experiment.run(cfg, workers)
    rep = out["report"]
    print("E1 test:", json.dumps({m: {k: v for k, v in d.items() if k in ("mae", "rmse", "f1_heavy")}
                                  for m, d in rep.test.items()}, indent=1, default=float))
    tab = v2_ml.multi_horizon(cfg, workers)
    print(tab.to_string(index=False))


def playbook(cfg, workers: int | None) -> None:
    from src.experiments.v2_experiments import playbook as run_playbook

    model = cfg.paths.models_dir / "congestion_model.joblib"
    tab = run_playbook(cfg, workers, predictor_path=model if model.exists() else None)
    cols = [c for c in ("edge", "name", "incident_extra_delay_veh_h", "best_option", "best_vs_none_pct") if c in tab]
    print(tab[cols].to_string(index=False))


def webster(cfg, workers: int | None) -> None:
    from src.data.demand import build_demand
    from src.data.network import NET_FILE
    from src.experiments.common import level_scenario
    from src.optimization.signals import make_webster_plan
    from src.simulation.runner import demand_spec

    sc = level_scenario(cfg, "peak", cfg.seeds["train"][0])
    routes, _ = build_demand(cfg.network_dir(NET) / NET_FILE, demand_spec(cfg, sc), cfg.paths.synthetic_dir / NET)
    print("Webster plan ->", make_webster_plan(cfg, NET, routes))


def signals(cfg, workers: int | None) -> None:
    from src.data.network import NET_FILE
    from src.experiments.signals_experiment import ROBUST_PENALTY_S, evaluate_plans, optimise
    from src.optimization.signals import CEMSettings, SignalPlanSpace, plans_dir, read_templates

    webster_plan = plans_dir(cfg, NET) / "webster.add.xml"
    if not webster_plan.exists():
        raise SystemExit("run the 'webster' stage first")
    space = SignalPlanSpace(read_templates(cfg.network_dir(NET) / NET_FILE), cfg.signals.min_green,
                            cfg.signals.cycle_bounds)
    path, _ = optimise(cfg, NET, "peak", CEMSettings(population=12, iterations=6, seed=1), workers,
                       seeds=tuple(cfg.seeds["train"][:2]), name="cem_peak", x0=space.encode_plan(webster_plan),
                       teleport_penalty_s=ROBUST_PENALTY_S)
    print("CEM plan ->", path)
    out = evaluate_plans(cfg, ["default", "webster", "actuated", "max_pressure", "cem_peak"], NET, workers)
    print(out["paired"].to_string(index=False))


def sensors(cfg, workers: int | None) -> None:
    import pandas as pd

    from src.experiments.v2_ml import sensor_study

    det = pd.read_csv(cfg.network_dir(NET) / "detectors.csv")
    edges = sorted(set(det["edge"].dropna().astype(str)))
    print(f"{len(edges)} distinct detector roads")
    tab = sensor_study(cfg, workers, fixed={"city_detectors": edges})
    print(tab[["sensors", "strategy", "mae_twin", "mae_no_sensor", "jam_recall"]].to_string(index=False))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stages", nargs="+", choices=["roads", "ml", "playbook", "webster", "signals", "sensors"])
    ap.add_argument("--workers", type=int, default=None)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = madrid_config()
    for stage in args.stages:
        print(f"== {stage}", flush=True)
        globals()[stage](cfg, args.workers)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
