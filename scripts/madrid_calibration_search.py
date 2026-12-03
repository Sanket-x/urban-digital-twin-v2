"""Isolated signal-bottleneck experiment on the frozen Madrid microscopic candidate.

Two predeclared green-allocation changes are ranked on calibration roads only. The selected plan
is checked on two more seeds. Existing holdout roads are reported, never used for selection.
Nothing in networks/, the app or frozen milestones is written.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_audit import audit_metrics  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402
from src.simulation.sumo_env import find_sumo  # noqa: E402


def rebalance_plan(net_path: Path, base_plan: Path, calibration: pd.DataFrame,
                   strength: float, out: Path) -> int:
    """Reweight greens by calibration-road deficits, preserving phase order and clearance states."""
    if not calibration["set"].eq("calibration").all():
        raise ValueError("Only calibration roads may influence signal selection")
    if not 0 <= strength <= 1:
        raise ValueError("strength must be between zero and one")
    ratio = (calibration.observed_vph / calibration.simulated_vph.clip(lower=40)).clip(0.67, 1.5)
    weights = dict(zip(calibration.edge, 1 + strength * (ratio - 1)))
    flows = dict(zip(calibration.edge, calibration.observed_vph))
    links = {}
    for c in ET.parse(net_path).getroot().iter("connection"):
        if c.get("tl") is not None:
            links.setdefault(c.get("tl"), {}).setdefault(int(c.get("linkIndex")), set()).add(c.get("from"))
    tree = ET.parse(base_plan)
    changed = 0
    for tls in tree.getroot().iter("tlLogic"):
        tls.set("programID", f"calibration_deficit_{strength}")
        greens, factors = [], []
        for p in tls.iter("phase"):
            state = p.get("state")
            if "y" in state.lower() or not any(c in "Gg" for c in state):
                continue
            edges = {e for i, c in enumerate(state) if c in "Gg" for e in links.get(tls.get("id"), {}).get(i, set())}
            seen = sorted(e for e in edges if e in weights)
            factor = float(np.average([weights[e] for e in seen], weights=[max(flows[e], 1) for e in seen])) if seen else 1.0
            greens.append(p)
            factors.append(factor)
        if not greens or np.allclose(factors, 1):
            continue
        old = np.array([float(p.get("duration")) for p in greens])
        floor = np.array([float(p.get("minDur", 5)) for p in greens])
        budget = old.sum() - floor.sum()
        if budget <= 0:
            continue
        adjusted = np.maximum(old - floor, 1) * factors
        new = floor + budget * adjusted / adjusted.sum()
        # Integer rounding conserves the total green budget.
        rounded = np.floor(new).astype(int)
        for i in np.argsort(-(new - rounded))[:int(round(old.sum() - rounded.sum()))]:
            rounded[i] += 1
        for p, duration, previous in zip(greens, rounded, old):
            p.set("duration", str(duration))
            factor = float(p.get("maxDur", previous)) / previous
            p.set("maxDur", str(max(int(p.get("minDur", 5)) + 1, int(round(duration * factor)))))
        changed += 1
    ET.indent(tree)
    tree.write(out, encoding="utf-8", xml_declaration=True)
    return changed


def simulate(out: Path, net: Path, routes: Path, plan: Path, vtype: Path,
             targets: Path, sets: dict, seed: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    files = [net, routes, plan, vtype, targets, Path(__file__)]
    signature = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in files}
    existing = out / "result.json"
    if existing.exists():
        previous = json.loads(existing.read_text())
        if previous["inputs"] != signature or previous["seed"] != seed:
            raise ValueError(f"Refusing to overwrite a different experiment at {out}")
        return previous
    add = out / "edgedata.add.xml"
    add.write_text('<additional><edgeData id="validation" period="900" file="sim_edgedata.xml" '
                   'excludeEmpty="true"/></additional>', encoding="utf-8")
    env = find_sumo()
    command = [str(env.binary("sumo")), "-n", str(net), "-r", str(routes), "-a",
               ",".join(str(p) for p in (vtype, add, plan)), "-b", "0", "-e", "8100",
               "--time-to-teleport", "300", "--ignore-junction-blocker", "10", "--time-to-impatience", "30",
               "--collision.action", "warn", "--seed", str(seed), "--no-step-log",
               "--statistic-output", "stats.xml"]
    started = time.monotonic()
    print(f"Starting {out.name}", flush=True)
    with (out / "sumo.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=out, stdout=log, stderr=subprocess.STDOUT, timeout=3600, check=True)
    simulated = {}
    for iv in ET.parse(out / "sim_edgedata.xml").getroot().iter("interval"):
        if not 3600 <= float(iv.get("begin")) < 7200:
            continue
        for edge in iv.iter("edge"):
            eid = edge.get("id")
            simulated[eid] = simulated.get(eid, 0.0) + float(edge.get("entered", 0)) + float(edge.get("departed", 0))
    obs = pd.read_csv(targets)
    obs = obs[obs.k.between(4, 7)].groupby("edge")["count"].sum().rename("observed_vph")
    ev = obs.reset_index()
    ev["simulated_vph"] = ev.edge.map(simulated).fillna(0.0)
    ev["set"] = np.where(ev.edge.isin(sets["calibration"]), "calibration",
                         np.where(ev.edge.isin(sets["validation"]), "validation", "other"))
    ev.to_csv(out / "geh_by_edge.csv", index=False)
    stats = ET.parse(out / "stats.xml").getroot()
    vehicles, teleports = stats.find("vehicles"), stats.find("teleports")
    result = {"run": out.name, "seed": seed, "inputs": signature, "sumo_version": env.version,
              "seconds": time.monotonic() - started, "teleports": int(teleports.get("total")),
              "not_inserted": int(vehicles.get("waiting")), "loaded": int(vehicles.get("loaded")),
              "calibration": audit_metrics(ev[ev["set"] == "calibration"]),
              "validation": audit_metrics(ev[ev["set"] == "validation"])}
    existing.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Finished {out.name}: calibration {result['calibration']['geh_lt5_share']:.1%}; "
          f"{result['teleports']} teleports", flush=True)
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--out", type=Path, default=ROOT / "experiments/madrid/finalization_2026-11-16")
    args = ap.parse_args()
    if args.workers < 1:
        ap.error("--workers must be positive")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    m1 = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    m2 = ROOT / "experiments/madrid/milestones/m2_2026-11-04"
    net, routes = m1 / "network/network.net.xml", m1 / "demand/vehicles_fit2p_seed1.rou.xml"
    targets = m1 / "targets/targets.csv"
    sets = json.loads((m1 / "targets/sets.json").read_text())
    base_result = json.loads((m2 / "results/micro_search2_s1_07/result.json").read_text())
    baseline = pd.read_csv(m2 / "results/micro_search2_s1_07/geh_by_edge.csv")
    calibration = baseline[baseline["set"] == "calibration"].copy()
    # The stored settings plan is not assumed to be the best candidate: use the exact working best plan,
    # and verify its driver attributes against the frozen best setting before running.
    exact = ROOT / "experiments/madrid/micro/search2/s1_07"
    plan_path = exact / "plan.add.xml"
    vtype = exact / "vtype.add.xml"
    expected = dict(p.split("=") for p in base_result["args"]["vtype"].split(","))
    actual = ET.parse(vtype).getroot().find("vType").attrib
    if any(actual.get(k) != v for k, v in expected.items()):
        raise ValueError("Driver parameters do not match the frozen best candidate")
    protocols = {"selection": "Paired seed-1 calibration GEH pass share, then calibration MAE; no holdout selection",
                 "candidates": [0.5, 1.0], "evaluation_seeds": [2, 3], "teleport_timeout": 300,
                 "app_updates": "deferred by user", "frozen_baseline": base_result["calibration"]}
    (out / "protocol.json").write_text(json.dumps(protocols, indent=2), encoding="utf-8")
    plans = {}
    for strength in protocols["candidates"]:
        plan = out / f"plan_{strength}.add.xml"
        n = rebalance_plan(net, plan_path, calibration, strength, plan)
        plans[strength] = plan
        print(f"Candidate {strength}: changed {n} junction plans", flush=True)
    candidates = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        base_future = pool.submit(simulate, out / "baseline_seed1", net, routes, plan_path,
                                  vtype, targets, sets, 1)
        futures = {pool.submit(simulate, out / f"strength_{s}_seed1", net, routes, p, vtype, targets, sets, 1): s
                   for s, p in plans.items()}
        for future in as_completed(futures):
            candidates.append((futures[future], future.result()))
        paired_baseline = base_future.result()
        strength, selected = min(candidates, key=lambda item: (-item[1]["calibration"]["geh_lt5_share"],
                                                             item[1]["calibration"]["mae_vph"]))
        # If neither improves the training criterion, keep the baseline instead of declaring a winner.
        improved = selected["calibration"]["geh_lt5_share"] > paired_baseline["calibration"]["geh_lt5_share"]
        additional = []
        baseline_checks = []
        if improved:
            futures = [pool.submit(simulate, out / f"strength_{strength}_seed{seed}", net, routes,
                                   plans[strength], vtype, targets, sets, seed) for seed in (2, 3)]
            base_futures = [pool.submit(simulate, out / f"baseline_seed{seed}", net, routes,
                                        plan_path, vtype, targets, sets, seed) for seed in (2, 3)]
            additional = [f.result() for f in as_completed(futures)]
            baseline_checks = [f.result() for f in as_completed(base_futures)]
    report = {"protocol": protocols, "candidates": [r for _, r in candidates],
              "paired_baseline": paired_baseline, "baseline_checks": baseline_checks,
              "improved_on_selection_seed": improved, "selected_strength": strength if improved else None,
              "additional_seeds": additional, "app_model_replaced": False,
              "release_gate_passed": improved and all(r["validation"]["geh_lt5_share"] >= 0.85
                                                       for r in [selected, *additional])}
    (out / "search_results.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    report_dir = ROOT / "reports/madrid_core/validation"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "signal_search.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Calibration experiment complete; release gate {report['release_gate_passed']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
