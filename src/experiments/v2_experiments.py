"""Version-2 experiments (docs/RESULTS.md, "Version 2").

E0b  mixed-traffic demand sweep: calibrates the peak-hour rate of the 24-hour
     "Traffic Day" for the Indian mixed fleet (same rule as E0: set ~10 % below
     the onset of stochastic breakdown).
E4   max-pressure signal control vs default / Webster / actuated (peak, 10 test seeds).
E5   ambulance green corridor: travel time with vs without signal pre-emption.
E7   weather impact: light rain, heavy rain and fog vs clear weather.
E8   detour overload: share of diverted drivers vs network delay at a closure.
E9   demand policies: odd-even, bus shift (peak hour, mixed traffic).

All comparisons are paired by seed on the held-out test seeds; nothing is tuned
on these seeds.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from src.config import AppConfig
from src.experiments.common import load_sites, paired_comparison, results_frame, site_incident, summarize
from src.simulation.parallel import run_many
from src.simulation.scenario import Emergency, Policy, Response, Scenario

log = logging.getLogger(__name__)

MIXED_SWEEP_VPH = [2500, 3000, 3500, 4000, 4500, 5000, 5500, 6000]
KEYS = ["total_delay_veh_h", "mean_travel_time_s", "throughput_veh_h", "teleports", "trips_unfinished",
        "co2_kg", "mean_network_speed_ms"]


def _out(cfg: AppConfig):
    d = cfg.paths.reports_dir / "tables"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _base(cfg: AppConfig, seed: int, name: str, **kw) -> Scenario:
    return Scenario(name=name, network_id=cfg.study_area.id, seed=seed,
                    demand_duration=cfg.simulation.demand_duration, max_duration=cfg.simulation.max_duration,
                    **kw)


def _summary(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    return pd.concat([summarize(df, by, k).assign(metric=k) for k in KEYS if k in df.columns], ignore_index=True)


# -------------------------------------------------------------------- E0b
def mixed_sweep(cfg: AppConfig, workers: int | None = None) -> pd.DataFrame:
    seeds = cfg.seeds["test"]
    scen = [_base(cfg, s, f"E0b mixed sweep {v} s{s}", vehicles_per_hour=v, demand_profile="peaked",
                  vehicle_mix="india_mixed") for v in MIXED_SWEEP_VPH for s in seeds]
    df = results_frame(run_many(scen, cfg=cfg, workers=workers, experiment="E0b-mixed-sweep"))
    # same breakdown rule as the car-only sweep E0: a run with >= 10 teleports has broken down (gridlock)
    df["breakdown"] = df["teleports"] >= 10
    df["unfinished_over_2pct"] = df["trips_unfinished"] > 0.02 * df["vehicles_loaded"]
    out = _out(cfg)
    df.to_csv(out / "E0b_mixed_sweep_runs.csv", index=False)
    tab = _summary(df, ["vehicles_per_hour"])
    br = df.groupby("vehicles_per_hour")["breakdown"].agg(["sum", "count"]).reset_index()
    br.columns = ["vehicles_per_hour", "breakdown_runs", "runs"]
    tab = tab.merge(br, on="vehicles_per_hour")
    tab.to_csv(out / "E0b_mixed_sweep_summary.csv", index=False)
    return tab


# --------------------------------------------------------------------- E4
MP_GRID = {"min_green": [7, 10, 15, 20], "period": [1, 5, 10], "threshold": [0, 2, 5]}


def max_pressure_tune(cfg: AppConfig, workers: int | None = None) -> pd.DataFrame:
    """Select the max-pressure settings on the TRAINING seeds (peak) by the mean objective J."""
    from src.experiments.common import level_scenario
    from src.optimization.signals import plan_objective

    seeds = cfg.seeds["train"]
    plans = [f"max_pressure_g{g}_p{p}_t{t}" for g in MP_GRID["min_green"] for p in MP_GRID["period"]
             for t in MP_GRID["threshold"]]
    scen = [level_scenario(cfg, "peak", s, name=f"E4 tune {pl} s{s}", signal_plan=pl) for pl in plans for s in seeds]
    scen += [level_scenario(cfg, "peak", s, name=f"E4 tune default s{s}") for s in seeds]
    df = results_frame(run_many(scen, cfg=cfg, workers=workers, experiment="E4-max-pressure-tuning",
                                role_fn=lambda sc: sc.signal_plan))
    df["objective"] = [plan_objective(r, 300.0) for r in df.to_dict("records")]
    tab = (df.groupby("signal_plan").agg(mean_objective=("objective", "mean"), worst_objective=("objective", "max"),
                                         teleports=("teleports", "sum"), runs=("objective", "size"))
           .reset_index().sort_values("mean_objective"))
    tab.to_csv(_out(cfg) / "E4_max_pressure_tuning.csv", index=False)
    return tab


def max_pressure(cfg: AppConfig, workers: int | None = None) -> dict[str, pd.DataFrame]:
    from src.experiments.common import level_scenario
    from src.optimization.signals import plan_objective

    seeds = cfg.seeds["test"]
    tune = _out(cfg) / "E4_max_pressure_tuning.csv"
    if not tune.exists():
        max_pressure_tune(cfg, workers)
    tuned = pd.read_csv(tune)
    tuned = tuned[tuned["signal_plan"] != "default"].iloc[0]["signal_plan"]   # selected on training seeds
    plans = ["default", "webster", "actuated", tuned]
    scen = [level_scenario(cfg, lvl, s, name=f"E4 {p} {lvl} s{s}", signal_plan=p)
            for p in plans for lvl in ("medium", "peak") for s in seeds]
    df = results_frame(run_many(scen, cfg=cfg, workers=workers, experiment="E4-max-pressure",
                                role_fn=lambda sc: sc.signal_plan))
    df["tuned_setting"] = tuned
    df["signal_plan"] = df["signal_plan"].replace({tuned: "max_pressure"})
    df["objective"] = [plan_objective(r, 300.0) for r in df.to_dict("records")]
    out = _out(cfg)
    df.to_csv(out / "E4_max_pressure_runs.csv", index=False)
    paired = paired_comparison(df, ["demand_level"], "signal_plan", "default", "objective")
    vs_act = paired_comparison(df[df["signal_plan"].isin(["actuated", "max_pressure"])], ["demand_level"],
                               "signal_plan", "actuated", "objective")
    paired.to_csv(out / "E4_max_pressure_paired.csv", index=False)
    vs_act.to_csv(out / "E4_max_pressure_vs_actuated.csv", index=False)
    return {"runs": df, "paired": paired, "vs_actuated": vs_act}


# --------------------------------------------------------------------- E5
AMBULANCE_ORIGIN = "1224011864"          # next to the Pari Chowk metro station
AMBULANCE_DEPART = 1500                  # 25 min into the peak hour


def ambulance_trips(cfg: AppConfig) -> list[tuple[str, str, str]]:
    """(label, origin edge, destination edge) of hospital trips that pass at least two signals."""
    import sumolib

    from src.data.network import network_graph
    from src.data.pois import load_pois
    from src.simulation.routing import EdgeRouter

    net = sumolib.net.readNet(str(cfg.network_dir(cfg.study_area.id) / "network.net.xml"), withPrograms=True)
    router = EdgeRouter(network_graph(net))
    controlled = {c[0].getEdge().getID() for t in net.getTrafficLights() for c in t.getConnections()}
    origins = [AMBULANCE_ORIGIN] + [p["edges"][0] for p in load_pois(cfg) if p["kind"] == "metro"]
    trips = []
    for p in load_pois(cfg):
        if p["kind"] != "hospital":
            continue
        best = None
        for o in origins:
            for d in p["edges"]:
                path = router.shortest_path(o, d)
                if path and sum(e in controlled for e in path) >= 2:
                    length = sum(router.g.nodes[e]["length"] for e in path)
                    if best is None or length > best[0]:
                        best = (length, o, d)
        if best:
            trips.append((p["name"], best[1], best[2]))
    return trips


def ambulance(cfg: AppConfig, workers: int | None = None) -> dict[str, pd.DataFrame]:
    from src.experiments.common import level_scenario

    seeds = cfg.seeds["test"]
    trips = ambulance_trips(cfg)
    scen = []
    for label, o, d in trips:
        for pre in (False, True):
            for s in seeds:
                scen.append(level_scenario(cfg, "peak", s, name=f"E5 {'corridor' if pre else 'normal'} {label[:30]} s{s}",
                                           emergency=Emergency(o, d, AMBULANCE_DEPART, pre)))
    res = run_many(scen, cfg=cfg, workers=workers, experiment="E5-ambulance",
                   role_fn=lambda sc: "corridor" if sc.emergency.preemption else "normal")
    df = results_frame(res)
    df["hospital"] = [next(lbl for lbl, o, d in trips if (o, d) == (r.scenario.emergency.origin, r.scenario.emergency.destination))
                      for r in res]
    df["arm"] = ["corridor" if r.scenario.emergency.preemption else "normal" for r in res]
    out = _out(cfg)
    df.to_csv(out / "E5_ambulance_runs.csv", index=False)
    paired = pd.concat([paired_comparison(df, ["hospital"], "arm", "normal", m).assign(metric=m)
                        for m in ("ambulance_travel_time_s", "total_delay_veh_h")], ignore_index=True)
    paired.to_csv(out / "E5_ambulance_paired.csv", index=False)
    return {"runs": df, "paired": paired}


# --------------------------------------------------------------------- E7
def weather(cfg: AppConfig, workers: int | None = None) -> dict[str, pd.DataFrame]:
    from src.experiments.common import level_scenario

    seeds = cfg.seeds["test"]
    scen = [level_scenario(cfg, lvl, s, name=f"E7 {w} {lvl} s{s}", weather=w)
            for w in ("clear", "light_rain", "heavy_rain", "fog") for lvl in ("medium", "peak") for s in seeds]
    res = run_many(scen, cfg=cfg, workers=workers, experiment="E7-weather", role_fn=lambda sc: sc.weather)
    # Clear-weather runs cached from E0 predate the emission outputs: re-simulate them (SUMO is
    # deterministic and the emission device does not change dynamics, so only CO2 is added).
    stale = [i for i, r in enumerate(res) if "co2_kg" not in r.metrics]
    if stale:
        fresh = run_many([scen[i] for i in stale], cfg=cfg, workers=workers, experiment="E7-weather",
                         role_fn=lambda sc: sc.weather, force=True)
        for i, r in zip(stale, fresh):
            res[i] = r
    df = results_frame(res)
    df["weather"] = [r.scenario.weather for r in res]
    out = _out(cfg)
    df.to_csv(out / "E7_weather_runs.csv", index=False)
    paired = pd.concat([paired_comparison(df, ["demand_level"], "weather", "clear", m).assign(metric=m)
                        for m in ("total_delay_veh_h", "mean_travel_time_s", "co2_kg")], ignore_index=True)
    paired.to_csv(out / "E7_weather_paired.csv", index=False)
    return {"runs": df, "paired": paired}


# --------------------------------------------------------------------- E8
def detour_overload(cfg: AppConfig, workers: int | None = None, shares=(0.0, 0.25, 0.5, 0.75, 1.0)
                    ) -> dict[str, pd.DataFrame]:
    """Share of affected drivers sent to the best detour vs network delay ("what if everyone detours?")."""
    from src.experiments.common import level_scenario

    seeds = cfg.seeds["test"]
    scen = []
    for site in load_sites():
        for lvl in ("medium", "peak"):
            for s in seeds:
                for sh in shares:
                    resp = Response("none") if sh == 0 else Response("split", split=(sh,))
                    scen.append(level_scenario(cfg, lvl, s, name=f"E8 {site['id']} {lvl} share{sh} s{s}",
                                               incident=site_incident(site), response=resp))
    res = run_many(scen, cfg=cfg, workers=workers, experiment="E8-detour-overload",
                   role_fn=lambda sc: f"share{sc.response.split[0] if sc.response.split else 0.0}")
    df = results_frame(res)
    sites = {str(s["edge"]): s["id"] for s in load_sites()}
    df["site"] = df["incident_edge"].map(sites)
    df["share"] = [r.scenario.response.split[0] if r.scenario.response.split else 0.0 for r in res]
    out = _out(cfg)
    df.to_csv(out / "E8_detour_overload_runs.csv", index=False)
    summ = summarize(df, ["site", "demand_level", "share"], "total_delay_veh_h")
    summ.to_csv(out / "E8_detour_overload_summary.csv", index=False)
    df["arm"] = df["share"].map(lambda v: f"share{v}")
    paired = paired_comparison(df, ["site", "demand_level"], "arm", "share0.0", "total_delay_veh_h")
    paired.to_csv(out / "E8_detour_overload_paired.csv", index=False)
    return {"runs": df, "summary": summ, "paired": paired}


# --------------------------------------------------------------------- E9
def policies(cfg: AppConfig, workers: int | None = None) -> dict[str, pd.DataFrame]:
    seeds = cfg.seeds["test"]
    peak = cfg.traffic_day.peak_vph["india_mixed"]
    arms = {"none": None, "odd_even_30": Policy(odd_even=0.3), "bus_shift_20": Policy(bus_shift=0.2)}
    scen = [_base(cfg, s, f"E9 {a} s{s}", vehicles_per_hour=peak, demand_profile="peaked",
                  vehicle_mix="india_mixed", policy=p) for a, p in arms.items() for s in seeds]
    res = run_many(scen, cfg=cfg, workers=workers, experiment="E9-policies")
    df = results_frame(res)
    inv = {v: k for k, v in arms.items() if v is not None}
    df["arm"] = [inv.get(r.scenario.policy, "none") for r in res]
    df["group"] = "peak_mixed"
    out = _out(cfg)
    df.to_csv(out / "E9_policies_runs.csv", index=False)
    paired = pd.concat([paired_comparison(df, ["group"], "arm", "none", m).assign(metric=m)
                        for m in ("total_delay_veh_h", "mean_travel_time_s", "co2_kg")], ignore_index=True)
    paired.to_csv(out / "E9_policies_paired.csv", index=False)
    return {"runs": df, "paired": paired}


def summarize_sweep(tab: pd.DataFrame) -> str:
    rows = tab[tab["metric"] == "total_delay_veh_h"].sort_values("vehicles_per_hour")
    return "\n".join(f"{int(r.vehicles_per_hour)} veh/h: delay {r['mean']:.1f} veh·h, breakdown "
                     f"{int(r.breakdown_runs)}/{int(r.runs)}" for _, r in rows.iterrows())


__all__ = ["mixed_sweep", "max_pressure", "ambulance", "weather", "detour_overload", "policies", "np"]


# -------------------------------------------------------------------- E10
def playbook_roads(cfg: AppConfig, workers: int | None = None, n_roads: int = 12):
    """The busiest roads at peak (E10 candidates): network, reference runs, flow score, edge ids."""
    import sumolib

    from src.data.network import NET_FILE
    from src.experiments.common import level_scenario

    seeds = cfg.seeds["test"][:3]
    net = sumolib.net.readNet(str(cfg.network_dir(cfg.study_area.id) / NET_FILE), withInternal=False)
    roundabout = {e if isinstance(e, str) else e.getID() for r in net.getRoundabouts() for e in r.getEdges()}
    ref = run_many([level_scenario(cfg, "peak", s, name=f"E0 peak s{s}") for s in seeds], cfg=cfg, workers=workers,
                   experiment="E10-playbook", role_fn=lambda sc: "reference")
    flows = []
    for r in ref:
        es = pd.read_parquet(r.output_dir / "edge_states.parquet")
        w = es[(es["t"] > 1200) & (es["t"] <= 3000)]
        g = w.groupby("edge")
        flows.append(g["mean_veh"].mean() * g["mean_speed"].mean().fillna(0))
    score = pd.concat(flows, axis=1).mean(axis=1)
    cand, seen = [], set()
    for e in score.sort_values(ascending=False).index:
        E = net.getEdge(e)
        base = e.lstrip("-").split("#")[0]
        if e in roundabout or E.getLength() < 80 or E.getType().startswith("highway.motorway") or base in seen:
            continue
        seen.add(base)
        cand.append(e)
        if len(cand) >= n_roads:
            break
    return net, ref, score, cand


def playbook(cfg: AppConfig, workers: int | None = None, n_roads: int = 12,
             predictor_path=None) -> pd.DataFrame:
    """Incident playbook: for the busiest roads, which response works best if the road closes at peak?

    Exploratory (3 test seeds; options are ranked on the seeds they are shown for). The Control Room
    re-runs any road on more seeds before acting. With ``predictor_path`` (a forecasting model of
    this network) ML-predictive rerouting is one more option.
    """
    from src.experiments.common import level_scenario
    from src.simulation.scenario import Incident

    seeds = cfg.seeds["test"][:3]
    net, ref, score, cand = playbook_roads(cfg, workers, n_roads)
    tune = cfg.paths.reports_dir / "tables" / "E3_tuning_grid.csv"
    b = pd.read_csv(tune).sort_values("mean_ratio").iloc[0] if tune.exists() else None
    dyn = Response("dynamic", float(b["compliance"]), int(b["period"]), float(b["min_gain"])) if b is not None \
        else Response("dynamic", 0.75, 180, 0.1)
    options = {"none": (Response("none"), "default"), "broadcast": (Response("broadcast"), "default"),
               "congestion_aware": (dyn, "default"), "split_50": (Response("split", split=(0.5,)), "default"),
               "actuated_signals": (Response("none"), "actuated")}
    if predictor_path is not None:
        options["ml_predictive"] = (Response("predictive", dyn.compliance, dyn.period, dyn.min_gain), "default")
    scen = []
    for e in cand:
        for opt, (resp, plan) in options.items():
            for s in seeds:
                scen.append(level_scenario(cfg, "peak", s, name=f"E10 {opt} {e[:24]} s{s}", signal_plan=plan,
                                           incident=Incident((e,), 600, 2400), response=resp))
    res = run_many(scen, cfg=cfg, workers=workers, experiment="E10-playbook", role_fn=lambda sc: sc.response.name,
                   predictor_path=predictor_path)
    df = results_frame(res)
    df["option"] = [next(k for k, (rp, pl) in options.items() if rp == r.scenario.response and pl == r.scenario.signal_plan)
                    for r in res]
    df.to_csv(_out(cfg) / "E10_playbook_runs.csv", index=False)
    ref_delay = float(np.mean([r.metrics["total_delay_veh_h"] for r in ref]))
    rows = []
    for e in cand:
        g = df[df["incident_edge"] == e].groupby("option")
        mean = g["total_delay_veh_h"].mean()
        strand = g["stranded_trips"].mean()
        none = float(mean["none"])
        # Abandoned (stranded) trips leave the network and their delay is not counted, so an option may
        # look cheap only because it strands more drivers. Eligible options strand at most 5 trips (or
        # 10 %) more than the best option; the lowest delay among them is recommended.
        eligible = strand[strand <= strand.min() + max(5.0, 0.1 * strand.min())].index
        best = mean[eligible].idxmin()
        reroutes = [o for o in ("broadcast", "congestion_aware", "split_50", "ml_predictive") if o in mean]
        E = net.getEdge(e)
        rows.append({"edge": e, "name": E.getName() or E.getType().replace("highway.", ""),
                     "peak_flow_score": float(score[e]), "incident_extra_delay_veh_h": none - ref_delay,
                     **{f"delay_{o}": float(v) for o, v in mean.items()},
                     **{f"stranded_{o}": float(v) for o, v in strand.items()},
                     "best_option": best, "best_by_delay_only": mean.idxmin(),
                     "best_vs_none_pct": 100 * (float(mean[best]) - none) / none,
                     "best_vs_none_stranded": float(strand[best] - strand["none"]),
                     "reroute_harmful": bool("none" in eligible and all(mean[o] > 1.05 * none for o in reroutes)),
                     "seeds": len(seeds)})
    tab = pd.DataFrame(rows).sort_values("incident_extra_delay_veh_h", ascending=False)
    tab.to_csv(_out(cfg) / "E10_playbook.csv", index=False)
    return tab
