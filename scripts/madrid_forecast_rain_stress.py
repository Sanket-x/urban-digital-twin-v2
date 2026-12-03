"""Compare frozen forecast error across measured wet and matched dry Madrid hours."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from scripts.madrid_rain_match import HOLIDAYS, MADRID, read_precipitation, weather_classes  # noqa: E402
from src.experiments.madrid_validation import FEATURES, TARGETS, forecast_frame, sha256  # noqa: E402


def main() -> None:
    hist = ROOT / "data/processed/madrid_core_counts.parquet"
    oct_ = ROOT / "data/processed/madrid_core_counts_october.parquet"
    weather = ROOT / "data/raw/madrid/weather/hourly_from_2025.csv"
    base = ROOT / "reports/madrid_core"
    out = base / "completion_checks"
    out.mkdir(parents=True, exist_ok=True)
    files = sorted((base / "validation/models").glob("*.joblib"))
    models = {p.name: sha256(p) for p in files}
    if len(models) != 6 or models != json.loads((base / "confirmation_october/registration.json").read_text())["model_sha256"]:
        raise ValueError("The frozen models do not match the original registration")
    exposure = weather_classes(read_precipitation(weather, 107), "local", .2)
    raw, _ = unambiguous_clock_rows(pd.concat([pd.read_parquet(hist), pd.read_parquet(oct_)], ignore_index=True))
    results = []
    with threadpool_limits(limits=2):
        for target in TARGETS:
            for h in (15, 30):
                frame, _ = forecast_frame(raw, target, h)
                d = frame[frame.fecha.ge("2026-09-01") & frame.target_time.lt("2026-11-01")].copy()
                d["day"] = d.target_time.dt.normalize()
                d = d[~d.day.isin(HOLIDAYS)].copy()
                model = joblib.load(base / "validation/models" / f"real_{target}_{h}min.joblib")["model"]
                d["model_error"] = (d.y - model.predict(d[FEATURES]).clip(0, 100 if target == "ocupacion" else None)).abs()
                d["persistence_error"] = (d.y - d.current.fillna(d.historical)).abs()
                d["hour_end"] = d.target_time.dt.tz_localize(MADRID, ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC").dt.ceil("h")
                d = d.merge(exposure, on="hour_end", how="left", validate="many_to_one")
                d["month"] = d.target_time.dt.month
                fields = ["id", "month", "weekday", "slot"]
                dry = d[d["class"].eq("dry")].groupby(fields).model_error.agg(dry_error="mean", n_dry="size")
                wet = d[d["class"].eq("wet")].merge(dry[dry.n_dry.ge(2)], on=fields, how="inner", validate="many_to_one")
                day = wet.groupby("day")[["model_error", "persistence_error", "dry_error"]].mean()
                if day.empty or day.persistence_error.mean() == 0:
                    raise ValueError("No informative matched wet forecast observations")
                row = {"target": target, "ahead": h, "shared_wet_hours": int(wet.hour_end.nunique()), "wet_days": len(day),
                       "scored_rows": len(wet), "wet_mae": float(day.model_error.mean()), "dry_mae": float(day.dry_error.mean()),
                       "wet_persistence_mae": float(day.persistence_error.mean()),
                       "wet_improvement_pct": float(100 * (1 - day.model_error.mean() / day.persistence_error.mean()))}
                results.append(row)
                print(row, flush=True)
    evidence = {"study": "September–October 2026, Hortaleza rain cut-off 0.2 mm/hour. Initially frozen models, retrospective regime test.",
                "matching": "Same detector, month, weekday, 15-minute slot; two or more dry dates; wet dates equally weighted",
                "outcome": "Rain is used only to select forecast outcomes after predictions. It is not a model feature.",
                "models": models, "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (hist, oct_, weather, Path(__file__))},
                "results": results}
    (out / "forecast_rain_stress.json").write_text(json.dumps(evidence, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
