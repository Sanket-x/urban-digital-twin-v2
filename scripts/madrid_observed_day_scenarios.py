"""Test simulated responses at two observed October morning demand levels."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.madrid_rain_match import HOLIDAYS  # noqa: E402
from scripts.madrid_scenario_stress import summarize  # noqa: E402
from src.config import load_config  # noqa: E402
from src.experiments.common import load_sites, results_frame, site_incident  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402
from src.simulation.parallel import run_many  # noqa: E402
from src.simulation.scenario import Incident, Response, Scenario  # noqa: E402


def select_days(path: Path) -> tuple[dict, int]:
    raw = pd.read_parquet(path)
    raw = raw[raw.fecha.dt.hour.eq(8) & ~raw.fecha.dt.normalize().isin(HOLIDAYS)]
    counts, _ = clean_measurements(raw, "count")
    counts["day"] = counts.fecha.dt.normalize()
    daily = counts.groupby(["id", "day"])["count"].agg(["sum", "count"])
    hourly = daily["sum"].where(daily["count"].eq(4)).unstack("id")
    reporting = hourly.notna().sum(axis=1)
    best = reporting.groupby(reporting.index.dayofweek >= 5).transform("max")
    hourly = hourly.loc[reporting.ge(.8 * best)].dropna(axis=1)
    if hourly.shape[1] < 20:
        raise ValueError("Too few counters have complete readings on all study mornings")
    total = hourly.sum(axis=1)
    is_weekend = total.index.dayofweek >= 5
    days = {}
    for kind, group in (("weekday", total[~is_weekend]), ("weekend", total[is_weekend])):
        day = (group - group.median()).abs().idxmin()
        days[kind] = {"date": str(day.date()), "detector_passages": float(group[day])}
    return days, hourly.shape[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    city = "madrid_core"
    folder = ROOT / "reports/madrid_core/completion_checks/observed_day_scenarios"
    work = ROOT / "experiments/madrid/completion_observed_days"
    folder.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    counts = ROOT / "data/processed/madrid_core_counts_october.parquet"
    config = ROOT / "config/madrid.yaml"
    network = ROOT / "networks" / city
    demand_path = network / "observed_demand.json"
    demand = json.loads(demand_path.read_text(encoding="utf-8"))
    sites = ROOT / "scenarios/incident_sites_madrid_core.yaml"
    closure = site_incident(load_sites(sites, network_id=city)[0])
    workzone = Incident(edges=closure.edges, start=closure.start, end=closure.end, kind="slowdown", speed=5.0)
    arms = {"baseline": {}, "signal_actuated": {"signal_plan": "actuated"},
            "closure_none": {"incident": closure},
            "closure_split_25": {"incident": closure, "response": Response("split", split=(.25,))},
            "workzone_slowdown": {"incident": workzone}}
    refs = {"signal_actuated": "baseline", "closure_none": "baseline",
            "closure_split_25": "closure_none", "workzone_slowdown": "baseline"}
    cfg = load_config(config, overrides={"paths": {"experiments_dir": str(work), "registry_db": str(work / "registry.sqlite"),
                                                   "synthetic_dir": str(work / "demand"), "reports_dir": str(folder)}})
    seeds = cfg.seeds["test"][:2]
    days, n_detectors = select_days(counts)
    for day in days.values():
        ratio = day["detector_passages"] / days["weekday"]["detector_passages"]
        day["simulated_demand_vph"] = round(demand["levels"]["peak"] * ratio)
    sources = (counts, config, demand_path, sites, network / "network.net.xml", network / "demand_routes.csv",
               network / "signal_plans/actuated.add.xml", Path(__file__))
    protocol = {"days": days, "detectors_complete_on_every_eligible_day": n_detectors, "seeds": list(seeds),
                "selection": ("Date nearest median detector passages for each day type, 08:00–09:00 local time. "
                              "Keep mornings with at least 80% of the best coverage for their day type, "
                              "then use their common counters."),
                "demand": "Scale nominal weekday departures by the measured relative passage ratio, keeping routes and peak shape",
                "weather": "clear preset for both days",
                "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources}}
    (folder / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    scenarios = [Scenario(name=f"{day['date']}:{arm}", network_id=city, seed=seed,
                          vehicles_per_hour=day["simulated_demand_vph"], demand_profile=demand["profiles"]["peak"],
                          demand_level="peak", demand_duration=cfg.simulation.demand_duration,
                          max_duration=cfg.simulation.max_duration, **params)
                 for day in days.values() for arm, params in arms.items() for seed in seeds]
    records = run_many(scenarios, cfg=cfg, workers=args.workers, experiment="Madrid observed day demand sensitivity",
                       on_done=lambda i, n, r: print(f"{i}/{n} {r.scenario.name} seed {r.scenario.seed}: {r.status}", flush=True))
    rows = results_frame(records)
    rows[["context", "arm"]] = rows.name.str.split(":", expand=True)
    rows.to_csv(folder / "runs.csv", index=False)
    summarize(folder, work, rows, refs)


if __name__ == "__main__":
    main()
