"""Isolated Madrid baseline, closure, detour, work-zone and weather sensitivity runs."""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from src.config import load_config  # noqa: E402
from src.experiments.common import load_sites, results_frame, site_incident  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.simulation.parallel import run_many  # noqa: E402
from src.simulation.scenario import Incident, Response, Scenario  # noqa: E402


def summarize(folder: Path, work: Path, df: pd.DataFrame, comparators: dict[str, str]) -> None:
    if not df.status.eq("ok").all():
        raise RuntimeError("At least one scenario failed. Inspect runs.csv and the run output directories.")
    df["unserved"] = df["vehicles_loaded"] - df["trips_completed"]
    df["collisions"] = [int(ET.parse(work / "runs" / rid / "statistics.xml").getroot().find("safety").attrib["collisions"])
                        for rid in df.run_id]
    df[["context", "arm", "seed", "run_id", "vehicles_loaded", "unserved", "teleports", "collisions"]].to_csv(
        folder / "run_quality.csv", index=False)
    rows = []
    for arm, reference in comparators.items():
        pair = df[df.arm.eq(arm)].merge(df[df.arm.eq(reference)], on=["context", "seed"],
                                        suffixes=("", "_ref"), validate="one_to_one")
        pair["baseline_arm"] = reference
        if not pair.vehicles_loaded.eq(pair.vehicles_loaded_ref).all():
            raise ValueError("Paired scenarios loaded different numbers of vehicles")
        pair["delay_change_veh_h"] = pair.total_delay_veh_h - pair.total_delay_veh_h_ref
        pair["unserved_change"] = pair.unserved - pair.unserved_ref
        pair["teleport_change"] = pair.teleports - pair.teleports_ref
        pair["improved"] = pair.delay_change_veh_h.lt(0) & pair.unserved_change.le(0)
        rows.append(pair[["arm", "baseline_arm", "context", "seed", "delay_change_veh_h", "unserved_change",
                          "teleport_change", "collisions", "collisions_ref", "improved"]])
    paired = pd.concat(rows, ignore_index=True)
    paired.to_csv(folder / "paired.csv", index=False)
    summary = paired.groupby("arm").agg(comparisons=("improved", "size"), wins=("improved", "sum"),
                                        mean_delay_change_veh_h=("delay_change_veh_h", "mean"),
                                        worst_delay_change_veh_h=("delay_change_veh_h", "max"),
                                        largest_unserved_increase=("unserved_change", "max"),
                                        collision_events=("collisions", "sum"))
    summary.to_csv(folder / "reliability.csv")
    (folder / "summary_provenance.json").write_text(json.dumps({
        "protocol_sha256": sha256(folder / "protocol.json"), "runs_sha256": sha256(folder / "runs.csv"),
        "analysis_script_sha256": sha256(Path(__file__)), "runs": len(df), "comparisons": len(paired),
    }, indent=2) + "\n", encoding="utf-8")
    print(summary.to_string(), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--summarize-only", action="store_true", help="Verify and summarize already generated runs")
    args = parser.parse_args()
    folder = ROOT / "reports/madrid_core/scenario_stress"
    work = ROOT / "experiments/madrid/scenario_stress"
    folder.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    city = "madrid_core"
    network = ROOT / "networks" / city
    path = network / "observed_demand.json"
    demand = json.loads(path.read_text(encoding="utf-8"))
    config = ROOT / "config/madrid.yaml"
    cfg = load_config(config, overrides={"paths": {
        "experiments_dir": str(work), "registry_db": str(work / "registry.sqlite"),
        "synthetic_dir": str(work / "demand"), "reports_dir": str(folder),
    }})
    sites_path = ROOT / "scenarios/incident_sites_madrid_core.yaml"
    site = load_sites(sites_path, network_id=city)[0]
    closure = site_incident(site)
    workzone = Incident(edges=closure.edges, start=closure.start, end=closure.end, kind="slowdown", speed=5.0)
    contexts = {"clear": (1., "clear"), "demand_plus_10": (1.10, "clear"),
                "demand_plus_20": (1.20, "clear"), "light_rain": (1., "light_rain"),
                "heavy_rain": (1., "heavy_rain")}
    arms = {
        "baseline": {}, "signal_actuated": {"signal_plan": "actuated"},
        "closure_none": {"incident": closure},
        "closure_broadcast": {"incident": closure, "response": Response("broadcast")},
        "closure_split_25": {"incident": closure, "response": Response("split", split=(.25,))},
        "closure_split_50": {"incident": closure, "response": Response("split", split=(.50,))},
        "closure_split_75": {"incident": closure, "response": Response("split", split=(.75,))},
        "closure_split_100": {"incident": closure, "response": Response("split", split=(1.,))},
        "workzone_slowdown": {"incident": workzone},
    }
    comparators = {arm: "closure_none" if arm.startswith("closure_") and arm != "closure_none" else "baseline"
                   for arm in arms if arm != "baseline"}
    seeds = tuple(cfg.seeds["test"][:3])
    if args.summarize_only:
        df = pd.read_csv(folder / "runs.csv")
        seen = set(df[["context", "arm", "seed"]].itertuples(index=False, name=None))
        required = {(context, arm, seed) for context in contexts for arm in arms for seed in seeds}
        if seen != required or len(df) != len(required):
            raise ValueError("Run table does not contain every registered case exactly once")
        summarize(folder, work, df, comparators)
        return
    sources = [Path(__file__), config, sites_path, path, network / "network.net.xml",
               network / "demand_routes.csv", network / "signal_plans/actuated.add.xml",
               ROOT / "src/simulation/runner.py", ROOT / "src/data/demand.py",
               ROOT / "src/simulation/vtypes.py", ROOT / "config/weather_calibration.json"]
    protocol = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in sources},
                "seeds": seeds, "contexts": contexts, "site": site, "nominal_vph": demand["levels"]["peak"],
                "network_calibrated": demand["calibrated"], "weather": "Presets, no measured wet-hour calibration",
                "comparison": "Same context and seed; delay improves and unserved trips do not increase"}
    protocol_path = folder / "protocol.json"
    if protocol_path.exists() and json.loads(protocol_path.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Inputs changed. Use a fresh experiment output directory.")
    protocol_path.write_text(json.dumps(protocol, indent=2, ensure_ascii=False), encoding="utf-8")
    scenarios = [Scenario(name=f"{context}:{arm}", network_id=city, seed=seed,
                          vehicles_per_hour=round(demand["levels"]["peak"] * factor),
                          demand_profile=demand["profiles"]["peak"], demand_level="peak",
                          demand_duration=cfg.simulation.demand_duration, max_duration=cfg.simulation.max_duration,
                          weather=weather, **params)
                 for context, (factor, weather) in contexts.items() for arm, params in arms.items() for seed in seeds]
    runs = run_many(scenarios, cfg=cfg, workers=args.workers, experiment="Madrid scenario stress",
                    on_done=lambda i, n, r: print(f"{i}/{n} {r.scenario.name} seed {r.scenario.seed}: {r.status}", flush=True))
    df = results_frame(runs)
    df[["context", "arm"]] = df.name.str.split(":", expand=True)
    df.to_csv(folder / "runs.csv", index=False)
    summarize(folder, work, df, comparators)


if __name__ == "__main__":
    main()
