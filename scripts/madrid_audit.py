"""Audit frozen Madrid calibration and test its fixed profile against September weekdays.

No fitting, no application changes. Reproduce: python scripts/madrid_audit.py
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import clean_measurements, sha256  # noqa: E402


def audit_metrics(frame: pd.DataFrame) -> dict:
    if frame.empty or frame.edge.duplicated().any():
        raise ValueError("Calibration evidence must contain unique, nonempty road rows")
    values = frame[["simulated_vph", "observed_vph"]].to_numpy(float)
    if not np.isfinite(values).all() or (values < 0).any():
        raise ValueError("Calibration evidence must contain finite, nonnegative counts")
    g = geh(values[:, 0], values[:, 1])
    return {"roads": len(frame), "geh_lt5_share": float((g < 5).mean()),
            "median_geh": float(np.median(g)),
            "mae_vph": float(np.abs(values[:, 0] - values[:, 1]).mean()),
            "sim_over_observed": float(values[:, 0].sum() / values[:, 1].sum())
            if values[:, 1].sum() > 0 else None}


def verify_milestone(path: Path) -> dict:
    manifest = path / "SHA256SUMS.txt"
    failures, checked = [], 0
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        expected, name = line.split(maxsplit=1)
        target = (path / name.lstrip("*").removeprefix("./")).resolve()
        if not target.is_relative_to(path.resolve()):
            raise ValueError("Checksum path escapes milestone")
        checked += 1
        if not target.exists() or sha256(target) != expected:
            failures.append(name)
    return {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "files_checked": checked,
            "failures": failures, "passed": checked > 0 and not failures}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=ROOT / "reports/madrid_core/validation")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    m1 = ROOT / "experiments/madrid/milestones/m1_2026-11-03"
    m2 = ROOT / "experiments/madrid/milestones/m2_2026-11-04"
    integrity = [verify_milestone(p) for p in (m1, m2)]
    if not all(i["passed"] for i in integrity):
        raise ValueError(f"Frozen milestone integrity failed: {integrity}")
    run_paths = [("meso", m1 / "results" / f"fit2p{s}") for s in ("", "_s2", "_s3", "_s4")]
    run_paths += [("micro", m2 / "results" / s) for s in (
        "micro_search2_s1_07", "micro_seeds_sumo2", "micro_seeds_sumo3", "micro_seeds_draw2", "micro_seeds_draw3")]
    rows = []
    expected_sets = json.loads((m1 / "targets/sets.json").read_text())
    for model, path in run_paths:
        csv = path / "geh_by_edge.csv"
        df = pd.read_csv(csv)
        result = json.loads((path / "result.json").read_text())
        for split in ("calibration", "validation"):
            g = df[df["set"] == split]
            if set(g.edge) != set(expected_sets[split]):
                raise ValueError(f"Road denominator changed in {path.name}: {split}")
            rows.append({"run": path.name, "model": model, "set": split, **audit_metrics(g),
                         "teleports": result.get("teleports"), "not_inserted": result.get("waiting"),
                         "source": str(csv.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(csv)})
    runs = pd.DataFrame(rows)
    runs.to_csv(args.out / "calibration_runs.csv", index=False)
    summary = runs.groupby(["model", "set"]).agg(
        runs=("run", "size"), mean_geh_lt5=("geh_lt5_share", "mean"),
        min_geh_lt5=("geh_lt5_share", "min"), max_geh_lt5=("geh_lt5_share", "max"))
    summary.to_csv(args.out / "calibration_summary.csv")
    candidate_path = m2 / "results/micro_search2_s1_07/geh_by_edge.csv"
    ev = pd.read_csv(candidate_path)
    ev["recomputed_geh"] = geh(ev.simulated_vph.to_numpy(), ev.observed_vph.to_numpy())
    det_path = m1 / "network/detectors.csv"
    det = pd.read_csv(det_path)
    names = det.dropna(subset=["edge"]).groupby("edge").nombre.agg(
        lambda s: " / ".join(s.dropna().astype(str)))
    ev["name"] = ev.edge.map(names)
    ev[ev.recomputed_geh >= 5].sort_values("recomputed_geh", ascending=False).to_csv(
        args.out / "calibration_failures.csv", index=False)
    counts_path = ROOT / "data/processed/madrid_core_counts.parquet"
    counts, quality = clean_measurements(pd.read_parquet(counts_path), "count")
    later = counts[(counts.fecha >= "2026-09-01") & (counts.fecha < "2026-10-01") &
                   (counts.fecha.dt.dayofweek < 5) & counts.fecha.dt.hour.eq(8)].copy()
    later["date"] = later.fecha.dt.strftime("%Y-%m-%d")
    hourly = later.groupby(["date", "id"])["count"].agg(["sum", "count"]).reset_index()
    # Require every mapped detector on a road, with all four quarters, to avoid changing denominators silently.
    mapping = det[["id", "edge"]].dropna().drop_duplicates("id")
    hourly = hourly[hourly["count"] == 4].merge(mapping, on="id")
    expected_n = mapping.groupby("edge").id.nunique()
    edge_day = hourly.groupby(["date", "edge"]).agg(later_observed_vph=("sum", "mean"), detectors=("id", "nunique")).reset_index()
    edge_day = edge_day[edge_day.detectors == edge_day.edge.map(expected_n)]
    merged = edge_day.merge(ev[["edge", "simulated_vph", "set"]], on="edge")
    merged["geh"] = geh(merged.simulated_vph.to_numpy(), merged.later_observed_vph.to_numpy())
    daily = merged.groupby(["date", "set"]).agg(roads=("edge", "size"),
                                                              geh_lt5_share=("geh", lambda s: (s < 5).mean()))
    daily.to_csv(args.out / "calibration_later_days.csv")
    gates = {model: bool((g.geh_lt5_share >= 0.85).all())
             for model, g in runs[runs["set"] == "validation"].groupby("model")}
    legacy_stats = ROOT / "experiments/madrid/micro/search2/s1_07/stats.xml"
    physical = None
    if legacy_stats.exists():
        stats = ET.parse(legacy_stats).getroot()
        physical = {"source": str(legacy_stats.relative_to(ROOT)).replace("\\", "/"),
                    "sha256": sha256(legacy_stats),
                    "collision_events": int(stats.find("safety").get("collisions")),
                    "tau_seconds": 0.7, "step_seconds": 1.0,
                    "passed": int(stats.find("safety").get("collisions")) == 0,
                    "note": "Simulator collision events, not unique real-world accidents. "
                            "tau is below the time step; compatibility experiments are required."}
    evidence = {"created_at": datetime.now(timezone.utc).isoformat(), "app_model_replaced": False,
                "integrity": integrity, "criterion": "GEH < 5 on at least 85% of held-out roads, every tested seed",
                "release_gates": gates, "legacy_micro_physical_quality": physical, "runs": rows,
                "summary": summary.reset_index().to_dict("records"),
                "holdout_status": "Repeatedly reported spatial validation set; not a pristine final test",
                "later_days": {"method": "Fixed April-July fitted profile vs September weekdays, 08:00-09:00; NOT a day-specific replay",
                               "days": int(merged.date.nunique()),
                               "mean_share": daily.groupby("set").geh_lt5_share.mean().to_dict(),
                               "quality": quality},
                "inputs": {str(p.relative_to(ROOT)).replace("\\", "/"): sha256(p) for p in
                           (counts_path, Path(__file__), ROOT / "src/experiments/madrid_validation.py", det_path,
                            m1 / "targets/sets.json", candidate_path)}}
    (args.out / "calibration_evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    lines = ["# Madrid calibration audit", "", f"Generated {evidence['created_at']}", "",
             "Frozen milestone checksums verified; calibration and held-out road denominators preserved.", "",
             "| Model | Road set | Runs | Mean GEH pass share | Minimum | Maximum |", "|---|---|---|---|---|---|"]
    for r in evidence["summary"]:
        lines.append(f"| {r['model']} | {r['set']} | {r['runs']} | {r['mean_geh_lt5']:.1%} | "
                     f"{r['min_geh_lt5']:.1%} | {r['max_geh_lt5']:.1%} |")
    lines += ["", f"Release gates: {gates}. Neither candidate is installed in the application.", "",
              "## Later dates", "", evidence["later_days"]["method"], "",
              f"Weekdays evaluated: {evidence['later_days']['days']}. Mean pass shares: {evidence['later_days']['mean_share']}.",
              "Road counts per day are in calibration_later_days.csv; incomplete roads are explicitly unscored.", "",
              "## Remaining limitations", "", "- Unseen-road route choice remains weak in both model types.",
              f"- Legacy micro physical-quality audit: {physical}.",
              "- Micro queues and entry losses require isolated experiments, selected on calibration roads only.",
              "- Existing spatial holdouts have been reported repeatedly; do not describe them as untouched tests.",
              "- Later-day fixed-profile comparisons do not establish day-specific replay accuracy.",
              "- Teleport timeout stays at 300 seconds; skipping long queues is not a calibration improvement."]
    (args.out / "CALIBRATION.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(summary.to_string(), flush=True)
    print(f"Release gates: {gates}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
