"""Complete the preregistered October secondary checks without fitting or selecting anything."""
from __future__ import annotations

import gc
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.madrid_followup_report import checked  # noqa: E402
from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.experiments.madrid_validation import FEATURES, day_comparison, forecast_frame, metrics, sha256  # noqa: E402


def main() -> int:
    import joblib
    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits

    base = ROOT / "reports/madrid_core"
    folder = base / "confirmation_october"
    original_path = folder / "evidence.json"
    stratified_path = base / "stratified_intervals/october_evidence.json"
    original, stratified = checked(original_path), checked(stratified_path)
    for collection in (stratified["registration"]["inputs"], stratified["registration"]["models"]):
        for name, expected in collection.items():
            if sha256(ROOT / name) != expected:
                raise ValueError(f"Frozen uncertainty file changed: {name}")
    registration_path = folder / "registration.json"
    registration = json.loads(registration_path.read_text(encoding="utf-8"))
    protocol_path = ROOT / "config/madrid_october_confirmation.json"
    if sha256(protocol_path) != registration["protocol_sha256"]:
        raise ValueError("Original confirmation protocol changed")
    model_dir = base / "validation/models"
    current_models = {p.name: sha256(p) for p in sorted(model_dir.glob("*.joblib"))}
    if current_models != registration["model_sha256"] or len(current_models) != 6:
        raise ValueError("The registered six point models changed")
    expected = {(t, h) for t in original["protocol"]["targets"]
                for h in original["protocol"]["horizons_minutes"]}
    old_rows = {(r["target"], r["horizon_minutes"]): r for r in original["results"]}
    new_rows = {(r["target"], r["horizon_minutes"]): r for r in stratified["results"]}
    if (set(old_rows) != expected or set(new_rows) != expected
            or len(original["results"]) != 6 or len(stratified["results"]) != 6):
        raise ValueError("Confirmation must include each registered task exactly once")
    required_days = original["protocol"]["required_confirmation_days"]
    lo, hi = original["protocol"]["primary_coverage_acceptance_each_task"]
    v2_lo, v2_hi = stratified["protocol"]["acceptance_overall_and_each_period"]
    for key in expected:
        old, new = old_rows[key], new_rows[key]
        if new["cohort"] != "core" or old["days"] != required_days:
            raise ValueError("Confirmation cohort or duration differs from the registration")
        if old["passed"] != (lo <= old["coverage"] <= hi):
            raise ValueError("Stored original pass flag disagrees with its fixed coverage gate")
        for period in ("overall", "daytime", "night"):
            group = new["stratified"][period]
            if group["days"] != required_days or group["n"] <= 0:
                raise ValueError("Every period must cover all 31 confirmation days")
            if group["passed"] != (v2_lo <= group["coverage"] <= v2_hi):
                raise ValueError("Stored day/night pass flag disagrees with its fixed gate")
        # The v2 runner also evaluates the unchanged original global method.
        global_row = new["global"]["overall"]
        if (old["n"] != global_row["n"]
                or not np.isclose(old["coverage"], global_row["coverage"], rtol=0, atol=1e-12)
                or not np.isclose(old["mean_width"], global_row["mean_width"], rtol=0, atol=1e-12)):
            raise ValueError("The two frozen runners disagree about the original method")

    historical_path = ROOT / "data/processed/madrid_core_counts.parquet"
    october_path = ROOT / "data/processed/madrid_core_counts_october.parquet"
    historical, october = pd.read_parquet(historical_path), pd.read_parquet(october_path)
    if (not len(october) or len(set(october.id) - set(historical.id))
            or not october.fecha.between("2026-10-01", "2026-10-31 23:59:59").all()):
        raise ValueError("October data are outside the registered month or detector cohort")
    raw, excluded_clock = unambiguous_clock_rows(pd.concat([historical, october], ignore_index=True))
    data_quality = {"october_raw_rows": len(october), "october_raw_detectors": int(october.id.nunique()),
                    "october_raw_days": int(october.fecha.dt.normalize().nunique()),
                    "ambiguous_clock_rows_excluded": excluded_clock,
                    "first": str(october.fecha.min()), "last": str(october.fecha.max())}
    del historical, october
    gc.collect()
    results = []
    with threadpool_limits(limits=4):
        for target in original["protocol"]["targets"]:
            for horizon in original["protocol"]["horizons_minutes"]:
                frame, _ = forecast_frame(raw, target, horizon)
                frame = frame[(frame.fecha >= original["protocol"]["confirmation_start"]) &
                              (frame.target_time < original["protocol"]["confirmation_end_exclusive"])].copy()
                old, new = old_rows[target, horizon], new_rows[target, horizon]
                if len(frame) != old["n"] or frame.id.nunique() != old["detectors"]:
                    raise ValueError("Secondary checks must use the primary check's exact rows")
                artifact = joblib.load(model_dir / f"real_{target}_{horizon}min.joblib")
                prediction = artifact["model"].predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                persistence = frame.current.fillna(frame.historical).to_numpy()
                y = frame.y.to_numpy()
                point, baseline = metrics(y, prediction), metrics(y, persistence)
                paired = day_comparison(frame, prediction, persistence)
                row = {"target": target, "horizon_minutes": horizon, "n": len(frame),
                       "detectors": int(frame.id.nunique()), "point_forecast": point,
                       "persistence": baseline, "paired_days_vs_persistence": paired,
                       "mae_reduction_percent": 100 * (1 - point["mae"] / baseline["mae"]),
                       "original_intervals": {**old, "day_night_and_bootstrap": new["global"]},
                       "stratified_intervals": new["stratified"]}
                results.append(row)
                daily = pd.DataFrame({"target_day": frame.target_time.dt.strftime("%Y-%m-%d"),
                                      "model_absolute_error": np.abs(y - prediction),
                                      "persistence_absolute_error": np.abs(y - persistence)})
                daily.groupby("target_day").agg(["mean", "size"]).to_csv(
                    folder / f"{target}_{horizon}min_point_daily.csv")
                print(f"October secondary {target} +{horizon}: MAE {point['mae']:.4f}; "
                      f"persistence {baseline['mae']:.4f}; reduction {row['mae_reduction_percent']:.2f}%", flush=True)
                del frame, prediction, persistence, y, daily
                gc.collect()

    baseline_path = base / "continuation/resume_baseline.json"
    protected = json.loads(baseline_path.read_text(encoding="utf-8"))["files"]
    changed = [name for name, digest in protected.items() if not (ROOT / name).is_file()
               or sha256(ROOT / name) != digest]
    if changed:
        raise ValueError(f"Protected application/model/protocol files changed: {changed}")
    inputs = [Path(__file__), original_path, stratified_path, registration_path, protocol_path,
              historical_path, october_path, baseline_path, folder / "data_manifest.json",
              base / "october_resume/import_manifest.json", ROOT / "src/experiments/madrid_validation.py"]
    report = {"status": "completed secondary checks for the registered October confirmation",
              "selection_performed": False, "point_models_refitted": False, "app_model_replaced": False,
              "application_files_unchanged": True, "protected_files_checked": len(protected),
              "primary_original_passed": original["confirmation_passed"],
              "primary_day_night_passed": stratified["all_tasks_and_periods_passed"],
              "all_tasks_and_periods_have_31_days": True, "two_frozen_runners_agree": True,
              "data_quality": data_quality, "results": results,
              "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in inputs},
              "models": {f"reports/madrid_core/validation/models/{name}": digest
                         for name, digest in current_models.items()}}
    (folder / "secondary_diagnostics.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n",
                                                      encoding="utf-8")
    print(f"Verified {len(protected)} protected files, both runners' agreement and all 31 evaluation days", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
