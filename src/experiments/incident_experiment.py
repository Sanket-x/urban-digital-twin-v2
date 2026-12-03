"""E3 - Incident response: does congestion-aware (or predictive) rerouting
reduce delay after a road closure compared with a clearly defined baseline?

Arms
----
* ``none``        baseline: drivers discover the closure on arrival and detour
* ``broadcast``   rule-based: all affected vehicles rerouted at closure time
* ``dynamic``     proposed: periodic congestion-aware rerouting of a compliant
                  share of vehicles; (compliance, period, min_gain) selected by
                  grid search on TRAIN seeds (one robust setting for all sites)
* ``predictive``  as ``dynamic`` (same tuned parameters) but edge costs come
                  from the ML forecaster (E1)
* ``site_tuned``  contingency plan per (site, demand level): the option with the
                  lowest mean J on the TRAINING seeds among {none, broadcast,
                  24 dynamic settings, predictive} is pre-selected, then applied
                  on the test seeds.
                  (Added after the tuning runs showed strongly site-dependent
                  effects; selection still uses training seeds only.)

Tuning objective: mean over (site, level, train seed) of
    J / J_none       (delay ratio vs. the baseline of the same run pair)
so that severe sites do not dominate. Final comparison on TEST seeds.
"""
from __future__ import annotations

import itertools
import logging
from pathlib import Path

import pandas as pd

from src.config import AppConfig
from src.experiments.common import (level_scenario, load_sites, paired_comparison, results_frame, site_incident,
                                    summarize)
from src.optimization.signals import plan_objective
from src.simulation.parallel import run_many
from src.simulation.scenario import Response

log = logging.getLogger(__name__)

GRID = {"compliance": [0.25, 0.5, 0.75, 1.0], "period": [60, 180, 300], "min_gain": [0.1, 0.25]}
LEVELS = ("medium", "peak")


def _scen(cfg, site, level, seed, response: Response, tag: str):
    return level_scenario(cfg, level, seed, name=f"E3 {tag} {site['id']} {level} s{seed}",
                          incident=site_incident(site), response=response)


def site_plans(tune_df: pd.DataFrame) -> dict[tuple[str, str], Response]:
    """Best option per (site, level) on training seeds (lowest mean objective)."""
    def option(r) -> tuple:
        if r["response"] in ("none", "broadcast"):        # parameters irrelevant for these families
            return (r["response"], 1.0, 120, 0.1)
        return (r["response"], float(r["compliance"]), int(r["period"]), float(r["min_gain"]))

    plans = {}
    for (site, level), g in tune_df.groupby(["site", "demand_level"]):
        keys = [option(r) for r in g.to_dict("records")]
        means = pd.Series(g["objective"].to_numpy(), index=pd.Index(keys, tupleize_cols=False)).groupby(level=0).mean()
        name, c, p, mg = means.idxmin()
        plans[(site, level)] = (Response(name) if name in ("none", "broadcast")
                                else Response(name, float(c), int(p), float(mg)))
    return plans


def tune(cfg: AppConfig, workers: int | None = None, grid: dict | None = None) -> tuple[Response, pd.DataFrame]:
    grid = grid or GRID
    sites = load_sites()
    seeds = cfg.seeds["train"]
    base = [_scen(cfg, st, lv, s, Response("none"), "tune-none") for st in sites for lv in LEVELS for s in seeds]
    combos = list(itertools.product(grid["compliance"], grid["period"], grid["min_gain"]))
    cand = [_scen(cfg, st, lv, s, Response("dynamic", c, p, g), f"tune-dyn{c}-{p}-{g}")
            for (c, p, g) in combos for st in sites for lv in LEVELS for s in seeds]
    res = run_many(base + cand, cfg=cfg, workers=workers, source="optimizer")
    df = results_frame(res)
    df["objective"] = [plan_objective(m) for m in df.to_dict("records")]
    df["site"] = df["incident_edge"].map({str(s["edge"]): s["id"] for s in sites})
    b = df[df["response"] == "none"].set_index(["site", "demand_level", "seed"])["objective"]
    d = df[df["response"] == "dynamic"].copy()
    d["ratio"] = d["objective"].to_numpy() / b.loc[list(zip(d["site"], d["demand_level"], d["seed"]))].to_numpy()
    table = (d.groupby(["compliance", "period", "min_gain"])
               .agg(mean_ratio=("ratio", "mean"), worst_ratio=("ratio", "max"), mean_objective=("objective", "mean"),
                    teleports=("teleports", "sum"), runs=("ratio", "size"))
               .reset_index().sort_values("mean_ratio"))
    best = table.iloc[0]
    out = cfg.paths.reports_dir / "tables"
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / "E3_tuning_grid.csv", index=False)
    tune.runs = df
    return Response("dynamic", float(best["compliance"]), int(best["period"]), float(best["min_gain"])), table


def tune_other_families(cfg: AppConfig, best: Response, workers: int | None = None,
                        predictor_path: Path | None = None) -> pd.DataFrame:
    """Broadcast and ML-predictive (with the tuned dynamic parameters) on the TRAINING seeds."""
    sites = load_sites()
    seeds = cfg.seeds["train"]
    scen = [_scen(cfg, st, lv, s, Response("broadcast"), "tune-broadcast") for st in sites for lv in LEVELS for s in seeds]
    res = run_many(scen, cfg=cfg, workers=workers, source="optimizer")
    if predictor_path is not None and Path(predictor_path).exists():
        pr = Response("predictive", best.compliance, best.period, best.min_gain)
        scen_p = [_scen(cfg, st, lv, s, pr, "tune-predictive") for st in sites for lv in LEVELS for s in seeds]
        res += run_many(scen_p, cfg=cfg, workers=workers, predictor_path=predictor_path, source="optimizer")
    df = results_frame(res)
    df["objective"] = [plan_objective(m) for m in df.to_dict("records")]
    df["site"] = df["incident_edge"].map({str(s["edge"]): s["id"] for s in sites})
    return df


