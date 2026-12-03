"""Exploratory past-only uncertainty adaptation for the frozen real-data forecasting models.

At each issuance-day boundary, use only errors whose target timestamps are before that midnight.
No forecasting model is retrained and no future test errors enter a prediction interval.
This protocol was added after inspecting the initial test coverage; report it as exploratory.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_evidence_report import verified_json  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, sha256  # noqa: E402


def past_only_radius(times: np.ndarray, errors: np.ndarray, issue_day: pd.Timestamp,
                     fallback: float, window_days: int = 7) -> float:
    cutoff = issue_day.to_datetime64()
    begin = (issue_day - pd.Timedelta(days=window_days)).to_datetime64()
    known = errors[(times < cutoff) & (times >= begin)]
    return float(np.quantile(known, 0.8, method="higher")) if len(known) >= 100 else fallback


def main() -> int:
    folder = ROOT / "reports/madrid_core/validation"
    original = verified_json(folder / "evidence.json")
    counts_path = ROOT / "data/processed/madrid_core_counts.parquet"
    raw = pd.read_parquet(counts_path)
    results, model_hashes = [], {}
    with threadpool_limits(limits=4):
        for r in original["forecast"]["results"]:
            target, horizon = r["target"], r["horizon_minutes"]
            print(f"Past-only uncertainty: {target} +{horizon}min", flush=True)
            model_path = folder / "models" / f"real_{target}_{horizon}min.joblib"
            model_hashes[str(model_path.relative_to(ROOT)).replace("\\", "/")] = sha256(model_path)
            model = joblib.load(model_path)["model"]
            frame, _ = forecast_frame(raw, target, horizon)
            frame = frame[frame.split.isin(["validation", "test"])].copy()
            pred = model.predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
            errors = np.abs(frame.y.to_numpy() - pred)
            times = frame.target_time.to_numpy()
            test = frame.split.eq("test").to_numpy()
            radii = np.full(len(frame), np.nan)
            days = frame.fecha.dt.normalize()
            for day in sorted(days[test].unique()):
                mask = (days == day).to_numpy() & test
                radii[mask] = past_only_radius(times, errors, pd.Timestamp(day), r["interval80"]["radius"])
            lower = np.maximum(0, pred[test] - radii[test])
            upper = pred[test] + radii[test]
            if target == "ocupacion":
                upper = np.minimum(100, upper)
            y = frame.loc[test, "y"].to_numpy()
            row = {"target": target, "horizon_minutes": horizon,
                   "fixed_august_coverage": r["interval80"]["coverage"],
                   "adaptive_coverage": float(((y >= lower) & (y <= upper)).mean()),
                   "adaptive_mean_width": float((upper - lower).mean()),
                   "fixed_mean_width": r["interval80"]["mean_width"], "n": len(y)}
            results.append(row)
            print(f"  coverage: {row['fixed_august_coverage']:.1%} -> {row['adaptive_coverage']:.1%}", flush=True)
    evidence = {"status": "exploratory; proposed after inspecting the original September coverage",
                "protocol": "80th percentile of last 7 days' observed absolute residuals; daily update before issuance day; no future labels",
                "point_models_refitted": False, "app_model_replaced": False, "results": results,
                "limitations": ["No formal coverage guarantee under drift", "Needs confirmation on a new time period",
                                "Past test observations update uncertainty only after they become available"],
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (counts_path, Path(__file__), ROOT / "src/experiments/madrid_validation.py",
                            folder / "evidence.json")}, "models": model_hashes}
    (folder / "online_intervals.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    lines = ["# Exploratory adaptive uncertainty", "", evidence["status"], "", evidence["protocol"], "",
             "| Target | Ahead | Fixed coverage | Adaptive coverage | Fixed width | Adaptive width |",
             "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['target']} | {r['horizon_minutes']} min | {r['fixed_august_coverage']:.1%} | "
                     f"{r['adaptive_coverage']:.1%} | {r['fixed_mean_width']:.3f} | {r['adaptive_mean_width']:.3f} |")
    lines += ["", "Nominal coverage is 80%. Wider intervals must be reported alongside coverage.",
              "No point model or application model was changed. Confirm on a new time period before making a confirmatory claim."]
    (folder / "ONLINE_INTERVALS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
