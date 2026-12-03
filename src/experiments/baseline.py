"""E0 - Baseline characterisation of the digital twin.

* Demand sweep: 1000 ... 3500 veh/h (peaked profile) on the held-out test
  seeds with default signals and no incident -> delay/demand curve that
  shows where the network approaches capacity.
* Named levels low/medium/peak on the test seeds -> reference metrics.
"""
from __future__ import annotations

import logging

import pandas as pd

from src.config import AppConfig
from src.experiments.common import level_scenario, results_frame, summarize
from src.simulation.parallel import run_many
from src.simulation.scenario import Scenario

log = logging.getLogger(__name__)
SWEEP_VPH = [1000, 1500, 2000, 2500, 2750, 3000, 3500]


def run(cfg: AppConfig, workers: int | None = None, out_dir=None) -> dict[str, pd.DataFrame]:
    out_dir = out_dir or (cfg.paths.reports_dir / "tables")
    out_dir.mkdir(parents=True, exist_ok=True)
    seeds = cfg.seeds["test"]
    levels = [level_scenario(cfg, lvl, s, name=f"E0 {lvl} s{s}") for lvl in cfg.demand.levels for s in seeds]
    sweep = [Scenario(name=f"E0 sweep {v} s{s}", network_id=cfg.study_area.id, vehicles_per_hour=v, seed=s,
                      demand_profile="peaked", demand_duration=cfg.simulation.demand_duration,
                      max_duration=cfg.simulation.max_duration) for v in SWEEP_VPH for s in seeds]
    res_levels = run_many(levels, cfg=cfg, workers=workers, experiment="E0-baseline-levels")
    res_sweep = run_many(sweep, cfg=cfg, workers=workers, experiment="E0-demand-sweep")
    df_l, df_s = results_frame(res_levels), results_frame(res_sweep)
    keys = ["total_delay_veh_h", "mean_travel_time_s", "median_travel_time_s", "throughput_veh_h",
            "mean_halting_veh", "max_edge_queue_veh", "teleports", "trips_unfinished", "runtime_s"]
    tab_l = pd.concat([summarize(df_l, ["demand_level"], k).assign(metric=k) for k in keys], ignore_index=True)
    tab_s = pd.concat([summarize(df_s, ["vehicles_per_hour"], k).assign(metric=k) for k in keys], ignore_index=True)
    df_l.to_csv(out_dir / "E0_levels_runs.csv", index=False)
    df_s.to_csv(out_dir / "E0_sweep_runs.csv", index=False)
    tab_l.to_csv(out_dir / "E0_levels_summary.csv", index=False)
    tab_s.to_csv(out_dir / "E0_sweep_summary.csv", index=False)
    return {"levels_runs": df_l, "sweep_runs": df_s, "levels_summary": tab_l, "sweep_summary": tab_s}
