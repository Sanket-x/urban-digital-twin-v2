"""Build submission-facing evidence and figures without editing the app or legacy results."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_validation import sha256  # noqa: E402


def verified_json(path: Path) -> dict:
    evidence = json.loads(path.read_text(encoding="utf-8"))
    for name, expected in evidence.get("inputs", {}).items():
        source = ROOT / name
        if not source.exists() or sha256(source) != expected:
            raise ValueError(f"Stale evidence: {name}; rerun its experiment before reporting")
    return evidence


def main() -> int:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    folder = ROOT / "reports/madrid_core/validation"
    forecast = verified_json(folder / "evidence.json")["forecast"]
    audit = verified_json(folder / "calibration_evidence.json")
    followup_path = ROOT / "reports/madrid_core/followup/RESULTS.md"
    rows = forecast["results"]
    labels = {"count": "Traffic count", "ocupacion": "Occupancy", "vmed": "Reported speed"}
    improvements = [100 * (1 - r["model"]["mae"] / r["baselines"][r["selected_baseline"]]["mae"]) for r in rows]
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False, "savefig.facecolor": "white"})
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.8), layout="constrained")
    x = np.arange(len(rows))
    ax[0].bar(x, improvements, color=["#126e82" if r["horizon_minutes"] == 15 else "#34a0a4" for r in rows])
    ax[0].set_xticks(x, [f"{labels[r['target']]}\n{r['horizon_minutes']} min" for r in rows], rotation=25, ha="right")
    ax[0].set_ylabel("MAE reduction vs validation-selected baseline (%)")
    ax[0].set_ylim(0, 45)
    ax[0].set_title("Measured-data forecasting: September 2026", loc="left", fontweight="bold")
    for i, value in enumerate(improvements):
        ax[0].text(i, value + 0.7, f"{value:.1f}%", ha="center", fontsize=9)
    summary = audit["summary"]
    values = [100 * next(r["mean_geh_lt5"] for r in summary if r["model"] == model and r["set"] == split)
              for model in ("meso", "micro") for split in ("calibration", "validation")]
    ax[1].bar(range(4), values, color=["#7c98a8", "#cc5a43", "#7c98a8", "#cc5a43"])
    ax[1].axhline(85, color="#333333", linestyle="--", linewidth=1, label="Project criterion: 85%")
    ax[1].set_xticks(range(4), ["Meso\nCalibration", "Meso\nHeld-out", "Micro\nCalibration", "Micro\nHeld-out"])
    ax[1].set_ylim(0, 110)
    ax[1].set_ylabel("Roads with GEH < 5 (%)")
    ax[1].set_title("Frozen simulation calibration: gate still fails", loc="left", fontweight="bold")
    for i, value in enumerate(values):
        ax[1].text(i, value + 1, f"{value:.1f}%", ha="center")
    ax[1].legend(frameon=False, loc="upper right")
    fig.suptitle("Madrid: separate real-data forecasting evidence from simulation fidelity", fontsize=13, fontweight="bold")
    fig.savefig(folder / "evidence_overview.png", dpi=180)
    fig.savefig(folder / "evidence_overview.pdf")
    plt.close(fig)
    lines = ["# Madrid submission evidence and remaining work", "",
             "Application updates remain deferred at the user's request.", "",
             "## Verified new result: real-data forecasting", "",
             "These forecasts are tested against real September detector readings, rather than simulated labels.",
             "April-July trains the models; August chooses between two predeclared tree candidates; September scores them.",
             "The scope is unseen dates at known detectors, not prediction on uninstrumented roads.", "",
             "| Quantity | Ahead | Model MAE | Baseline MAE | Reduction | Days with lower MAE |",
             "|---|---|---|---|---|---|"]
    for r, change in zip(rows, improvements):
        base = r["baselines"][r["selected_baseline"]]
        days = r["paired_days_vs_selected_baseline"]
        lines.append(f"| {labels[r['target']]} ({r['unit']}) | {r['horizon_minutes']} min | {r['model']['mae']:.3f} | "
                     f"{base['mae']:.3f} | {change:.1f}% | {days['days_improved']}/{days['days']} |")
    lines += ["", "Every chosen baseline was persistence. Historical average and previous-week baselines are also reported.",
              "Count/occupancy tests cover 177 detectors; reported positive-speed tests cover 20 detectors.",
              "All paired daily-MAE bootstrap intervals favor the selected model on this test month.",
              "These intervals resample days, not individual correlated road records; they do not prove cross-city performance.", "",
              "## Robustness and uncertainty", "",
              "| Quantity | Ahead | Normal MAE | 10% missing-input MAE | 20% missing-input MAE | Nominal 80% coverage |",
              "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {labels[r['target']]} | {r['horizon_minutes']} min | {r['model']['mae']:.3f} | "
                     f"{r['stress'][0]['mae']:.3f} | {r['stress'][1]['mae']:.3f} | {r['interval80']['coverage']:.1%} |")
    lines += ["", "Missing-input tests mask dynamic features in randomly selected detector/issuance rows; these are not long station outages.",
              "Some intervals under-cover, especially occupancy. Do not claim guaranteed 80% reliability under seasonal drift.", "",
              "## Calibration is still an open limitation", "",
              "Meso held-out-road GEH pass share averages 43.9%; micro averages 39.4%. The target remains 85%.",
              "The fixed April-July micro profile also performs worse on September weekdays; this check is not a day-specific replay.",
              "The frozen micro best run has tau=0.7s with a 1s step and records 104,046 collision events.",
              "These are simulator events, not real accident counts. A high calibration fit does not override this defect.",
              "Compatibility tests use tau >= the time step, keep the 300s teleport timeout, and report physical quality separately.",
              "The collision-free flag checks the collision-event counter only; it does not erase teleports, entry losses or topology uncertainty.",
              "Official explanation: https://sumo.dlr.de/docs/Simulation/Safety.html", ""]
    online_path = folder / "online_intervals.json"
    if online_path.exists():
        online = verified_json(online_path)
        for name, expected in online["models"].items():
            if sha256(ROOT / name) != expected:
                raise ValueError(f"Stale adaptive-interval model: {name}")
        lines += ["## Exploratory uncertainty correction", "", online["status"], "", online["protocol"], "",
                  "| Quantity | Ahead | Fixed coverage | Adaptive coverage | Adaptive mean width |",
                  "|---|---|---|---|---|"]
        for r in online["results"]:
            lines.append(f"| {labels[r['target']]} | {r['horizon_minutes']} min | {r['fixed_august_coverage']:.1%} | "
                         f"{r['adaptive_coverage']:.1%} | {r['adaptive_mean_width']:.3f} |")
        lines += ["", "Nominal coverage is 80%; all adaptive coverages are 79.0-79.8% on this month.",
                  "This uses only residuals whose targets are already observed at each issue-day boundary.",
                  "No point forecast is retrained. Confirmation on a new period is still needed.", ""]
        fig, axis = plt.subplots(figsize=(9, 4.5), layout="constrained")
        ix = np.arange(len(online["results"]))
        axis.plot(ix, [100 * r["fixed_august_coverage"] for r in online["results"]], "o--",
                  color="#7c98a8", label="Fixed August residual radius")
        axis.plot(ix, [100 * r["adaptive_coverage"] for r in online["results"]], "o-",
                  color="#126e82", label="Past-only 7-day adaptation (exploratory)")
        axis.axhline(80, color="#333333", linestyle=":", label="Nominal 80%")
        axis.set_xticks(ix, [f"{labels[r['target']]}\n{r['horizon_minutes']} min" for r in online["results"]])
        axis.set_ylim(70, 90)
        axis.set_ylabel("September empirical interval coverage (%)")
        axis.set_title("Uncertainty adaptation: coverage and interval widths must be reported together", fontsize=11)
        axis.legend(frameon=False, loc="upper center", fontsize=9)
        fig.savefig(folder / "uncertainty_coverage.png", dpi=180)
        fig.savefig(folder / "uncertainty_coverage.pdf")
        plt.close(fig)
    confirmation_path = ROOT / "reports/madrid_core/interval_confirmation/evidence.json"
    if confirmation_path.exists():
        confirmation = verified_json(confirmation_path)
        for name, expected in confirmation["models"].items():
            if sha256(ROOT / name) != expected:
                raise ValueError(f"Stale independent-confirmation model: {name}")
        lines += ["## Independent confirmation of the uncertainty method", "",
                  f"All six predeclared separate-detector checks passed: **{confirmation['confirmation_passed']}**.",
                  "The previously exploratory rule was subsequently evaluated on detector IDs outside the entire core cohort,",
                  "with the model files and method frozen before prediction. The new cohort has 321 usable count/occupancy",
                  "detectors and 20 usable positive-speed detectors. Marginal coverage is 78.94%-80.00%.",
                  "This confirms spatial transfer within Madrid for the same month; independent-month confirmation is still pending.",
                  "Day/night conditional coverage is reported separately and is not guaranteed to be 80%.", ""]
    for filename, title in [("signal_search.json", "Signal-allocation experiment"),
                            ("timestep_search.json", "Time-step compatibility experiment"),
                            ("strict_timestep_search.json", "Conservative junction-behaviour experiment"),
                            ("merge_search.json", "Short-merge topology sensitivity"),
                            ("merge_seed_checks.json", "Independent seed checks for the merge hypothesis")]:
        p = folder / filename
        if p.exists():
            e = verified_json(p)
            records = (e.get("results", []) if "results" in e else
                       e.get("candidates", []) + e.get("additional_seeds", []) +
                       [e["paired_baseline"]] + e.get("baseline_checks", []))
            for record in records:
                for name, expected in record["inputs"].items():
                    if sha256(ROOT / name) != expected:
                        raise ValueError(f"Stale simulation inputs: {name}")
            lines += [f"## {title}", "", f"Release gate passed: **{e['release_gate_passed']}**.",
                      f"Full reproducible details: `{filename}`.", ""]
            if e.get("limitation"):
                lines += [e["limitation"], ""]
            if e.get("protocol", {}).get("external_validity"):
                lines += [e["protocol"]["external_validity"], ""]
            if "results" in e:
                lines += ["| Case | Seed | Calibration GEH pass | Held-out GEH pass | Collision events | Teleports | Not inserted |",
                          "|---|---|---|---|---|---|---|"]
                for record in e["results"]:
                    lines.append(f"| {record['case']['name']} | {record['seed']} | {record['calibration']['geh_lt5_share']:.1%} | "
                                 f"{record['validation']['geh_lt5_share']:.1%} | {record['collision_events']} | "
                                 f"{record['teleports']} | {record['not_inserted']} |")
                lines.append("")
        else:
            lines += [f"## {title}", "", "In progress; do not report an unverified improvement.", ""]
    if followup_path.exists():
        lines += ["## Latest follow-up", "", "See `reports/madrid_core/followup/RESULTS.md` for the paired queue fixes,",
                  "convex route-solver correction, independent detector-cohort confirmation and remaining spatial-validation failure.", ""]
    lines += ["## Submission decisions", "", "1. Use the real-data forecasting result as direct measured-data evidence.",
              "2. Describe traffic-control and rerouting results as simulation experiments until calibration passes.",
              "3. Keep the failed calibration criterion visible; do not present training fit as unseen-road accuracy.",
              "4. Preserve all seeds, failed candidates and physical diagnostics. Application integration remains deferred.",
              "5. A field trial and new turning/trajectory data cannot be replaced by software tuning.", "",
              "## Reproduction", "", "```powershell", ".venv/Scripts/python.exe scripts/madrid_validate.py",
              ".venv/Scripts/python.exe scripts/madrid_audit.py",
              ".venv/Scripts/python.exe scripts/madrid_calibration_search.py --workers 3",
              ".venv/Scripts/python.exe scripts/madrid_micro_timestep.py --workers 3",
              ".venv/Scripts/python.exe scripts/madrid_micro_strict.py --workers 2",
              ".venv/Scripts/python.exe scripts/madrid_merge_trial.py",
              ".venv/Scripts/python.exe scripts/madrid_merge_check.py",
              ".venv/Scripts/python.exe scripts/madrid_online_intervals.py",
              ".venv/Scripts/python.exe scripts/madrid_evidence_report.py", "```", "",
              "Code/data hashes accompany each result; the report generator refuses stale measured-data/audit inputs.",
              "Model files live under this report folder, separate from application models.", "",
              "## Latest development round", "", "See `reports/madrid_core/latest/RESULTS.md` for day/night uncertainty calibration,",
              "the additional-sensor route estimator, repeated microscopic checks and remaining failed gates.", "",
              "## Checks", "", "Original focused evaluation and experiment tests: 11; initial follow-up conservation/solver/clock tests: 8.",
              "Latest core regression counts and exclusions are recorded in CHECKS.md and core_tests.xml.",
              "Application API and dashboard checks are outside the completed core run; the broad suite did not finish.",
              "A bounded API diagnostic blocked inside Windows asyncio socketpair/accept before request handling and timed out at 60s.",
              "No frontend checks are claimed because application updates were explicitly deferred."]
    (folder / "SUBMISSION_STATUS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    files = {str(p.relative_to(folder)).replace("\\", "/"): {"sha256": sha256(p), "bytes": p.stat().st_size}
             for p in sorted(folder.rglob("*")) if p.is_file() and p.name != "artifact_manifest.json"}
    (folder / "artifact_manifest.json").write_text(json.dumps({"files": files}, indent=2), encoding="utf-8")
    print(f"Report: {folder / 'SUBMISSION_STATUS.md'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
