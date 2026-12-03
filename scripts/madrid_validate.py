"""Isolated measured-data validation: python scripts/madrid_validate.py.

Writes reports/madrid_core/validation only; never changes the application or simulation assets.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_validation import benchmark, sha256  # noqa: E402


def main() -> int:
    import pandas as pd
    import sklearn
    from threadpoolctl import threadpool_limits

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--counts", type=Path, default=ROOT / "data/processed/madrid_core_counts.parquet")
    ap.add_argument("--out", type=Path, default=ROOT / "reports/madrid_core/validation")
    ap.add_argument("--max-train-rows", type=int, default=180_000)
    ap.add_argument("--threads", type=int, default=4)
    args = ap.parse_args()
    if args.threads < 1:
        ap.error("--threads must be positive")
    args.out.mkdir(parents=True, exist_ok=True)
    raw = pd.read_parquet(args.counts)
    inputs = [args.counts, Path(__file__), ROOT / "src/experiments/madrid_validation.py"]
    evidence = {"schema_version": 1, "created_at": datetime.now(timezone.utc).isoformat(),
                "environment": {"python": platform.python_version(), "pandas": pd.__version__,
                                "sklearn": sklearn.__version__, "threads": args.threads},
                "inputs": {str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p).replace("\\", "/"): sha256(p)
                           for p in inputs}, "app_model_replaced": False}
    with threadpool_limits(limits=args.threads):
        evidence["forecast"] = benchmark(raw, args.out, args.max_train_rows)
    (args.out / "evidence.json").write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding="utf-8")
    lines = ["# Madrid measured-data validation", "", f"Generated: {evidence['created_at']}", "",
             "Application updates are on hold. These models are isolated research artifacts.", "",
             "April-July train; August selection; September test. Known detectors, unseen dates.", "",
             "| Target / error unit | Horizon | Model MAE | Baseline MAE | Baseline | Interval coverage (nominal 80%) |",
             "|---|---|---|---|---|---|"]
    for r in evidence["forecast"]["results"]:
        b = r["selected_baseline"]
        lines.append(f"| {r['target']} / {r['unit']} | {r['horizon_minutes']} min | {r['model']['mae']:.3f} | "
                     f"{r['baselines'][b]['mae']:.3f} | {b} | {r['interval80']['coverage']:.1%} |")
    lines += ["", "MAE is an error in the stated unit, not an accuracy percentage.", "",
              "## Protocol", "", "- Timestamp joins require exactly t+h; missing intervals are never bridged.",
              "- Invalid, incomplete integration and unavailable speed records are excluded as targets.",
              "- Historical profiles use training observations only, with leave-one-out training encoding.",
              "- Two predeclared tree models are compared on August MAE; September never selects a model.",
              "- Baselines use the same target rows and fall back to historical profiles for missing inputs.",
              "- Confidence intervals resample paired daily MAE differences (2,000 draws).",
              "- Input outages mask all dynamic features at 10% and 20% of test detector/issuance rows.",
              "- These are random input outages, not persistent whole-station failures.",
              "- Model artifacts require the versioned feature builder and original training profile for inference.",
              "", "## Limits", "", "- One city, one chronological split; spatial generalization is not measured here.",
              "- Positive reported speeds only; no claim about urban zero/unavailable speed readings.",
              "- Forecast issuance assumes receipt of a completed interval; reporting latency is unmodelled.",
              "- Interval coverage can deteriorate under seasonal drift; empirical coverage is reported.",
              "- No field-control trial: traffic-control improvements remain simulation estimates.",
              "- No simulation models, network files, app code or legacy experiment tables were replaced.",
              "", "Reproduce: `.venv/Scripts/python.exe scripts/madrid_validate.py`.",
              "SHA-256 input/code hashes and all metrics are in evidence.json."]
    (args.out / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Evidence: {args.out / 'evidence.json'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
