"""Summarize the isolated OD/movement retry with the original simulation gate intact."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.madrid_followup_report import checked  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    base = ROOT / "reports/madrid_core"
    folder = base / "structural_retry"
    paths = {"grouping": folder / "evidence.json", "movement": base / "movement_fit/evidence.json",
             "simulation": base / "candidate_validation/movement_counts/evidence.json"}
    data = {name: checked(path) for name, path in paths.items()}
    simulation = data["simulation"]
    selected = next((r for r in simulation["candidates"] if r["run"] == simulation["selected"]), None)
    runs = sorted(([selected] if selected else []) + simulation["seed_checks"], key=lambda r: r["seed"])
    if selected and {r["seed"] for r in runs} != {1, 2, 3}:
        raise ValueError("Selected candidate needs all three seed results")
    sets_path = ROOT / "experiments/madrid/milestones/m1_2026-11-03/targets/sets.json"
    sets = json.loads(sets_path.read_text())
    if len(sets["validation"]) != 33 or len(sets["calibration"]) != 131:
        raise ValueError("Original road groups changed")
    rows, tables = [], []
    for run in runs:
        run_path = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts" / run["run"]
        table_path = run_path / "geh_by_edge.csv"
        table = pd.read_csv(table_path)
        held = table[table["set"].eq("validation")].copy()
        if set(held.edge) != set(sets["validation"]):
            raise ValueError("A simulation changed scored roads")
        passed = int(held.geh.lt(5).sum())
        if abs(passed / 33 - run["scores"]["validation"]["geh_lt5_share"]) > 1e-12:
            raise ValueError("Saved pass rate disagrees with per-road results")
        rows.append({"seed": run["seed"], "calibration_pass": run["scores"]["calibration"]["geh_lt5_share"],
                     "heldout_pass": passed / 33, "passing_roads": passed, "collisions": run["collision_events"],
                     "teleports": run["teleports"], "not_inserted": run["not_inserted"],
                     "waiting_veh_h": run["peak_waiting_veh_h"]})
        held["seed"] = run["seed"]
        tables.append(held)
        paths[f"seed{run['seed']}_roads"] = table_path
    gate = len(rows) == 3 and all(r["passing_roads"] >= math.ceil(.85 * 33) and r["collisions"] == 0 for r in rows)
    if gate != simulation["spatial_target_passed"]:
        raise ValueError("Gate disagrees with simulation evidence")
    pd.DataFrame(rows).to_csv(folder / "simulation_comparison.csv", index=False)
    if tables:
        pd.concat(tables, ignore_index=True).to_csv(folder / "heldout_by_seed.csv", index=False)
    protected_path = base / "continuation/resume_baseline.json"
    protected = json.loads(protected_path.read_text())["files"]
    changed = [name for name, expected in protected.items() if sha256(ROOT / name) != expected]
    if changed:
        raise ValueError(f"Protected files changed: {changed}")
    checks_path = folder / "checks.json"
    checks = json.loads(checks_path.read_text())
    if checks["exit_code"] or checks["failed"]:
        raise ValueError("Regression checks failed")
    for name, expected in checks["new_files"].items():
        if sha256(ROOT / name) != expected:
            raise ValueError(f"Source changed after regression checks: {name}")
    grouping, movement = data["grouping"], data["movement"]
    lines = ["# Madrid validation retry: route consistency and movement counters", "",
             "17 November 2026. Application integration remains deferred.", "",
             f"**85% gate: {'passed' if gate else 'not met'}.** The original rule requires at least 29/33 held-out roads with GEH < 5 on every registered seed, with zero collision events.",
             "All original road groups, observed targets and total-edge-flow scores are unchanged. Warm-up remains 60 minutes, time step 0.5 seconds and teleport timeout 300 seconds.", "",
             "## Measurement audit", "",
             "Source descriptions identify movement-specific counters on three calibration roads and one held-out road. The old edge average can mix different movements or a turn with an unqualified counter.",
             "This supports a measurement-operator hypothesis; the precise lane coverage has not been verified in the field.", "",
             "| Road | Source detector IDs | Description issue | Treatment |", "|---|---|---|---|",
             "| -282463898#0 | 5592, 11350 | Straight and turn to Santa Maria Magdalena averaged | Separate calibration movement constraints |",
             "| 255327663#5 | 4626 | Explicit left turn to Eugenio Salazar | Calibration turn constraint |",
             "| 44334522#1 | 5545, 5575 | E-S turn and unqualified counter averaged | Two calibration-only coverage hypotheses |",
             "| 355507708#1 | 3912, 11352 | Unqualified counter and left turn to Alfonso XIII averaged | Held-out scoring untouched; flagged for verification |", "",
             "The five individual calibration targets reproduce the three original road averages exactly. Their source readings were filtered to calibration detector IDs before movement targets were computed.",
             "For example, the Alfonso XIII straight and turn counters are 587.250 and 475.625 veh/h. The frozen average is 531.438 veh/h; if these are disjoint movements, their combined flow is 1,062.875 veh/h. Treating their average as the whole-road flow therefore imposes a different physical quantity.",
             "Movement incidence counts legal contiguous route passages; the original road-level scoring is retained, so this correction cannot create a pass by changing the denominator or target.", "",
             "## Calibration-only experiments", "",
             "Four route models preserve prior route shares inside independent, exact directed OD, 250m endpoint or 500m endpoint groups. Boundary portals retain exact edge identity and direction.",
             "Each was tested with and without removing the three ambiguous roads from direct fitting. Every road remained in cross-validation scoring. Existing pseudo-count predictions were unchanged, so quarantine did not remove all indirect influence of those references.", "",
             "| Route grouping | Direct ambiguous constraints removed | Calibration CV GEH pass | CV MAE (veh/h) |", "|---|---|---|---|"]
    for r in grouping["cv"]:
        lines.append(f"| {r['mode']} | {r['quarantine_turn_counters']} | {r['geh_lt5_share']:.1%} | {r['mae_vph']:.2f} |")
    lines += ["", "No grouping/quarantine candidate beat the reproduced control; that family was rejected before new simulation.",
              "Separate movement constraints were then compared. An unqualified counter was tested as total traffic or straight traffic; this ambiguity was selected using calibration folds only.", "",
              "| Movement model | Calibration CV GEH pass | CV MAE (veh/h) |", "|---|---|---|"]
    for r in movement["cv"]:
        lines.append(f"| {r['candidate']} | {r['geh_lt5_share']:.1%} | {r['mae_vph']:.2f} |")
    lines += ["", "All folds converged. The total-traffic interpretation tied the baseline pass rate and slightly reduced MAE, so the registered tie-break selected it for SUMO.",
              f"Its fitted route counts pass {round(33 * movement['scores']['validation']['geh_lt5_share'])}/33 held-out roads before simulation. This is an estimate, not an actual simulation result.", "",
              "## Actual SUMO results", "",
              "Two signal plans were evaluated on seed 1. Selection required zero collisions, then calibration-road fit. The selected plan was repeated on seeds 2 and 3 without retuning.", "",
              "| Seed | Calibration pass | Held-out pass | Roads passing | Collisions | Teleports | Not inserted | Waiting (veh-h) |",
              "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['seed']} | {r['calibration_pass']:.1%} | {r['heldout_pass']:.1%} | {r['passing_roads']}/33 | "
                     f"{r['collisions']} | {r['teleports']} | {r['not_inserted']} | {r['waiting_veh_h']:.1f} |")
    lines += ["", f"Selected signal plan: **{simulation['selected']}**."]
    for r in simulation["candidates"]:
        if r["run"] != simulation["selected"]:
            lines.append(f"The other plan ({r['run']}) had {r['collision_events']} collision events, "
                         f"{r['scores']['calibration']['geh_lt5_share']:.1%} calibration pass rate and {r['teleports']} teleports.")
    lines += ["", "## Decision and limits", "",
              "The retry does not establish the 85% requirement and is not installed in the application." if not gate else
              "The registered simulation gate passes; this still requires fresh spatial confirmation and independent geometry/movement verification before a stronger claim.",
              "The known counter-coverage ambiguity remains a real validation issue. Correcting the one flagged held-out road alone cannot explain the full spatial gap, and its target was not altered.",
              "Independent movement/OD evidence is still needed to distinguish route assignments; exact lane coverage for the four flagged roads is a concrete next verification item.",
              "The spatial test has been repeatedly inspected during development. Any eventual success needs fresh confirmation. October point-model and uncertainty confirmations remain separate and unchanged.", "",
              f"Checks: **{checks['passed']} passed, {checks['skipped']} skipped, {checks['failed']} failed**. API, API-v2, dashboard and realdata test files remain excluded; the five opt-in browser tests were skipped.",
              f"All {len(protected)} protected application, model and frozen-protocol hashes match the pre-validation baseline.",
              "New tests verify route-group mass conservation, unchanged independent-route incidence, valid priors, contiguous turn passages, repeated crossings, duplicate counters and count-independent ambiguity detection.", "",
              "## Sources and reproduction", "",
              "The detector descriptions and counts come from the cached official municipal data; the file hashes are in each protocol.",
              "[Madrid location data](https://datos.madrid.es/dataset/202468-0-intensidad-trafico/information) · "
              "[Historical measurement fields](https://datos.madrid.es/FWProjects/egob/contenidos/datasets/ficheros/Estructura%20y%20contenido-del%20fichero%20CSV.pdf) · "
              "[SUMO edge measures](https://sumo.dlr.de/docs/Simulation/Output/Lane-_or_Edge-based_Traffic_Measures.html)", "",
              "```powershell", ".venv/Scripts/python.exe scripts/madrid_structural_retry.py",
              ".venv/Scripts/python.exe scripts/madrid_movement_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_candidate_validate.py --fit-folder reports/madrid_core/movement_fit --name movement_counts",
              checks["command"], ".venv/Scripts/python.exe scripts/madrid_structural_retry_report.py", "```"]
    (folder / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    paths.update(checks=checks_path, protected=protected_path, sets=sets_path, report_script=Path(__file__))
    summary = {"inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in paths.values()},
               "spatial_target_passed": gate, "required_passing_roads": 29, "unchanged_heldout_roads": 33,
               "grouping_selected": grouping["selected"]["mode"], "movement_selected": movement["selected"]["candidate"],
               "runs": rows, "checks": {k: checks[k] for k in ("passed", "skipped", "failed")},
               "application_files_unchanged": True, "protected_files_checked": len(protected), "app_model_replaced": False}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    continuation = base / "continuation/RESULTS.md"
    marker = "\n## Latest retry: route consistency and movement counters (17 November 2026)"
    content = continuation.read_text(encoding="utf-8").split(marker)[0].rstrip()
    passed_text = ", ".join(f"seed {r['seed']}: {r['passing_roads']}/33" for r in rows)
    content += marker + "\n\n" + (
        "The next isolated attempt audited explicit-turn counters, tested OD-group route consistency and tested movement-aware calibration constraints. "
        "No grouping/quarantine case beat the calibration control. The movement-aware fit tied its 49.6% CV pass rate and reduced CV MAE from 210.83 to 210.20 veh/h.\n\n"
        f"Actual selected-plan results: **{passed_text}**. The unchanged 85% gate passed: **{gate}**. "
        "All 164 scored roads and their original targets were retained. Detector lane-coverage assumptions are not field verified.\n\n"
        f"Latest regression checks: **{checks['passed']} passed, {checks['skipped']} skipped** with the same runtime-test exclusions. "
        f"All {len(protected)} protected files remain unchanged. Application integration remains deferred.\n\n"
        "Full evidence and reproducible commands: `reports/madrid_core/structural_retry/RESULTS.md`.\n")
    continuation.write_text(content, encoding="utf-8")
    continuation_summary = base / "continuation/summary.json"
    prior_summary = json.loads(continuation_summary.read_text())
    prior_summary["latest_structural_retry"] = summary
    prior_summary["inputs"]["reports/madrid_core/structural_retry/summary.json"] = sha256(folder / "summary.json")
    continuation_summary.write_text(json.dumps(prior_summary, indent=2) + "\n", encoding="utf-8")
    for target in (folder, base / "continuation"):
        manifest = {p.name: sha256(p) for p in target.iterdir() if p.is_file() and p.name != "artifact_manifest.json"}
        (target / "artifact_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Gate: {gate}; selected plan: {simulation['selected']}; held-out roads: {[r['passing_roads'] for r in rows]}/33", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
