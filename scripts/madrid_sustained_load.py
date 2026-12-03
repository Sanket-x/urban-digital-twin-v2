"""Run a sustained local Madrid API load check through the real ASGI application."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from scripts.madrid_local_api_check import socketless_windows_policy  # noqa: E402
from src.api.server import app  # noqa: E402


async def run(clients: int, seconds: float) -> dict:
    keys = ["day", "detector", "metric", "horizon"]
    sample = pd.read_parquet(ROOT / "data/processed/madrid_forecast_replay.parquet", columns=keys)
    cohort = sample.drop_duplicates().iloc[::97].to_dict("records")
    prefix = "/api/networks/madrid_core"
    scenarios = [f"{prefix}/observed/forecast", f"{prefix}/observed?date=2026-09-30", f"{prefix}/geometry", "/api/cities"]
    elapsed, failures = {path: [] for path in scenarios}, Counter()
    start = time.monotonic()
    totals_by_second = Counter()

    async def worker(i: int) -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app, raise_app_exceptions=False),
                                     base_url="http://test.local") as c:
            j = 0
            while time.monotonic() < start + seconds:
                path = scenarios[(j + i) % len(scenarios)]
                params = cohort[(i + j) % len(cohort)] if path == scenarios[0] else None
                t = time.monotonic()
                try:
                    response = await c.get(path, params=params)
                    payload = response.json()
                    field = {scenarios[0]: "rows", scenarios[1]: "count", scenarios[2]: "edges", scenarios[3]: "cities"}[path]
                    if response.status_code != 200 or not payload.get(field):
                        failures[f"{path} [{response.status_code}] empty={not payload.get(field)}"] += 1
                except Exception as exc:
                    failures[f"{path} [{type(exc).__name__}]"] += 1
                elapsed[path].append(time.monotonic() - t)
                totals_by_second[int(t - start) // 10] += 1
                await asyncio.sleep(.20)
                j += 1

    await asyncio.gather(*(worker(i) for i in range(clients)))
    return {"transport": "in-process ASGI", "clients": clients, "planned_seconds": seconds,
            "wall_seconds": time.monotonic() - start, "total_requests": sum(map(len, elapsed.values())),
            "requests_per_10_seconds": dict(sorted(totals_by_second.items())), "failures": dict(failures),
            "paths": {path: {"requests": len(values), "median_ms": 1000 * float(np.median(values)),
                             "p95_ms": 1000 * float(np.quantile(values, .95))} for path, values in elapsed.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clients", type=int, default=12)
    parser.add_argument("--seconds", type=float, default=60.)
    parser.add_argument("--socketless-windows", action="store_true")
    parser.add_argument("--name", default="sustained_load", choices=["sustained_load", "sustained_load_after", "sustained_load_final"])
    args = parser.parse_args()
    if args.clients < 1 or args.seconds < 10:
        parser.error("Use at least one client and ten seconds")
    if args.socketless_windows:
        socketless_windows_policy()
    evidence = asyncio.run(run(args.clients, args.seconds))
    out = ROOT / "reports/madrid_core/completion_checks"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.name}.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2), flush=True)
    if evidence["failures"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
