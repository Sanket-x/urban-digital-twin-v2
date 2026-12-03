"""Check the availability of independent September and October morning counts."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.madrid_rain_match import HOLIDAYS  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402


def complete_mornings(path: Path, detector_ids: list[int], month: int) -> pd.Series:
    raw = pd.read_parquet(path, filters=[("id", "in", detector_ids)])
    valid_morning = (raw.fecha.dt.month.eq(month) & raw.fecha.dt.dayofweek.lt(5) & raw.fecha.dt.hour.eq(8)
                     & ~raw.fecha.dt.normalize().isin(HOLIDAYS))
    measurements, _ = clean_measurements(raw[valid_morning], "count")
    available = measurements.dropna(subset=["count"]).assign(day=lambda x: x.fecha.dt.normalize())
    quarters = available.groupby(["id", "day"]).size()
    return quarters[quarters.eq(4)].groupby(level="id").size()


def main() -> None:
    reports = ROOT / "reports/madrid_core"
    eligibility = reports / "october_simulation_check/additional_road_eligibility.csv"
    candidates = pd.read_csv(eligibility).query("eligible")[["id", "edge", "wide_alias", "complete_october_days"]].copy()
    detector_ids = candidates.id.tolist()
    data = ROOT / "data/processed"
    september = data / "madrid_core_counts.parquet"
    october = data / "madrid_core_counts_october.parquet"
    for month, path in [("september", september), ("october", october)]:
        n = 9 if month == "september" else 10
        candidates[f"{month}_days"] = candidates.id.map(complete_mornings(path, detector_ids, n)).fillna(0).astype(int)
    if not candidates.october_days.eq(candidates.complete_october_days).all():
        raise ValueError("Could not reproduce the prior October availability audit")
    candidates["complete_mornings"] = candidates.september_days + candidates.october_days
    result = {
        "period": "September and October 2026, 08:00–09:00 local time on nonholiday weekdays",
        "rule": "Exclude roads and aliases used in fitting or earlier spatial tests. Require all four quarters.",
        "minimum_complete_mornings_per_counter": 8,
        "candidate_roads": int(candidates.edge.nunique()),
        "roads_usable": int(candidates[candidates.complete_mornings.ge(8)].edge.nunique()),
        "largest_complete_morning_count": int(candidates.complete_mornings.max()),
        "candidate_observations": candidates.drop(columns="complete_october_days").to_dict(orient="records"),
        "inputs": {p.relative_to(ROOT).as_posix(): sha256(p) for p in (eligibility, september, october, Path(__file__))},
    }
    path = reports / "completion_checks/fresh_road_check.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f'{result["roads_usable"]} of {result["candidate_roads"]} fresh roads meet the observation threshold', flush=True)


if __name__ == "__main__":
    main()