def save_site_plans(cfg: AppConfig, plans: dict) -> None:
    out = cfg.paths.reports_dir / "tables"
    rows = []
    for (site, level), v in plans.items():
        tuned = v.name in ("dynamic", "predictive")
        rows.append({"site": site, "demand_level": level, "response": v.name,
                     "compliance": v.compliance if tuned else None, "period": v.period if tuned else None,
                     "min_gain": v.min_gain if tuned else None})
    pd.DataFrame(rows).to_csv(out / "E3_site_plans.csv", index=False)


def evaluate(cfg: AppConfig, best: Response, workers: int | None = None,
             predictor_path: Path | None = None,
             plans: dict[tuple[str, str], Response] | None = None) -> dict[str, pd.DataFrame]:
    sites = load_sites()
    seeds = cfg.seeds["test"]
    arms = [("none", Response("none")), ("broadcast", Response("broadcast")), ("dynamic", best)]
    scen = [_scen(cfg, st, lv, s, r, f"eval-{a}") for a, r in arms for st in sites for lv in LEVELS for s in seeds]
    ref = [level_scenario(cfg, lv, s, name=f"E3 eval-no-incident {lv} s{s}") for lv in LEVELS for s in seeds]
    res = run_many(scen + ref, cfg=cfg, workers=workers, experiment="E3-incident-response",
                   role_fn=lambda sc: sc.response.name if sc.incident else "no_incident")
    if predictor_path is not None and Path(predictor_path).exists():
        pred_resp = Response("predictive", best.compliance, best.period, best.min_gain)
        scen_p = [_scen(cfg, st, lv, s, pred_resp, "eval-predictive") for st in sites for lv in LEVELS for s in seeds]
        res += run_many(scen_p, cfg=cfg, workers=workers, predictor_path=predictor_path,
                        experiment="E3-incident-response", role_fn=lambda sc: "predictive")
    df = results_frame(res)
    if plans:
        scen_s = [_scen(cfg, st, lv, s, plans[(st["id"], lv)], "eval-site_tuned")
                  for st in sites for lv in LEVELS for s in seeds if (st["id"], lv) in plans]
        res_s = run_many(scen_s, cfg=cfg, workers=workers, experiment="E3-incident-response",
                         predictor_path=predictor_path, role_fn=lambda sc: "site_tuned")
        ds = results_frame(res_s)
        ds["response"] = "site_tuned"
        df = pd.concat([df, ds], ignore_index=True)
    df["objective"] = [plan_objective(m) for m in df.to_dict("records")]
    site_map = {str(s["edge"]): s["id"] for s in sites}
    df["site"] = df["incident_edge"].map(site_map).fillna("no_incident")
    df["arm"] = df["response"].fillna("no_incident")
    out = cfg.paths.reports_dir / "tables"
    df.to_csv(out / "E3_incident_runs.csv", index=False)
    inc = df[df["site"] != "no_incident"]
    summ = pd.concat([summarize(inc, ["site", "demand_level", "arm"], k).assign(metric=k)
                      for k in ("objective", "total_delay_veh_h", "mean_travel_time_s", "trips_unfinished",
                                "stranded_trips", "teleports", "reroutes")], ignore_index=True)
    summ.to_csv(out / "E3_incident_summary.csv", index=False)
    paired = paired_comparison(inc, ["site", "demand_level"], "arm", "none", "objective")
    paired.to_csv(out / "E3_incident_paired.csv", index=False)
    # H3b: does the ML forecast improve on rerouting with measured travel times?
    pvd = paired_comparison(inc[inc["arm"].isin(["dynamic", "predictive"])], ["site", "demand_level"], "arm",
                            "dynamic", "objective")
    pvd.to_csv(out / "E3_predictive_vs_dynamic.csv", index=False)
    # Impact of the incident itself (no-incident reference vs. 'none')
    ref_df = df[df["site"] == "no_incident"][["demand_level", "seed", "objective"]].rename(
        columns={"objective": "objective_no_incident"})
    impact = inc[inc["arm"] == "none"].merge(ref_df, on=["demand_level", "seed"])
    impact["incident_extra_delay"] = impact["objective"] - impact["objective_no_incident"]
    impact_s = summarize(impact, ["site", "demand_level"], "incident_extra_delay")
    impact_s.to_csv(out / "E3_incident_impact.csv", index=False)
    return {"runs": df, "summary": summ, "paired": paired, "impact": impact_s}


def run(cfg: AppConfig, workers: int | None = None, predictor_path: Path | None = None) -> dict:
    best, table = tune(cfg, workers)
    train_runs = pd.concat([tune.runs, tune_other_families(cfg, best, workers, predictor_path)], ignore_index=True)
    plans = site_plans(train_runs)
    save_site_plans(cfg, plans)
    out = evaluate(cfg, best, workers, predictor_path, plans=plans)
    out.update({"best": best, "tuning": table})
    return out
