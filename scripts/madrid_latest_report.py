"""Build the latest reviewable evidence, retaining physical failures and pending confirmation."""
from __future__ import annotations

import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.madrid_followup_report import checked  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd

    base = ROOT / "reports/madrid_core"
    folder = base / "latest"
    folder.mkdir(parents=True, exist_ok=True)
    paths = {"interval": base / "stratified_intervals/september_evidence.json",
             "sensor": base / "wide_sensor_fit/evidence.json", "fit": base / "wide_route_fit/evidence.json",
             "simulation": base / "wide_route_validation/evidence.json", "capacity": base / "capacity_fit/evidence.json",
             "safety": base / "wide_safety_check/evidence.json", "baseline": base / "route_validation/evidence.json"}
    data = {name: checked(p) for name, p in paths.items()}
    interval = data["interval"]
    for collection in (interval["registration"]["inputs"], interval["registration"]["models"]):
        for name, digest in collection.items():
            if sha256(ROOT / name) != digest:
                raise ValueError(f"Stale stratified interval input: {name}")
    safety, simulation = data["safety"], data["simulation"]

    def selected_runs(evidence):
        chosen = next((r for r in evidence["candidates"] if r["run"] == evidence["selected"]), None)
        return sorted(([chosen] if chosen else []) + evidence["seed_checks"], key=lambda r: r["seed"])

    original_runs, safety_runs, old_runs = (selected_runs(e) for e in (simulation, safety, data["baseline"]))
    test_file = base / "validation/core_tests.xml"
    suites = list(ET.parse(test_file).getroot().iter("testsuite"))
    total = sum(int(s.get("tests", 0)) for s in suites)
    skipped = sum(int(s.get("skipped", 0)) for s in suites)
    failed = sum(int(s.get("failures", 0)) + int(s.get("errors", 0)) for s in suites)
    checks = {"passed": total - skipped - failed, "skipped": skipped, "failed": failed}
    labels = {"count": "Traffic count", "ocupacion": "Occupancy", "vmed": "Reported speed"}
    coverage = [group["coverage"] for r in interval["results"] for group in r["stratified"].values()]
    minimum, maximum = min(coverage), max(coverage)
    rows = []
    for r in interval["results"]:
        for period in ("overall", "daytime", "night"):
            old, new = r["global"][period], r["stratified"][period]
            rows.append({"cohort": r["cohort"], "target": r["target"], "horizon_minutes": r["horizon_minutes"],
                         "period": period, "old_coverage": old["coverage"], "coverage": new["coverage"],
                         "old_width": old["mean_width"], "width": new["mean_width"], "n": new["n"],
                         "ci_lower": new["daily_coverage_ci95"][0], "ci_upper": new["daily_coverage_ci95"][1]})
    pd.DataFrame(rows).to_csv(folder / "interval_comparison.csv", index=False)
    lines = ["# Madrid: day/night and wider-sensor development round", "", "16 November 2026. Application integration remains deferred.", "",
             "The subsequent junction, regional-prior and route-repair results are in `reports/madrid_core/continuation/RESULTS.md`. This page preserves the preceding development round.", "",
             "## Day/night uncertainty shortfall addressed in development", "",
             "The new method separates daytime and nighttime residual distributions while keeping all six point models frozen.",
             "Each forecast uses errors from the preceding seven days whose outcomes occurred before its issue-day midnight.",
             f"Across 12 tasks (six forecasts on each of two cohorts), overall, daytime and nighttime coverage is **{minimum:.2%}-{maximum:.2%}**.",
             f"All 36 prespecified 78%-82% checks pass: **{interval['all_tasks_and_periods_passed']}**.",
             "These are retrospective September development results. The transfer cohort was previously inspected, so this is not a new independent confirmation.",
             "The unchanged v2 rule, point models, inputs and clock handling are registered before October outcomes are inspected.", "",
             "| Cohort | Target | Ahead | Day coverage | Night coverage | Overall coverage | Day width | Night width |",
             "|---|---|---|---|---|---|---|---|"]
    for r in interval["results"]:
        new = r["stratified"]
        lines.append(f"| {r['cohort']} | {labels[r['target']]} | {r['horizon_minutes']} min | "
                     f"{new['daytime']['coverage']:.2%} | {new['night']['coverage']:.2%} | {new['overall']['coverage']:.2%} | "
                     f"{new['daytime']['mean_width']:.3f} | {new['night']['mean_width']:.3f} |")
    lines += ["", "Widths use vehicles/15 min, occupancy percentage points, or km/h respectively. Count/occupancy ranges become wider in daytime and narrower at night; speed ranges adjust in the other direction.",
              "The CSV includes common-row baseline comparisons, widths, sample sizes and daily-bootstrap uncertainty.", "",
              "## Additional sensors improve demand estimation, but do not meet the spatial target", "",
              f"The new estimator uses **{data['sensor']['permitted_reference_roads']} permitted wider-network roads**, excluding the entire wider-road group for each of the 33 held-out roads.",
              "All 1,312 original per-road/per-slot targets were reproduced exactly; the original 131/33 split, observations and GEH<5 threshold were retained.",
              "Count-derived features exclude each road's own label. Five calibration-only folds choose the estimator and auxiliary route-fit weight.", "",
              "| Stage | Calibration CV GEH pass | Held-out estimated GEH pass | Meaning |",
              "|---|---|---|---|",
              f"| Extra-sensor estimator | {data['sensor']['selected']['geh_lt5_share']:.1%} | {data['sensor']['scores']['validation']['geh_lt5_share']:.1%} | Predicted counts |",
              f"| Route fit with weak predicted counts | {data['fit']['selected']['geh_lt5_share']:.1%} | {data['fit']['scores']['validation']['geh_lt5_share']:.1%} | Assigned route flows |", "",
              "These estimates were subsequently tested in SUMO. Estimated and simulated fits are separate results.", "",
              "## Microscopic simulation and conservative safety checks", "",
              "The earlier selected route/signal candidate passed 12/33 roads (36.4%) on each seed.",
              "The wider-sensor candidate passed 16/33 roads (48.5%) on each seed, but one repeat recorded a collision event and entry losses increased.",
              "Signal plans, driver settings and repeat seeds were not ranked using held-out-road counts.", "",
              "| Candidate | Seed | Calibration GEH pass | Held-out pass | Passing roads | Collision events | Teleports | Not inserted | Waiting (veh-h) |",
              "|---|---|---|---|---|---|---|---|---|"]
    for family, runs in (("Previous routes", old_runs), ("Wider sensors", original_runs), ("Conservative drivers", safety_runs)):
        for r in runs:
            fraction = r["scores"]["validation"]["geh_lt5_share"]
            lines.append(f"| {family} | {r['seed']} | {r['scores']['calibration']['geh_lt5_share']:.1%} | {fraction:.1%} | "
                         f"{round(fraction * 33)}/33 | {r['collision_events']} | {r['teleports']} | {r['not_inserted']} | {r['peak_waiting_veh_h']:.1f} |")
    lines += ["", f"Conservative-driver selection: **{safety['selected']}**; zero collision events on all three seeds: **{safety['all_seeds_collision_free']}**.",
              f"Spatial target passed: **{safety['spatial_target_passed']}**. At least {math.ceil(.85 * 33)}/33 roads must pass to exceed 85%.",
              "All runs use a compatible 0.5-second step, unchanged 300-second teleport timeout and 60-minute warm-up. Remaining collisions, teleports, entry losses and seed sensitivity are reported.",
              "The eight zipper-merge changes remain a geometry-based hypothesis; actual Madrid merge priorities have not been verified.",
              "The spatial test has been inspected across several development rounds; a future stronger claim also needs fresh spatial/temporal confirmation.", "",
              "## Capacity hypothesis tested and rejected", "",
              "A second convex dual solver adds one-sided penalties for exceeding geometry-based entry capacity. Independent scalar tests check active and inactive bounds.",
              f"All three penalty strengths converged, but calibration-fold selection chose weight **{data['capacity']['selected']['entry_weight']}** (no extra entry penalty).",
              "This does not support replacing the previous route fit, and no duplicate simulation was run for identical fitted flows. Junction interactions and routing remain unresolved.", "",
              "## Pending data and next actions", "",
              "1. Obtain the official October archive and run both frozen interval confirmations. Local DNS still fails; desktop/browser control is unavailable in this session, so no download or unseen-month pass is claimed.",
              "2. Obtain compatible morning vehicle turning/OD observations, and verify the eight merge priorities against an authoritative road source. Exact sites and map links are in `reports/madrid_core/merge_verification_sites.json`; map links alone are not verification. Do not fit the withheld counter labels directly or through derived features.",
              "3. Refit and repeat the same 33-road test only after adding defensible information or a justified structural correction. Keep physical checks and a fresh confirmation set.",
              "4. Keep application updates deferred. For submission, report measured-data forecasting separately from the incompletely calibrated simulation.", "",
              "Official archive: https://datos.madrid.es/dataset/208627-0-transporte-ptomedida-historico/resource/208627-162-transporte-ptomedida-historico/download/208627-162-transporte-ptomedida-historico.zip",
              "Save as `data/raw/madrid/traffic/10-2026.zip`. External-source findings: `reports/madrid_core/EXTERNAL_DATA_REVIEW.md`.", "",
              "## Reproduction and checks", "",
              f"Latest core checks: **{checks['passed']} passed, {checks['skipped']} skipped, {checks['failed']} failures/errors**. App API/dashboard modules are excluded because the existing Windows event-loop diagnostic hangs before request handling.",
              "```powershell", ".venv/Scripts/python.exe scripts/madrid_stratified_intervals.py",
              ".venv/Scripts/python.exe scripts/madrid_wide_sensor_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_wide_route_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_wide_route_validate.py",
              ".venv/Scripts/python.exe scripts/madrid_capacity_fit.py",
              ".venv/Scripts/python.exe scripts/madrid_wide_safety_check.py",
              ".venv/Scripts/python.exe scripts/madrid_latest_report.py", "```", "",
              "After the archive is available:", "", "```powershell",
              ".venv/Scripts/python.exe scripts/madrid_october_confirm.py",
              ".venv/Scripts/python.exe scripts/madrid_stratified_intervals.py --month october --cohort core", "```"]
    (folder / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    transfer = [r for r in interval["results"] if r["cohort"] == "transfer"]
    fig, axes = plt.subplots(1, 2, figsize=(11, 5), sharey=True, layout="constrained")
    for axis, period in zip(axes, ("daytime", "night")):
        axis.axvspan(78, 82, color="#dcefeb", label="Prespecified 78-82% band")
        axis.axvline(80, linestyle="--", color="#52626c", linewidth=1)
        for i, r in enumerate(transfer):
            group = r["stratified"][period]
            ci = group["daily_coverage_ci95"]
            axis.plot(100 * r["global"][period]["coverage"], i + .10, "x", color="#7e8992")
            axis.hlines(i - .1, 100 * ci[0], 100 * ci[1], color="#087f8c", linewidth=1.5)
            axis.plot(100 * group["coverage"], i - .1, "o", color="#087f8c")
        axis.set_xlim(66, 94)
        axis.set_xlabel("Coverage (%)")
        axis.set_title("Daytime / target 07:00-19:59" if period == "daytime" else "Night / target 20:00-06:59", fontsize=11)
        axis.grid(axis="x", alpha=.2)
    axes[0].set_yticks(np.arange(len(transfer)), [f"{labels[r['target']]} / {r['horizon_minutes']} min" for r in transfer])
    axes[0].invert_yaxis()
    fig.suptitle("Day/night calibration on additional detectors: retrospective September check\nGray x: global radius; teal: stratified radius with 95% daily-bootstrap interval", fontsize=11)
    fig.savefig(folder / "day_night_coverage.png", dpi=180)
    fig.savefig(folder / "day_night_coverage.pdf")
    plt.close(fig)
    continuation = base / "continuation/summary.json"
    continuation_inputs = [continuation] if continuation.exists() else []
    summary = {"inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p)
                          for p in [*paths.values(), Path(__file__), ROOT / "scripts/madrid_followup_report.py", test_file,
                                    base / "EXTERNAL_DATA_REVIEW.md", base / "merge_verification_sites.json", *continuation_inputs]},
               "uncertainty_development_all_checks_passed": interval["all_tasks_and_periods_passed"],
               "uncertainty_coverage_range": [minimum, maximum], "october_confirmed": False,
               "wide_route_heldout_seed_shares": [r["scores"]["validation"]["geh_lt5_share"] for r in original_runs],
               "conservative_heldout_seed_shares": [r["scores"]["validation"]["geh_lt5_share"] for r in safety_runs],
               "conservative_all_seeds_collision_free": safety["all_seeds_collision_free"],
               "spatial_target_passed": safety["spatial_target_passed"], "checks": checks, "app_model_replaced": False}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    manifest = {p.name: sha256(p) for p in folder.iterdir() if p.is_file() and p.name != "artifact_manifest.json"}
    (folder / "artifact_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Latest verified report: {folder / 'RESULTS.md'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
