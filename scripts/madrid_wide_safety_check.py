"""Check conservative driver settings on the fixed wider-sensor route and signal candidate."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_micro_runner import run  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    source = ROOT / "reports/madrid_core/wide_route_validation/evidence.json"
    evidence = json.loads(source.read_text())
    selected = next(r for r in evidence["candidates"] if r["run"] == evidence["selected"])
    for path, digest in selected["inputs"].items():
        if sha256(ROOT / path) != digest:
            raise ValueError("Original microscopic candidate no longer matches its recorded inputs")
    net = ROOT / "experiments/madrid/merge_2026-11-16/candidate.net.xml"
    routes = ROOT / "experiments/madrid/wide_route_validation_2026-11-16/vehicles.rou.xml"
    plan = ROOT / "experiments/madrid/micro/search2/s1_07/plan.add.xml"
    if evidence["selected"] != "original":
        raise ValueError("This registered safety experiment expects the calibration-selected original plan")
    folder = ROOT / "reports/madrid_core/wide_safety_check"
    out = ROOT / "experiments/madrid/wide_safety_2026-11-16"
    folder.mkdir(parents=True, exist_ok=True)
    trials = [("tau12", {"tau": 1.2, "sigma": 0}), ("tau15", {"tau": 1.5, "sigma": 0}),
              ("tau12_sigma03", {"tau": 1.2, "sigma": .3})]
    protocol = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (Path(__file__), source, net, routes, plan)},
                "trials": trials, "selection": "Zero collisions, then calibration-road GEH share and MAE",
                "heldout_labels_used_for_selection": False, "repeat_seeds": [2, 3],
                "all_other_settings_fixed": selected["parameters"], "app_model_replaced": False}
    pfile = folder / "protocol.json"
    if pfile.exists() and json.loads(pfile.read_text())["inputs"] != protocol["inputs"]:
        raise ValueError("Registered safety experiment inputs changed")
    pfile.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    results, checks = [], []
    params = {name: {**selected["parameters"], **changes} for name, changes in trials}
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(run, net, routes, plan, parameters, out / name) for name, parameters in params.items()]
        for future in as_completed(futures):
            results.append(future.result())
            (folder / "checkpoint.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        eligible = [r for r in results if r["collision_events"] == 0]
        chosen = min(eligible, key=lambda r: (-r["scores"]["calibration"]["geh_lt5_share"],
                                             r["scores"]["calibration"]["mae_vph"])) if eligible else None
        (folder / "selection.json").write_text(json.dumps(chosen, indent=2), encoding="utf-8")
        if chosen:
            futures = [executor.submit(run, net, routes, plan, params[chosen["run"]],
                                       out / f"{chosen['run']}_seed{seed}", seed) for seed in (2, 3)]
            checks = [f.result() for f in as_completed(futures)]
    scored = [chosen, *checks] if chosen else []
    report = {"protocol": protocol, "candidates": results, "selected": chosen["run"] if chosen else None,
              "seed_checks": checks, "all_seeds_collision_free": bool(scored and all(r["collision_events"] == 0 for r in scored)),
              "spatial_target_passed": bool(scored and all(r["scores"]["validation"]["geh_lt5_share"] >= .85 and
                                                          r["collision_events"] == 0 for r in scored)),
              "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps({"selected": report["selected"], "collision_free": report["all_seeds_collision_free"],
                      "spatial_target_passed": report["spatial_target_passed"],
                      "heldout": [r["scores"]["validation"]["geh_lt5_share"] for r in scored]}, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
