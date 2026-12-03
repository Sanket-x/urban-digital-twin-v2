"""Preregistered detector-cohort confirmation; keeps the six forecasting models and interval rule fixed."""
from __future__ import annotations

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

from scripts.madrid_evidence_report import verified_json  # noqa: E402
from scripts.madrid_online_intervals import past_only_radius  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, metrics, sha256  # noqa: E402


def evaluate_intervals(frame: pd.DataFrame, pred: np.ndarray, fallback: float, target: str) -> dict:
    errors = np.abs(frame.y.to_numpy() - pred)
    test = (frame.fecha >= "2026-09-01").to_numpy() & (frame.target_time < "2026-10-01").to_numpy()
    issue_days = frame.fecha.dt.normalize()
    times = frame.target_time.to_numpy()
    radii = np.full(len(frame), np.nan)
    for day in sorted(issue_days[test].unique()):
        mask = (issue_days == day).to_numpy() & test
        radii[mask] = past_only_radius(times, errors, pd.Timestamp(day), fallback)
    low = np.maximum(0, pred[test] - radii[test])
    high = pred[test] + radii[test]
    if target == "ocupacion":
        high = np.minimum(100, high)
    test_frame = frame[test]
    y = test_frame.y.to_numpy()
    covered = (y >= low) & (y <= high)
    per_day = pd.DataFrame({"day": test_frame.fecha.dt.strftime("%Y-%m-%d"), "covered": covered,
                            "width": high - low}).groupby("day").mean()
    rng = np.random.default_rng(20261116)
    daily = per_day.covered.to_numpy()
    bootstrap = rng.choice(daily, size=(2000, len(daily)), replace=True).mean(axis=1)
    day_mask = test_frame.fecha.dt.hour.between(7, 19).to_numpy()
    return {"coverage": float(covered.mean()), "mean_width": float((high - low).mean()),
            "days": len(per_day), "detectors": int(test_frame.id.nunique()), "n": len(y),
            "daily_coverage_ci95": np.quantile(bootstrap, [0.025, 0.975]).tolist(),
            "daytime_coverage": float(covered[day_mask].mean()), "night_coverage": float(covered[~day_mask].mean()),
            "point_forecast": metrics(y, pred[test]), "daily": per_day.reset_index().to_dict("records")}


def main() -> int:
    folder = ROOT / "reports/madrid_core/interval_confirmation"
    folder.mkdir(parents=True, exist_ok=True)
    original_folder = ROOT / "reports/madrid_core/validation"
    protocol_file = ROOT / "config/madrid_interval_transfer_confirmation.json"
    protocol = json.loads(protocol_file.read_text())
    inputs = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in (
        protocol_file, Path(__file__), ROOT / "data/processed/madrid_big_counts.parquet",
        ROOT / "data/processed/madrid_core_counts.parquet", ROOT / "src/experiments/madrid_validation.py",
        ROOT / "scripts/madrid_online_intervals.py")}
    models = {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p)
              for p in sorted((original_folder / "models").glob("*.joblib"))}
    registration = {"registered_at_utc": datetime.now(timezone.utc).isoformat(), "inputs": inputs, "models": models}
    registration_path = folder / "registration.json"
    if registration_path.exists():
        saved = json.loads(registration_path.read_text())
        if saved["inputs"] != inputs or saved["models"] != models:
            raise ValueError("Confirmation inputs or model files changed after registration")
    else:
        registration_path.write_text(json.dumps(registration, indent=2), encoding="utf-8")
    # Registration is persisted before any outcomes for the new cohort are read or predicted.
    core_ids = set(pd.read_parquet(ROOT / "data/processed/madrid_core_counts.parquet", columns=["id"]).id)
    raw = pd.read_parquet(ROOT / "data/processed/madrid_big_counts.parquet")
    raw = raw[~raw.id.isin(core_ids)].copy()
    if not len(raw) or len(set(raw.id) & core_ids):
        raise ValueError("Confirmation cohort is not disjoint from the core detector IDs")
    original = verified_json(original_folder / "evidence.json")
    results = []
    with threadpool_limits(limits=4):
        for old in original["forecast"]["results"]:
            target, horizon = old["target"], old["horizon_minutes"]
            print(f"Confirming {target} +{horizon}min on disjoint detector IDs", flush=True)
            frame, quality = forecast_frame(raw, target, horizon)
            frame = frame[frame.split.isin(["validation", "test"])].copy()
            model_file = original_folder / "models" / f"real_{target}_{horizon}min.joblib"
            model = joblib.load(model_file)["model"]
            pred = model.predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
            august = frame.split.eq("validation")
            # New-cohort August residuals are available before September; no method is selected with them.
            fallback = float(np.quantile(np.abs(frame.loc[august, "y"] - pred[august]), 0.8, method="higher"))
            result = evaluate_intervals(frame, pred, fallback, target)
            lo, hi = protocol["primary_coverage_acceptance_each_task"]
            result.update({"target": target, "horizon_minutes": horizon, "quality": quality,
                           "passed": lo <= result["coverage"] <= hi and result["days"] == 30})
            daily = result.pop("daily")
            pd.DataFrame(daily).to_csv(folder / f"{target}_{horizon}min_daily.csv", index=False)
            results.append(result)
            (folder / "checkpoint.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
            print(f"  coverage {result['coverage']:.2%}, {result['detectors']} detectors, passed {result['passed']}", flush=True)
    report = {"protocol": protocol, "registered_at_utc": json.loads(registration_path.read_text())["registered_at_utc"],
              "inputs": inputs, "models": models, "cohort_raw_detectors": int(raw.id.nunique()),
              "excluded_core_detector_ids": len(core_ids), "results": results,
              "confirmation_passed": all(r["passed"] for r in results),
              "scope": "Preregistered spatial detector-cohort confirmation within Madrid; October temporal test remains separate",
              "point_models_refitted": False, "app_model_replaced": False}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    lines = ["# Independent detector-cohort interval confirmation", "", report["scope"], "",
             "All core detector IDs are excluded. Frozen models and the 7-day rule were registered before new-cohort prediction.",
             "Historical input profiles use April-July context at transfer detectors; the point models are not refitted.", "",
             "| Target | Ahead | New detectors | Coverage | 95% daily-bootstrap interval | Width | Pass |",
             "|---|---|---|---|---|---|---|"]
    for r in results:
        ci = r["daily_coverage_ci95"]
        lines.append(f"| {r['target']} | {r['horizon_minutes']} min | {r['detectors']} | {r['coverage']:.2%} | "
                     f"{ci[0]:.1%}-{ci[1]:.1%} | {r['mean_width']:.3f} | {r['passed']} |")
    lines += ["", f"All six primary checks passed: **{report['confirmation_passed']}**.",
              "Acceptance was 78%-82% marginal coverage on all 30 days per task, fixed before prediction.",
              "This is not a universal guarantee, an independent-month confirmation or evidence about traffic-control outcomes."]
    (folder / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
