"""Madrid simulation runs for the web app, made the same way as the Greater Noida ones.

Demand comes from the files scripts/madrid_demand.py writes next to the network (routes fitted to
real counts and the measured 24-hour curve); the runner picks them up automatically.

Stages
    sweep     M0 demand sweep: peaked 1-hour runs at several rates, 3 test seeds (like E0 for Greater Noida)
    levels    set low / medium / peak from the sweep with the Greater Noida rule: "peak" is about 10 %
              below the onset of breakdown (first rate where a seed has >= 10 teleports); low and medium
              keep Greater Noida's ratios (1000 : 2000 : 2750)
    showcase  animated runs for the Live Twin, Traffic Day, Compare and Commute pages

    python scripts/madrid_runs.py sweep
    python scripts/madrid_runs.py levels
    python scripts/madrid_runs.py showcase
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
SWEEP_VPH = [3000, 4000, 5000, 6000, 7000, 8000, 10000, 12000, 14000, 17000, 20000]
SEEDS = [11, 12, 13]
BREAKDOWN_TELEPORTS = 10           # same onset rule as the Greater Noida E0 sweep
GN_RATIOS = {"low": 1000 / 2750, "medium": 2000 / 2750, "peak": 1.0}


def meta_path(cfg) -> Path:
    return cfg.network_dir(NET) / "observed_demand.json"


def sweep(cfg, workers: int | None) -> None:

    from src.experiments.common import results_frame
    from src.simulation.parallel import run_many
    from src.simulation.scenario import Scenario

    scs = [Scenario(name=f"M0 sweep {v} s{s}", network_id=NET, vehicles_per_hour=v, seed=s, demand_profile="peaked",
                    demand_duration=cfg.simulation.demand_duration, max_duration=cfg.simulation.max_duration)
           for v in SWEEP_VPH for s in SEEDS]
    res = run_many(scs, cfg=cfg, workers=workers, experiment="M0-madrid-demand-sweep",
                   on_done=lambda i, n, r: print(f"  {i}/{n} {r.scenario.name}: teleports {r.metrics.get('teleports')}"))
    df = results_frame(res)
    out = cfg.tables_dir_for(NET)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "M0_madrid_sweep_runs.csv", index=False)
    keys = ["teleports", "completion_rate", "mean_travel_time_s", "total_delay_veh_h", "throughput_veh_h"]
    tab = df.groupby("vehicles_per_hour")[keys].agg(["mean", "max"])
    print(tab.to_string())
    tab.to_csv(out / "M0_madrid_sweep_summary.csv")


def levels(cfg, peak: int | None) -> None:
    import pandas as pd

    meta = json.loads(meta_path(cfg).read_text(encoding="utf-8"))
    rule = "set by hand"
    if peak is None:
        df = pd.read_csv(cfg.tables_dir_for(NET) / "M0_madrid_sweep_runs.csv")
        worst = df.groupby("vehicles_per_hour")["teleports"].max().sort_index()
        broken = worst[worst >= BREAKDOWN_TELEPORTS]
        if broken.empty:
            raise SystemExit("no breakdown in the sweep; extend SWEEP_VPH")
        onset = int(broken.index[0])
        peak = int(round(0.9 * onset, -2))
        rule = f"10 % below the breakdown onset of the M0 sweep ({onset} veh/h: a seed with >= {BREAKDOWN_TELEPORTS} teleports)"
    meta["levels"] = {k: int(round(peak * r, -2)) for k, r in GN_RATIOS.items()}
    meta["levels_rule"] = rule
    meta["peak_share_of_measured"] = round(peak / meta["am_peak_vph"], 3)
    meta_path(cfg).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({k: meta[k] for k in ("levels", "levels_rule", "am_peak_vph", "peak_share_of_measured")}, indent=2))


def showcase(cfg, only: str | None) -> None:
    from src.simulation.runner import run_scenario
    from src.simulation.scenario import Emergency, Incident, Response, Scenario
    from src.storage.registry import Registry

    meta = json.loads(meta_path(cfg).read_text(encoding="utf-8"))
    peak = int(meta["levels"]["peak"])
    sh = json.loads((ROOT / "config" / "madrid_showcase.json").read_text(encoding="utf-8"))
    closure = Incident(edges=tuple(sh["closure_edges"]), start=600, end=2400)
    base = dict(network_id=NET, vehicles_per_hour=peak, seed=11, demand_profile="peaked",
                demand_duration=cfg.simulation.demand_duration, max_duration=cfg.simulation.max_duration)
    day = dict(network_id=NET, vehicles_per_hour=peak, seed=11, demand_profile="diurnal", vehicle_mix="car_only")
    runs = [
        Scenario(name="Showcase peak baseline", **base),
        Scenario(name="Showcase peak closure (none)", incident=closure, **base),
        Scenario(name="Showcase peak closure (congestion-aware)", incident=closure,
                 response=Response(name="dynamic", compliance=0.5, period=180, min_gain=0.1), **base),
        Scenario(name="Showcase peak (actuated signals)", **{**base, "signal_plan": "actuated"}),
        Scenario(name="Showcase morning peak (measured curve)", clock_start=7.5, demand_duration=12600,
                 max_duration=14400, **day),
        Scenario(name="Showcase evening peak (measured curve)", clock_start=16.5, demand_duration=12600,
                 max_duration=14400, **day),
        Scenario(name="Showcase rainy evening", clock_start=16.5, demand_duration=12600, max_duration=14400,
                 weather="heavy_rain", **day),
        Scenario(name="Showcase ambulance green corridor",
                 emergency=Emergency(sh["ambulance"][0], sh["ambulance"][1], 900, True), **base),
        Scenario(name="Showcase 24-hour weekday (measured curve)", clock_start=0.0, demand_duration=86400,
                 max_duration=88200, **day),
    ]
    reg = Registry(cfg.paths.registry_db)
    for sc in runs:
        if only and only.lower() not in sc.name.lower():
            continue
        print(f"running {sc.name} ...", flush=True)
        res = run_scenario(cfg, sc, record_trajectories=True)
        reg.record_run(res, source="showcase", experiment="madrid-showcase")
        m = res.metrics
        print(f"  {res.status} {res.run_id}: loaded {m.get('vehicles_loaded')} completed {m.get('trips_completed')} "
              f"teleports {m.get('teleports')} mean tt {m.get('mean_travel_time_s')}", flush=True)


def main() -> int:
    from src.config import load_config

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["sweep", "levels", "showcase"])
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--peak", type=int, default=None, help="levels: set the peak rate by hand (veh/h)")
    ap.add_argument("--only", default=None, help="showcase: run only names containing this text")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    cfg = load_config()
    if args.stage == "sweep":
        sweep(cfg, args.workers)
    elif args.stage == "levels":
        levels(cfg, args.peak)
    else:
        showcase(cfg, args.only)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
