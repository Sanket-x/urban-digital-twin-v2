"""Export frozen, past-only forecast intervals for the Madrid measured-traffic replay."""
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

from scripts.madrid_october_confirm import unambiguous_clock_rows  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, sha256  # noqa: E402
from src.experiments.stratified_intervals import daytime, stratified_radius  # noqa: E402


def main() -> None:
    base = ROOT / "reports/madrid_core"
    historical = ROOT / "data/processed/madrid_core_counts.parquet"
    registration_path = base / "confirmation_october/registration.json"
    protocol_path = ROOT / "config/madrid_stratified_intervals.json"
    model_dir = base / "validation/models"
    expected = json.loads(registration_path.read_text())["model_sha256"]
    got = {p.name: sha256(p) for p in model_dir.glob("*.joblib")}
    if expected != got or len(got) != 6:
        raise ValueError("Forecast model hashes differ from frozen October model registration")
    protocol = json.loads(protocol_path.read_text())
    raw, _ = unambiguous_clock_rows(pd.read_parquet(historical))
    outputs = []
    with threadpool_limits(limits=3):
        for target, label in {"count": "flow", "ocupacion": "occupancy", "vmed": "speed"}.items():
            for horizon in (15, 30):
                frame, _ = forecast_frame(raw, target, horizon)
                frame = frame[frame.split.isin(["validation", "test"])].copy()
                artifact = joblib.load(model_dir / f"real_{target}_{horizon}min.joblib")
                max_value = 100 if target == "ocupacion" else None
                prediction = artifact["model"].predict(frame[FEATURES]).clip(0, max_value)
                times = frame.target_time.to_numpy()
                periods = daytime(times)
                errors = np.abs(frame.y.to_numpy() - prediction)
                validation = frame.split.eq("validation").to_numpy()
                days = frame.fecha.dt.normalize().to_numpy()
                keep = frame.split.eq("test").to_numpy()
                radii = np.full(len(frame), np.nan)
                for period in (False, True):
                    fallback = float(np.quantile(errors[validation & (periods == period)], .8, method="higher"))
                    for day in np.unique(days[keep]):
                        use = keep & (days == day) & (periods == period)
                        if use.any():
                            radii[use] = stratified_radius(times, errors, pd.Timestamp(day), period, fallback,
                                                           protocol["window_days"], protocol["min_samples"])
                x = frame.loc[keep].copy()
                p, r = prediction[keep], radii[keep]
                if not np.isfinite(r).all():
                    raise ValueError("Replay contains a forecast without a calibrated interval")
                recent = np.select([x[c].notna() for c in ("current", "lag_15", "lag_30", "lag_45")],
                                   [0, 15, 30, 45], default=-1)
                outputs.append(pd.DataFrame({"detector": x.id.to_numpy(), "metric": label, "horizon": horizon,
                                             "day": x.fecha.dt.strftime("%Y-%m-%d").to_numpy(),
                                             "slot": (x.fecha.dt.hour * 4 + x.fecha.dt.minute // 15).to_numpy(),
                                             "target_time": x.target_time.dt.strftime("%Y-%m-%dT%H:%M").to_numpy(),
                                             "point": p, "low": (p - r).clip(0, max_value),
                                             "high": (p + r).clip(0, max_value), "reading_age_minutes": recent}))
                print(f"Prepared {label} +{horizon} for {len(x):,} September replay records", flush=True)
    replay = pd.concat(outputs, ignore_index=True).sort_values(["day", "detector", "metric", "horizon", "slot"])
    if replay.duplicated(["day", "detector", "metric", "horizon", "slot"]).any():
        raise ValueError("Replay keys are not unique")
    dest = ROOT / "data/processed/madrid_forecast_replay.parquet"
    partial = dest.with_suffix(".part.parquet")
    replay.to_parquet(partial, index=False, row_group_size=65_536)
    partial.replace(dest)
    manifest = {"rows": len(replay), "days": int(replay.day.nunique()), "detectors": int(replay.detector.nunique()),
                "selection": "September historical replay from evaluated records; actual future observations are not exported",
                "time": "Europe/Madrid local clock", "coverage": "nominal 80% from the frozen day/night method",
                "models": got, "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in
                    (historical, protocol_path, registration_path, Path(__file__),
                     ROOT / "src/experiments/madrid_validation.py", ROOT / "src/experiments/stratified_intervals.py")},
                "output_sha256": sha256(dest)}
    folder = base / "forecast_replay"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
