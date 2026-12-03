"""Independent-month interval confirmation, ready to run when the official October ZIP is available.

The protocol/models are frozen in registration.json before download. Nothing is trained on October.
Ambiguous Madrid clock-change timestamps are excluded rather than guessed or averaged.
"""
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

from scripts.madrid_online_intervals import past_only_radius  # noqa: E402
from src.experiments.madrid_validation import FEATURES, forecast_frame, sha256  # noqa: E402


def unambiguous_clock_rows(data: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """A naive repeated-clock label does not identify a unique instant; exclude the entire ambiguous slot."""
    labels = pd.DatetimeIndex(data.fecha.unique())
    localized = labels.tz_localize("Europe/Madrid", ambiguous="NaT", nonexistent="NaT")
    ambiguous = set(labels[localized.isna()])
    mask = data.fecha.isin(ambiguous)
    return data[~mask].copy(), int(mask.sum())


def main() -> int:
    protocol_path = ROOT / "config/madrid_october_confirmation.json"
    protocol = json.loads(protocol_path.read_text())
    folder = ROOT / "reports/madrid_core/confirmation_october"
    folder.mkdir(parents=True, exist_ok=True)
    quality_registration = {"created_at_utc": datetime.now(timezone.utc).isoformat(),
                            "protocol_sha256": sha256(protocol_path), "code_sha256": sha256(Path(__file__)),
                            "clock_rule": "Exclude all ambiguous/nonexistent Europe/Madrid local labels; never guess DST folds"}
    quality_path = folder / "clock_quality_registration.json"
    if quality_path.exists():
        old = json.loads(quality_path.read_text())
        if any(old[k] != quality_registration[k] for k in ("protocol_sha256", "code_sha256", "clock_rule")):
            raise ValueError("Confirmation quality protocol changed after registration")
    else:
        quality_path.write_text(json.dumps(quality_registration, indent=2), encoding="utf-8")
    counts_file = ROOT / "data/processed/madrid_core_counts_october.parquet"
    if not counts_file.exists():
        from scripts.madrid_october_download import main as download

        try:
            download()
        except Exception as error:
            status = {"status": "blocked_data_unavailable", "error": str(error),
                      "download_url": protocol["download_url"],
                      "manual_file": "data/raw/madrid/traffic/10-2026.zip",
                      "command": ".venv/Scripts/python.exe scripts/madrid_october_confirm.py",
                      "confirmation_passed": None, "outcomes_inspected": False, "app_model_replaced": False}
            (folder / "STATUS.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
            print("October confirmation pending: local downloader cannot obtain the archive.", flush=True)
            print(f"Save the official ZIP to {ROOT / status['manual_file']} and rerun this command.", flush=True)
            return 2
    registration = json.loads((folder / "registration.json").read_text())
    if registration["protocol_sha256"] != sha256(protocol_path):
        raise ValueError("October protocol no longer matches registration")
    models_dir = ROOT / "reports/madrid_core/validation/models"
    if any(sha256(models_dir / name) != digest for name, digest in registration["model_sha256"].items()):
        raise ValueError("A point model changed after preregistration")
    original = pd.read_parquet(ROOT / "data/processed/madrid_core_counts.parquet")
    new = pd.read_parquet(counts_file)
    if len(set(new.id) - set(original.id)):
        raise ValueError("October contains IDs outside the original cohort")
    joined, excluded_clock_rows = unambiguous_clock_rows(pd.concat([original, new], ignore_index=True))
    results = []
    with threadpool_limits(limits=4):
        for target in protocol["targets"]:
            for horizon in protocol["horizons_minutes"]:
                frame, quality = forecast_frame(joined, target, horizon)
                frame = frame[frame.fecha >= "2026-09-01"].copy()
                model_path = models_dir / f"real_{target}_{horizon}min.joblib"
                artifact = joblib.load(model_path)
                pred = artifact["model"].predict(frame[FEATURES]).clip(0, 100 if target == "ocupacion" else None)
                errors = np.abs(frame.y.to_numpy() - pred)
                times = frame.target_time.to_numpy()
                test = ((frame.fecha >= protocol["confirmation_start"]) &
                        (frame.target_time < protocol["confirmation_end_exclusive"])).to_numpy()
                days = frame.fecha.dt.normalize()
                radii = np.full(len(frame), np.nan)
                for day in sorted(days[test].unique()):
                    mask = (days == day).to_numpy() & test
                    radii[mask] = past_only_radius(times, errors, pd.Timestamp(day), artifact["interval_radius_80"])
                low = np.maximum(0, pred[test] - radii[test])
                high = pred[test] + radii[test]
                if target == "ocupacion":
                    high = np.minimum(100, high)
                y = frame.loc[test, "y"].to_numpy()
                covered = (y >= low) & (y <= high)
                per_day = pd.DataFrame({"day": days[test].to_numpy(), "covered": covered}).groupby("day").mean()
                row = {"target": target, "horizon_minutes": horizon, "coverage": float(covered.mean()),
                       "mean_width": float((high - low).mean()), "days": len(per_day), "n": len(y),
                       "detectors": int(frame.loc[test, "id"].nunique()), "quality": quality}
                lo, hi = protocol["primary_coverage_acceptance_each_task"]
                row["passed"] = lo <= row["coverage"] <= hi and row["days"] == protocol["required_confirmation_days"]
                results.append(row)
                per_day.to_csv(folder / f"{target}_{horizon}min_daily.csv")
                print(f"October {target} +{horizon}: coverage {row['coverage']:.2%}, passed {row['passed']}", flush=True)
    report = {"status": "completed", "protocol": protocol, "results": results,
              "confirmation_passed": all(r["passed"] for r in results), "ambiguous_clock_rows_excluded": excluded_clock_rows,
              "point_models_refitted": False, "app_model_replaced": False,
              "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                         (protocol_path, counts_file, Path(__file__), quality_path,
                          ROOT / "scripts/madrid_online_intervals.py", ROOT / "src/experiments/madrid_validation.py")}}
    (folder / "evidence.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    (folder / "STATUS.json").write_text(json.dumps({"status": "completed", "confirmation_passed": report["confirmation_passed"]}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
