"""Develop day/night residual calibration and freeze it before independent October outcomes."""
from __future__ import annotations

import argparse
import gc
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from scripts.madrid_online_intervals import past_only_radius  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, sha256  # noqa: E402
from src.experiments.stratified_intervals import daytime, stratified_radius  # noqa: E402


def evaluate(frame: pd.DataFrame, target: str, start: str, end: str, protocol: dict) -> dict:
    times, errors = frame.target_time.to_numpy(), np.abs(frame.y.to_numpy() - frame.pred.to_numpy())
    period = daytime(times)
    august = frame.split.eq("validation").to_numpy()
    test = ((frame.fecha >= start) & (frame.target_time < end)).to_numpy()
    if not test.any() or not august.any():
        raise ValueError("Both August fallback observations and evaluation observations are required")
    fallback = {p: float(np.quantile(errors[august & (period == p)], .8, method="higher")) for p in (False, True)}
    global_fallback = float(np.quantile(errors[august], .8, method="higher"))
    days = frame.fecha.dt.normalize()
    radii, baseline = np.full(len(frame), np.nan), np.full(len(frame), np.nan)
    for day in sorted(days[test].unique()):
        issue_day = pd.Timestamp(day)
        issued = (days == day).to_numpy() & test
        baseline[issued] = past_only_radius(times, errors, issue_day, global_fallback)
        for p in (False, True):
            mask = issued & (period == p)
            radii[mask] = stratified_radius(times, errors, issue_day, p, fallback[p],
                                             protocol["window_days"], protocol["min_samples"])
    pred, y = frame.pred.to_numpy()[test], frame.y.to_numpy()[test]
    results = {}
    for name, radius in (("global", baseline[test]), ("stratified", radii[test])):
        low, high = np.maximum(0, pred - radius), pred + radius
        if target == "ocupacion":
            high = np.minimum(100, high)
        covered = (y >= low) & (y <= high)
        rows = pd.DataFrame({"day": days.to_numpy()[test], "covered": covered,
                             "width": high - low, "daytime": period[test]})
        groups = {}
        for label, mask in (("overall", np.ones(len(rows), bool)), ("daytime", period[test]),
                            ("night", ~period[test])):
            r = rows[mask]
            daily = r.groupby("day").covered.mean().to_numpy()
            rng = np.random.default_rng(20261116)
            bootstrap = rng.choice(daily, size=(2000, len(daily)), replace=True).mean(axis=1)
            coverage = float(r.covered.mean())
            lo, hi = protocol["acceptance_overall_and_each_period"]
            groups[label] = {"coverage": coverage, "mean_width": float(r.width.mean()), "n": len(r),
                             "daily_coverage_ci95": np.quantile(bootstrap, [.025, .975]).tolist(),
                             "days": len(daily), "passed": lo <= coverage <= hi}
        results[name] = groups
    results["all_periods_passed"] = all(r["passed"] for r in results["stratified"].values())
    return results


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", choices=["september", "october"], default="september")
    parser.add_argument("--cohort", choices=["core", "transfer", "both"], default="both")
    parser.add_argument("--register-only", action="store_true")
    args = parser.parse_args()
    folder = ROOT / "reports/madrid_core/stratified_intervals"
    folder.mkdir(parents=True, exist_ok=True)
    protocol_path = ROOT / "config/madrid_stratified_intervals.json"
    protocol = json.loads(protocol_path.read_text())
    inputs = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in (
        protocol_path, Path(__file__), ROOT / "src/experiments/stratified_intervals.py",
        ROOT / "src/experiments/madrid_validation.py", ROOT / "scripts/madrid_online_intervals.py",
        ROOT / "scripts/madrid_october_confirm.py", ROOT / "data/processed/madrid_core_counts.parquet",
        ROOT / "data/processed/madrid_big_counts.parquet")}
    model_dir = ROOT / "reports/madrid_core/validation/models"
    models = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in sorted(model_dir.glob("*.joblib"))}
    registration = {"created_at_utc": datetime.now(timezone.utc).isoformat(), "inputs": inputs, "models": models,
                    "october_outcomes_inspected": False, "september_status": "retrospective development"}
    registration_path = folder / "registration.json"
    if registration_path.exists():
        saved = json.loads(registration_path.read_text())
        if saved["inputs"] != inputs or saved["models"] != models:
            raise ValueError("Frozen v2 inputs changed; use a separately registered new version")
        registration = saved
    else:
        registration_path.write_text(json.dumps(registration, indent=2), encoding="utf-8")
    if args.register_only:
        print("Day/night interval protocol registered before October outcomes", flush=True)
        return 0
    cohorts = ["core", "transfer"] if args.cohort == "both" else [args.cohort]
    october = ROOT / "data/processed/madrid_core_counts_october.parquet"
    if args.month == "october" and (cohorts != ["core"] or not october.exists()):
        status = {"status": "pending_october_archive", "outcomes_inspected": False,
                  "command": ".venv/Scripts/python.exe scripts/madrid_stratified_intervals.py --month october --cohort core"}
        (folder / "OCTOBER_STATUS.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
        print("October v2 confirmation pending; use --cohort core after the archive is available", flush=True)
        return 2
    core_ids = set(pd.read_parquet(ROOT / "data/processed/madrid_core_counts.parquet", columns=["id"]).id)
    results, data_hashes = [], {}
    with threadpool_limits(limits=4):
        for cohort in cohorts:
            raw_path = ROOT / f"data/processed/madrid_{'core' if cohort == 'core' else 'big'}_counts.parquet"
            raw = pd.read_parquet(raw_path)
            if cohort == "transfer":
                raw = raw[~raw.id.isin(core_ids)].copy()
            if args.month == "october":
                raw = pd.concat([raw, pd.read_parquet(october)], ignore_index=True)
                data_hashes[str(october.relative_to(ROOT))] = sha256(october)
            raw, excluded_clock = unambiguous_clock_rows(raw)
            for target in protocol["targets"]:
                for horizon in protocol["horizons_minutes"]:
                    print(f"Day/night intervals {args.month} {cohort}: {target} +{horizon}min", flush=True)
                    frame, quality = forecast_frame(raw, target, horizon)
                    frame = frame[frame.split.isin(["validation", "test"])].copy()
                    artifact = joblib.load(model_dir / f"real_{target}_{horizon}min.joblib")
                    frame["pred"] = artifact["model"].predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                    start, end = ("2026-09-01", "2026-10-01") if args.month == "september" else (
                        protocol["confirmation_start"], protocol["confirmation_end_exclusive"])
                    r = evaluate(frame, target, start, end, protocol)
                    r.update({"cohort": cohort, "target": target, "horizon_minutes": horizon,
                              "quality": quality, "clock_rows_excluded": excluded_clock,
                              "detectors": int(frame[frame.fecha >= start].id.nunique())})
                    results.append(r)
                    (folder / f"{args.month}_checkpoint.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
                    print("  " + ", ".join(f"{k} {v['coverage']:.2%}" for k, v in r["stratified"].items())
                          + f"; all checks {r['all_periods_passed']}", flush=True)
                    del frame
                    gc.collect()
            del raw
            gc.collect()
    report = {"protocol": protocol, "registration": registration, "data_hashes": data_hashes,
              "status": "retrospective development" if args.month == "september" else "registered temporal confirmation",
              "results": results, "all_tasks_and_periods_passed": all(r["all_periods_passed"] for r in results),
              "point_models_refitted": False, "app_model_replaced": False}
    (folder / f"{args.month}_evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    lines = ["# Day/night uncertainty evaluation", "", report["status"], "",
             "Frozen point forecasts; daily radii use only outcomes observed before that day's midnight.",
             "Day/night labels use the target's local clock, not an unknown outcome. Units match each target.", "",
             "| Cohort | Target | Ahead | Global day | New day | Global night | New night | New overall | All pass |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        old, new = r["global"], r["stratified"]
        lines.append(f"| {r['cohort']} | {r['target']} | {r['horizon_minutes']} min | {old['daytime']['coverage']:.2%} | "
                     f"{new['daytime']['coverage']:.2%} | {old['night']['coverage']:.2%} | {new['night']['coverage']:.2%} | "
                     f"{new['overall']['coverage']:.2%} | {r['all_periods_passed']} |")
    lines += ["", "The prespecified empirical acceptance band is 78%-82% overall AND in each day/night period.",
              "Widths, sample counts and daily-bootstrap intervals are in the evidence JSON.",
              "September cohorts were already inspected; these new results are development evidence, not fresh confirmation.",
              "The unchanged method is registered for October, whose outcomes have not been inspected."]
    (folder / f"{args.month.upper()}_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
