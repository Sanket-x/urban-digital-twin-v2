"""Evaluate frozen Madrid point forecasts on October detectors outside the training cohort."""
from __future__ import annotations

import gc
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.data.madrid import read_month  # noqa: E402
from src.experiments.madrid_validation import FEATURES, TARGETS, day_comparison, forecast_frame, sha256  # noqa: E402


def main() -> None:
    base = ROOT / "reports/madrid_core"
    out = base / "october_transfer"
    out.mkdir(parents=True, exist_ok=True)
    archive = ROOT / "data/raw/madrid/traffic/10-2026.zip"
    original = ROOT / "data/processed/madrid_core_counts.parquet"
    wide_path = ROOT / "data/processed/madrid_big_counts.parquet"
    model_dir = base / "validation/models"
    registration = base / "confirmation_october/registration.json"
    models = {p.name: sha256(p) for p in model_dir.glob("*.joblib")}
    if len(models) != 6 or models != json.loads(registration.read_text())["model_sha256"]:
        raise ValueError("Expected all six frozen forecast models")
    core_ids = set(pd.read_parquet(original, columns=["id"]).id)
    wide = pd.read_parquet(wide_path)
    wide = wide[~wide.id.isin(core_ids)].copy()
    candidates = set(wide[wide.fecha.lt("2026-08-01")].id)
    protocol = {"models": models, "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in
                (archive, original, wide_path, registration, Path(__file__), ROOT / "src/experiments/madrid_validation.py")},
                "design": "All available wide-network detectors outside original core cohort, needing pre-August local history",
                "point_models_retrained": False, "original_detector_ids_excluded": len(core_ids),
                "eligible_detectors_with_local_history": len(candidates), "period": "October 2026",
                "limitation": "Point-model transfer within Madrid with local historical profiles and lagged measurements."}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    current = read_month(archive, candidates, chunksize=1_000_000)
    if current.empty or not set(current.id).issubset(candidates) or not current.fecha.between(
            "2026-10-01", "2026-10-31 23:59:59").all():
        raise ValueError("Unexpected October dates or detector cohort")
    raw, clock_rows = unambiguous_clock_rows(pd.concat([wide, current], ignore_index=True))
    rows = []
    with threadpool_limits(limits=3):
        for target, unit in TARGETS.items():
            for horizon in (15, 30):
                frame, _ = forecast_frame(raw, target, horizon)
                f = frame[frame.fecha.ge("2026-10-01") & frame.target_time.lt("2026-11-01")].copy()
                if set(f.id) & core_ids or f.empty:
                    raise ValueError("A core ID leaked into transfer or the task is empty")
                model = joblib.load(model_dir / f"real_{target}_{horizon}min.joblib")["model"]
                pred = model.predict(f[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                pers = f.current.fillna(f.historical).to_numpy()
                y = f.y.to_numpy()
                pmae, bmae = float(abs(y - pred).mean()), float(abs(y - pers).mean())
                row = {"target": target, "unit": unit, "horizon": horizon, "observations": len(f),
                       "detectors": int(f.id.nunique()), "forecast_mae": pmae, "persistence_mae": bmae,
                       "relative_improvement_pct": 100 * (1 - pmae / bmae),
                       "paired_day_comparison": day_comparison(f, pred, pers)}
                rows.append(row)
                print(f"{target} +{horizon} min, {row['detectors']} detectors, improvement {row['relative_improvement_pct']:.1f}%", flush=True)
                del frame, f
                gc.collect()
    (out / "evidence.json").write_text(json.dumps({"protocol": protocol, "october_rows": len(current),
                                                  "ambiguous_clock_rows_excluded": clock_rows, "results": rows},
                                                 indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
