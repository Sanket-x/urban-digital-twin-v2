"""Turn the Madrid calibration into demand files the simulation runner uses for every Madrid scenario.

Writes into the network folder (default networks/madrid_core/):

    demand_routes.csv    route table (edges, weight = vehicles/h, weekday 07:30-09:00): the routes that
                         SUMO routeSampler fitted to the real detector counts
    traffic_day.json     measured hourly demand curve (weekday and weekend, peak hour = 1) from the
                         same detector counts, used by the 24-hour (diurnal) profile
    observed_demand.json where both came from, the measured peak-hour rate and the calibration status

The runner (src/simulation/runner.py: observed_demand) picks these files up automatically, so
Greater Noida keeps its synthetic demand and Madrid gets demand estimated from real counts.

    python scripts/madrid_demand.py --calibration experiments/madrid/v3
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COUNTS = ROOT / "data" / "processed" / "madrid_core_counts.parquet"
MIN_VALID_SHARE = 0.9          # detectors used for the day curve must report >= 90 % of their 15-min slots


def route_table(routes: Path, window_h: float) -> tuple[list[tuple[str, float]], int, int]:
    """(edges, vehicles/h) for every distinct route in a routes file; also vehicle and OD-pair counts."""
    pat = re.compile(r'<route edges="([^"]+)"')
    c: Counter = Counter()
    for m in pat.finditer(routes.read_text(encoding="utf-8")):
        if len(m.group(1).split()) >= 2:
            c[m.group(1)] += 1
    rows = [(r, round(n / window_h, 3)) for r, n in c.most_common()]
    pairs = {(r.split()[0], r.split()[-1]) for r in c}
    return rows, sum(c.values()), len(pairs)


def day_curve(counts_path: Path) -> dict:
    """Mean vehicles per hour over reliable detectors, weekday (Mon-Fri) and weekend, scaled to peak = 1."""
    import pandas as pd

    df = pd.read_parquet(counts_path, columns=["id", "fecha", "count", "valid"])
    share = df.groupby("id")["valid"].mean()
    good = share[share >= MIN_VALID_SHARE].index
    v = df[df.valid & df.id.isin(good)].copy()
    v["date"] = v.fecha.dt.date
    v["hour"] = v.fecha.dt.hour
    v["weekend"] = v.fecha.dt.dayofweek >= 5
    # per detector-hour mean first, so a missing slot does not look like a quiet hour
    per = v.groupby(["weekend", "id", "date", "hour"])["count"].mean().mul(4).reset_index()
    hourly = per.groupby(["weekend", "hour"])["count"].sum() / per.groupby(["weekend", "hour"])["date"].nunique()
    out = {"detectors": int(len(good)), "days": int(v.date.nunique())}
    for name, flag in (("weekday", False), ("weekend", True)):
        h = hourly.loc[flag].reindex(range(24)).fillna(0.0)
        out[name] = [round(float(x), 3) for x in (h / h.max())]
        out[f"{name}_peak_hour"] = int(h.idxmax())
        out[f"{name}_peak_vph_detectors"] = round(float(h.max()), 0)
    return out


def main() -> int:
    from src.experiments.madrid_calibration import INTERVALS

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--calibration", required=True, help="calibration folder (scripts/madrid_pipeline.py --out)")
    ap.add_argument("--network-dir", default=str(ROOT / "networks" / "madrid_core"))
    ap.add_argument("--peak-vph", type=int, default=None,
                    help="'peak' level in veh/h (default: the measured AM peak of the calibration)")
    args = ap.parse_args()

    cal = (ROOT / args.calibration).resolve()
    net_dir = Path(args.network_dir).resolve()
    summary = json.loads((cal / "summary.json").read_text(encoding="utf-8"))
    window_h = INTERVALS * 900 / 3600.0
    rows, n_veh, n_pairs = route_table(cal / "calibrated_fixed.rou.xml", window_h)
    with open(net_dir / "demand_routes.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["edges", "weight"])
        w.writerows(rows)
    (net_dir / "demand_od.csv").unlink(missing_ok=True)      # earlier OD-only format
    day = day_curve(COUNTS)
    (net_dir / "traffic_day.json").write_text(json.dumps(
        {"weekday": day["weekday"], "weekend": day["weekend"],
         "source": "Ayuntamiento de Madrid traffic detector counts (CC BY 4.0), April-September 2026"},
        indent=1), encoding="utf-8")
    am_peak = round(n_veh / window_h)
    peak = args.peak_vph or am_peak
    meta = {
        "od_source": f"SUMO routeSampler fitted to real detector counts, weekday 07:30-09:00 ({cal.name})",
        "routes": len(rows), "od_pairs": n_pairs, "vehicles_in_window": n_veh,
        "am_peak_vph": am_peak,
        # same three levels as Greater Noida, as shares of the measured weekday AM peak
        "levels": {"low": round(0.5 * peak), "medium": round(0.75 * peak), "peak": peak},
        "profiles": {"low": "uniform", "medium": "uniform", "peak": "peaked"},
        "day_curve": {k: v for k, v in day.items() if k not in ("weekday", "weekend")},
        "calibration": {k: summary.get(k) for k in ("calibration", "validation") if k in summary},
        "calibrated": bool(summary.get("calibration", {}).get("geh_lt5_share", 0) >= 0.85),
    }
    (net_dir / "observed_demand.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
