"""Report the completed attempt to close the original 33-road validation gap."""
from __future__ import annotations

import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_followup_report import checked  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    base = ROOT / "reports/madrid_core"
    folder = base / "spatial_push"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {name: base / name / "evidence.json" for name in (
        "citywide_inputs", "citywide_prior", "endpoint_fit", "citywide_local_fit", "boundary_counter_fit",
        "citywide_sensor_fit")}
    paths["previous_sensor"] = base / "wide_sensor_fit/evidence.json"
    paths["simulation"] = base / "candidate_validation/boundary_counters/evidence.json"
    data = {name: checked(path) for name, path in paths.items()}
    for name, expected in data["citywide_inputs"]["outputs"].items():
        if sha256(ROOT / name) != expected:
            raise ValueError(f"Prepared outside counter file changed: {name}")
    simulation = data["simulation"]
    selected = next((r for r in simulation["candidates"] if r["run"] == simulation["selected"]), None)
    runs = sorted(([selected] if selected else []) + simulation["seed_checks"], key=lambda r: r["seed"])
    if not selected or len(runs) != 3 or {r["seed"] for r in runs} != {1, 2, 3}:
        raise ValueError("The selected candidate requires all three registered seeds")
    sets_path = ROOT / "experiments/madrid/milestones/m1_2026-11-03/targets/sets.json"
    target_path = sets_path.with_name("targets.csv")
    sets = json.loads(sets_path.read_text())
    if len(sets["validation"]) != 33 or len(sets["calibration"]) != 131:
        raise ValueError("The original road denominator changed")
    rows = []
    for run in runs:
        if run["scores"]["validation"]["roads"] != 33:
            raise ValueError("A simulation changed the held-out denominator")
        rows.append({"seed": run["seed"], "calibration_pass": run["scores"]["calibration"]["geh_lt5_share"],
                     "heldout_pass": run["scores"]["validation"]["geh_lt5_share"],
                     "passing_roads": round(33 * run["scores"]["validation"]["geh_lt5_share"]),
                     "collision_events": run["collision_events"], "teleports": run["teleports"],
                     "not_inserted": run["not_inserted"], "waiting_veh_h": run["peak_waiting_veh_h"]})
    computed_gate = all(r["heldout_pass"] >= .85 and r["collision_events"] == 0 for r in rows)
    if computed_gate != simulation["spatial_target_passed"]:
        raise ValueError("The simulation gate flag disagrees with its actual seed results")
    pd.DataFrame(rows).to_csv(folder / "simulation_comparison.csv", index=False)
    endpoint = data["endpoint_fit"]
    original = next(r for r in endpoint["cv"] if r["candidate"] == "original")
    boundary = data["boundary_counter_fit"]
    input_data, citywide = data["citywide_inputs"], data["citywide_prior"]
    sensor, previous_sensor = data["citywide_sensor_fit"], data["previous_sensor"]
    records = [
        {"candidate": "Original route fit", "cv_pass": original["geh_lt5_share"], "cv_mae": original["mae_vph"]},
        {"candidate": "No internal motorway endpoints", "cv_pass": endpoint["selected"]["geh_lt5_share"],
         "cv_mae": endpoint["selected"]["mae_vph"]},
        {"candidate": "Added unscored boundary counters", "cv_pass": boundary["selected"]["geh_lt5_share"],
         "cv_mae": boundary["selected"]["mae_vph"]}]
    pd.DataFrame(records).to_csv(folder / "calibration_cv.csv", index=False)
    baseline_path = base / "continuation/resume_baseline.json"
    protected = json.loads(baseline_path.read_text())["files"]
    changed = [name for name, expected in protected.items() if sha256(ROOT / name) != expected]
    if changed:
        raise ValueError(f"Protected application/model/protocol files changed: {changed}")
    tests_path = base / "validation/core_tests.xml"
    suites = list(ET.parse(tests_path).getroot().iter("testsuite"))
    checks = {"tests": sum(int(s.get("tests", 0)) for s in suites),
              "skipped": sum(int(s.get("skipped", 0)) for s in suites),
              "failed": sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)}
    checks["passed"] = checks["tests"] - checks["skipped"] - checks["failed"]
    if checks["failed"]:
        raise ValueError("Regression tests failed")
    fitted_table = base / "boundary_counter_fit/estimates.csv"
    route_counts = pd.read_csv(fitted_table)
    failures = route_counts[route_counts["set"].eq("validation") & route_counts.geh.ge(5)].copy()
    detector_path = ROOT / "experiments/madrid/milestones/m1_2026-11-03/network/detectors.csv"
    metadata = pd.read_csv(detector_path).groupby("edge").nombre.agg(lambda values: " / ".join(values.dropna().astype(str)))
    failures["detector_description"] = failures.edge.map(metadata)
    failures["route_error_direction"] = np.where(failures.estimated_vph < failures.observed_vph,
                                                 "route estimate too low", "route estimate too high")
    failures.sort_values("geh", ascending=False).to_csv(folder / "remaining_route_failures.csv", index=False)
    lines = ["# Madrid spatial validation: additional data and structural correction", "",
             "16 November 2026. Application integration stays deferred.", "",
             f"**The 85% target is {'met' if computed_gate else 'not met'}**. The unchanged criterion needs at least {math.ceil(.85 * 33)}/33 roads with GEH < 5 in every registered seed and zero collision events.",
             "The original 131 calibration roads, 33 held-out roads, observed counts, one-hour warm-up, 0.5-second time step and 300-second teleport timeout were retained.", "",
             "## What was tested", "",
             f"1. Expanded the regional stage from 174 to **{citywide['outside_reference_roads']:,} outside roads**, using {citywide['outside_reference_counters']:,} permitted counters.",
             f"   The cached official April-July ZIPs supplied {input_data['rows']:,} morning readings after excluding all core detector IDs and core-associated regional roads.",
             "   The route support remains the 2018 survey, with cached free-flow passage times. A larger counter set is not a measured vehicle OD matrix.",
             f"   Original calibration-only local CV selected regional share **{data['citywide_local_fit']['selected']['regional_share']:.0%}**; the expanded regional update was therefore not adopted.",
             f"2. Removed {endpoint['selected']['removed_routes']} routes that start or end on internal motorway/trunk segments; boundary access remains allowed. Prior mass was preserved.",
             "   The wider restriction on all major streets was also compared and not selected. These are route-endpoint assumptions, not a field survey of access points.",
             f"3. Added **{boundary['new_counter_ids']} current counters on {boundary['new_roads']} unscored boundary roads**. These roads were outside both original scored groups.",
             "   Each source detector needed at least 20 valid observations in every quarter hour. Target numbers on the original 164 roads were not changed.",
             "   Three auxiliary weights were ranked using the same five calibration folds; no held-out counts selected the weight.", "",
             "| Route fit | Calibration CV GEH pass | Calibration CV MAE (veh/h) |", "|---|---|---|"]
    for r in records:
        lines.append(f"| {r['candidate']} | {r['cv_pass']:.1%} | {r['cv_mae']:.2f} |")
    paper_share = boundary["scores"]["validation"]["geh_lt5_share"]
    lines += ["", f"Before SUMO, the selected route estimates pass **{round(33 * paper_share)}/33 roads ({paper_share:.1%})**. Better calibration-fold performance did not close the spatial gap.", "",
              "4. Tested the outside-city counters directly in the missing-road estimator, with the same six model families and five calibration folds.",
              f"   Its best calibration CV was **{sensor['selected']['geh_lt5_share']:.1%}**, versus {previous_sensor['selected']['geh_lt5_share']:.1%} for the existing smaller-area estimator. It was rejected without another route fit or simulation.",
              "   This exposes a limitation of simply adding more regional counter rows and coarser geometry; it does not establish that all uses of citywide data must fail.", "",
              "## Actual microscopic simulation", "",
              "The selected demand was tested with two signal plans. Candidate selection required zero collisions, then ranked calibration-road fit. Seeds 2 and 3 used the selected plan without retuning.", "",
              "| Seed | Calibration pass | Held-out pass | Roads passing | Collisions | Teleports | Not inserted | Waiting (veh-h) |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['seed']} | {r['calibration_pass']:.1%} | {r['heldout_pass']:.1%} | "
                     f"{r['passing_roads']}/33 | {r['collision_events']} | {r['teleports']} | {r['not_inserted']} | {r['waiting_veh_h']:.1f} |")
    lines += ["", "## Decision and remaining dependency", "",
              "No application model is replaced. Improved calibration CV is not sufficient to pass the held-out-road gate.",
              "The route estimates still disagree on unobserved movements. Further progress needs independent, compatible vehicle OD or turning-flow evidence, or another independently verified network correction.",
              "The existing 33-road set has already been inspected across development rounds; it is not a pristine final test. Any eventual success also needs fresh confirmation.",
              "The measured-data October forecasting confirmations remain valid and are separate from this simulation gap.", "",
              f"Checks: **{checks['passed']} passed, {checks['skipped']} skipped, {checks['failed']} failed**. API, API-v2, dashboard and realdata runtime test files remain excluded; the five opt-in UI tests are skipped.",
              f"All {len(protected)} protected application, point-model and frozen-protocol files remain unchanged.", "",
              "The new tests cover complete spatial indexing, outside/core-road alias exclusion, excluded-label perturbations, temporal boundaries, endpoint rules and equivalence of the matrix-free solver.", "",
              "## Reproduce", "", "```powershell",
              ".venv/Scripts/python.exe scripts/madrid_citywide_inputs.py",
              ".venv/Scripts/python.exe scripts/madrid_citywide_prior.py",
              ".venv/Scripts/python.exe scripts/madrid_endpoint_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_citywide_local_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_boundary_counter_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_candidate_validate.py --fit-folder reports/madrid_core/boundary_counter_fit --name boundary_counters",
              ".venv/Scripts/python.exe scripts/madrid_spatial_push_report.py", "```"]
    (folder / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    inputs = [*paths.values(), Path(__file__), baseline_path, tests_path, sets_path, target_path,
              fitted_table, detector_path, base / "boundary_counter_fit/new_counter_targets.csv",
              base / "citywide_sensor_fit/estimates.csv", base / "citywide_sensor_fit/crossvalidated_counts.csv"]
    report = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in inputs},
              "spatial_target_passed": computed_gate, "required_passing_roads": math.ceil(.85 * 33),
              "unchanged_heldout_roads": 33, "selected_signal_plan": simulation["selected"], "runs": rows,
              "calibration_cv_before": original["geh_lt5_share"],
              "calibration_cv_after": boundary["selected"]["geh_lt5_share"],
              "outside_roads": citywide["outside_reference_roads"],
              "outside_counters": citywide["outside_reference_counters"],
              "new_boundary_counter_roads": boundary["new_roads"],
              "regional_share_selected": data["citywide_local_fit"]["selected"]["regional_share"],
              "direct_citywide_sensor_cv": sensor["selected"]["geh_lt5_share"],
              "previous_sensor_cv": previous_sensor["selected"]["geh_lt5_share"],
              "checks": checks, "application_files_unchanged": True, "protected_files_checked": len(protected),
              "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    manifest = {p.name: sha256(p) for p in folder.iterdir() if p.is_file() and p.name != "artifact_manifest.json"}
    (folder / "artifact_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Spatial gate: {computed_gate}; actual seeds: {[r['passing_roads'] for r in rows]}/33", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
