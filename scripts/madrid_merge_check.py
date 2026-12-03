"""Independent seeds for the geometry-only short-merge hypothesis. No application changes."""
from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.madrid_merge_trial import CASES, run_case  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    out = ROOT / "experiments/madrid/merge_2026-11-16"
    first = json.loads((out / "merge_tau10/result.json").read_text())
    if not first["physical_quality_passed"]:
        raise ValueError("Seed 1 must pass physical quality before additional seed checks")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(run_case, CASES[0], out / f"merge_tau10_seed{seed}", seed) for seed in (2, 3)]
        runs = [first, *(f.result() for f in futures)]
    report = {"selection": "Geometry-only candidate fixed before seed 2/3; no test-seed retuning",
              "app_model_replaced": False, "results": runs,
              "all_seeds_zero_collisions": all(r["physical_quality_passed"] for r in runs),
              "release_gate_passed": all(r["physical_quality_passed"] and r["spatial_gate_passed"] for r in runs),
              "inputs": {"scripts/madrid_merge_check.py": sha256(Path(__file__))},
              "limitation": "Zipper priorities are a geometry sensitivity hypothesis; real junction rules remain unverified"}
    dest = ROOT / "reports/madrid_core/validation/merge_seed_checks.json"
    dest.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Zero collisions across seeds: {report['all_seeds_zero_collisions']}; "
          f"spatial release gate: {report['release_gate_passed']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
