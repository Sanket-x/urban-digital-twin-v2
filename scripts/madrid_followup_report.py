"""Publish verified follow-up findings; retain failed gates and separate inference from simulation."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_validation import sha256  # noqa: E402


def checked(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    collections = [value.get("inputs", {}), value.get("models", {}), value.get("protocol", {}).get("inputs", {})]
    for key in ("results", "candidates", "seed_checks"):
        for row in value.get(key, []):
            collections.append(row.get("inputs", {}))
    for collection in collections:
        for name, expected in collection.items():
            if sha256(ROOT / name) != expected:
                raise ValueError(f"Stale follow-up evidence: {name}")
    return value


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    base = ROOT / "reports/madrid_core"
    folder = base / "followup"
    folder.mkdir(parents=True, exist_ok=True)
    interval_path = base / "interval_confirmation/evidence.json"
    interval = checked(interval_path)
    queue_path = base / "queue_repair/seed_checks.json"
    queue = checked(queue_path)
    route_path = base / "route_validation/evidence.json"
    route = checked(route_path)
    dual_path = base / "temporary_count_dual/evidence.json"
    dual = checked(dual_path)
    ambiguity_path = base / "identifiability_capacity/evidence.json"
    ambiguity = checked(ambiguity_path)
    inputs = [interval_path, queue_path, route_path, dual_path, ambiguity_path]
    comparisons = queue["paired_comparisons"]
    before_t = np.mean([r["baseline_teleports"] for r in comparisons])
    after_t = np.mean([r["repaired_teleports"] for r in comparisons])
    before_w = np.mean([r["baseline_waiting_veh_h"] for r in comparisons])
    after_w = np.mean([r["repaired_waiting_veh_h"] for r in comparisons])
    waiting_reduction = 100 * (1 - after_w / before_w)
    teleport_reduction = 100 * (1 - after_t / before_t)
    test_root = ET.parse(base / "validation/core_tests.xml").getroot()
    test_suites = [test_root] if test_root.tag == "testsuite" else list(test_root.iter("testsuite"))
    total = sum(int(s.get("tests", 0)) for s in test_suites)
    skipped = sum(int(s.get("skipped", 0)) for s in test_suites)
    failed = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in test_suites)
    passed = total - skipped - failed
    labels = {"count": "Traffic count", "ocupacion": "Occupancy", "vmed": "Reported speed"}
    lines = ["# Madrid follow-up: fixes, independent confirmation and remaining blocker", "",
             "Application code, installed models and network files remain unchanged.", "",
             "For the subsequent day/night interval and wider-sensor experiments, see `reports/madrid_core/latest/RESULTS.md`. This page preserves the preceding round.", "",
             "## Uncertainty method: independent-cohort confirmation passed", "",
             "The 7-day past-only residual rule and six point models were fixed before this separate-cohort evaluation.",
             "All original core detector IDs were excluded. April-July historical profiles at transfer detectors are input context, "
             "not a refit of the frozen point models.", "",
             "| Quantity | Ahead | Additional detectors | Coverage | 95% daily-bootstrap interval | Mean width |",
             "|---|---|---|---|---|---|"]
    for r in interval["results"]:
        ci = r["daily_coverage_ci95"]
        lines.append(f"| {labels[r['target']]} | {r['horizon_minutes']} min | {r['detectors']} | {r['coverage']:.2%} | "
                     f"{ci[0]:.1%}-{ci[1]:.1%} | {r['mean_width']:.3f} |")
    lines += ["", "All six predeclared 78%-82% marginal-coverage checks passed across 30 September days.",
              "The original exploratory finding now has confirmation on a separate detector cohort within Madrid.",
              "This is spatial transfer within the same calendar period, not independent-month or universal coverage validation.", "",
              "Conditional coverage still differs by time of day (the primary target was marginal coverage):", "",
              "| Quantity | Ahead | Daytime coverage | Night coverage |", "|---|---|---|---|"]
    for r in interval["results"]:
        lines.append(f"| {labels[r['target']]} | {r['horizon_minutes']} min | {r['daytime_coverage']:.1%} | {r['night_coverage']:.1%} |")
    lines += ["", "Do not interpret 80% marginal coverage as an 80% guarantee for every road or time of day.", "",
              "## Queue and teleport fixes", "",
              "Departure-lane choice, cooperative lane changing and driver randomness were tested with the same 51,972 trips, "
              "departure times and routes. Candidate selection used calibration counts only; seeds 2/3 did not retune parameters.",
              f"Across three paired seeds, simulated waiting time fell **{waiting_reduction:.1f}%** and teleports fell **{teleport_reduction:.1f}%**.",
              "Collision events remained zero. Entry losses improved on average but worsened on seed 2.", "",
              "| Seed | Waiting before (veh-h) | Waiting after | Teleports before | Teleports after | Not inserted before | Not inserted after |",
              "|---|---|---|---|---|---|---|"]
    for r in comparisons:
        lines.append(f"| {r['seed']} | {r['baseline_waiting_veh_h']:.1f} | {r['repaired_waiting_veh_h']:.1f} | "
                     f"{r['baseline_teleports']} | {r['repaired_teleports']} | {r['baseline_not_inserted']} | {r['repaired_not_inserted']} |")
    lines += ["", "These are paired simulation results on the isolated merge-topology hypothesis, not measured road benefits.",
              "The existing 300-second teleport timeout was retained. Remaining teleports and entry losses are not hidden.", "",
              "## Route optimiser corrected", "",
              "The older log-route-flow optimisation hit its iteration limit. The new convex dual formulation solves one variable "
              "per counter rather than one per route and reports a primal-dual optimality certificate.",
              "Eight additional historical counter locations constrain routes as weak priors. None are the held-out 2026 roads.",
              "Calibration-fold year scaling and weight selection do not read held-out counts.",
              f"After selection: estimated calibration count fit **{dual['scores']['calibration']['geh_lt5_share']:.1%}**; "
              f"estimated held-out fit **{dual['scores']['validation']['geh_lt5_share']:.1%}**. These are route estimates, not simulation results.", "",
              "## Full microscopic validation: 85% spatial target still fails", "",
              "The route fit was simulated with original and retimed signal plans. Calibration-road fit alone selected the plan.",
              "The following table contains the selected plan and its independent seeds:", "",
              "| Seed | Calibration roads passing GEH | Held-out roads passing GEH | Collisions | Teleports | Not inserted |",
              "|---|---|---|---|---|---|"]
    selected = next((r for r in route["candidates"] if r["run"] == route["selected"]), None)
    selected_runs = sorted(([selected] if selected else []) + route["seed_checks"], key=lambda r: r["seed"])
    for r in selected_runs:
        lines.append(f"| {r['seed']} | {r['scores']['calibration']['geh_lt5_share']:.1%} | "
                     f"{r['scores']['validation']['geh_lt5_share']:.1%} | {r['collision_events']} | {r['teleports']} | {r['not_inserted']} |")
    lines += ["", f"Spatial target passed: **{route['spatial_target_passed']}**. Application integration remains deferred.",
              "Several alternative flow/corridor estimators were also evaluated in calibration-road CV and rejected as weaker.", "",
              "## Why the spatial gap remains", "",
              "A route-flow identifiability check fits all 131 known counters within GEH<5 while imposing nonnegative flows, "
              "a demand cap and generous per-road capacity upper bounds (2,200 veh/h/lane).",
              f"Within that declared model, **{ambiguity['roads_with_range_over_200_vph']}/33** missing-road flow ranges "
              f"are wider than 200 veh/h. Median range width: **{ambiguity['median_range_width_vph']:.0f} veh/h**.",
              "Thus the known counters allow materially different route allocations on the unobserved roads. These are feasible "
              "count-model ranges, not confidence intervals or proof that every future estimator must fail.",
              "More independent route/turn-flow information or a justified current OD prior is needed to constrain this model; "
              "parameter tuning cannot be reported as having resolved that missing information.", "",
              "## October temporal confirmation", "",
              "The protocol and model checksums were registered before downloading October outcomes. The local execution environment "
              "cannot resolve datos.madrid.es, so the independent-month test is blocked rather than marked passed.",
              "The ready runner also excludes ambiguous Madrid daylight-saving clock labels instead of guessing their order.", "",
              "Official archive: https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico/resource/208627-162-transporte-ptomedida-historico/download/208627-162-transporte-ptomedida-historico.zip",
              "Save as `data/raw/madrid/traffic/10-2026.zip`, then run:", "",
              "```powershell", ".venv/Scripts/python.exe scripts/madrid_october_confirm.py", "```", "",
              "## Checks and reproduction", "",
              f"Latest core checks: **{passed} passed, {skipped} skipped, {failed} failed/errors**. App API/dashboard tests remain outside this core run.",
              "```powershell", ".venv/Scripts/python.exe scripts/madrid_interval_confirmation.py",
              ".venv/Scripts/python.exe scripts/madrid_queue_repair.py",
              ".venv/Scripts/python.exe scripts/madrid_queue_seed_check.py",
              ".venv/Scripts/python.exe scripts/madrid_temporary_count_dual.py",
              ".venv/Scripts/python.exe scripts/madrid_route_validation.py",
              ".venv/Scripts/python.exe scripts/madrid_identifiability_capacity.py",
              ".venv/Scripts/python.exe scripts/madrid_followup_report.py", "```"]
    (folder / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # Scientific figure: point estimates with paired-day bootstrap uncertainty and the nominal target.
    fig, axis = plt.subplots(figsize=(9, 5), layout="constrained")
    positions = np.arange(len(interval["results"]))
    coverage = np.array([100 * r["coverage"] for r in interval["results"]])
    lower = np.array([100 * r["daily_coverage_ci95"][0] for r in interval["results"]])
    upper = np.array([100 * r["daily_coverage_ci95"][1] for r in interval["results"]])
    axis.errorbar(coverage, positions, xerr=np.vstack([coverage - lower, upper - coverage]), fmt="o",
                  color="#126e82", capsize=4)
    axis.axvline(80, color="#555555", linestyle="--", label="Nominal 80%")
    axis.set_yticks(positions, [f"{labels[r['target']]} / {r['horizon_minutes']} min" for r in interval["results"]])
    axis.set_xlabel("Coverage on separate detectors (%) / 95% daily-bootstrap interval")
    axis.set_title("Fixed uncertainty method: separate-cohort confirmation")
    axis.invert_yaxis()
    axis.legend(frameon=False)
    fig.savefig(folder / "interval_confirmation.png", dpi=180)
    fig.savefig(folder / "interval_confirmation.pdf")
    plt.close(fig)
    checkpoint = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in [*inputs, Path(__file__)]},
                  "interval_confirmation_passed": interval["confirmation_passed"],
                  "waiting_reduction_pct": waiting_reduction, "teleport_reduction_pct": teleport_reduction,
                  "spatial_target_passed": route["spatial_target_passed"], "app_model_replaced": False,
                  "checks": {"passed": passed, "skipped": skipped, "failed": failed}}
    (folder / "summary.json").write_text(json.dumps(checkpoint, indent=2), encoding="utf-8")
    manifest = {p.name: sha256(p) for p in folder.iterdir() if p.is_file() and p.name != "artifact_manifest.json"}
    (folder / "artifact_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Follow-up report: {folder / 'RESULTS.md'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
