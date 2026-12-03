"""Exercise the Madrid HTTP handlers and real analysis jobs without an external server."""
from __future__ import annotations

import argparse
import asyncio
import json
import selectors
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
import pandas as pd  # noqa: E402

from src.api import server  # noqa: E402
from src.config import load_config  # noqa: E402


def socketless_windows_policy() -> None:
    """Bounded polling for in-process verification when Windows loopback is unavailable."""
    if sys.platform != "win32":
        raise ValueError("The socket-free event-loop workaround is for Windows")

    class PollingSelector(selectors.SelectSelector):
        def select(self, timeout=None):
            delay = .005 if timeout is None else min(timeout, .005)
            if not self.get_map():
                time.sleep(delay)
                return []
            return super().select(delay)

    class TestOnlyLoop(asyncio.SelectorEventLoop):
        def __init__(self):
            super().__init__(PollingSelector())

        def _make_self_pipe(self):
            pass

        def _close_self_pipe(self):
            pass

        def _write_to_self(self):
            pass

    class TestOnlyPolicy(asyncio.WindowsSelectorEventLoopPolicy):
        _loop_factory = TestOnlyLoop

    asyncio.set_event_loop_policy(TestOnlyPolicy())


async def exercise(include_jobs: bool) -> dict:
    file = ROOT / "data/processed/madrid_forecast_replay.parquet"
    keys = ["day", "detector", "metric", "horizon"]
    sample = pd.read_parquet(file, columns=[*keys, "slot"]).drop_duplicates(keys).head(24)
    check = {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://local") as client:
        async def fetch(row):
            start = time.perf_counter()
            response = await client.get("/api/networks/madrid_core/observed/forecast", params={k: getattr(row, k) for k in keys})
            response.raise_for_status()
            payload = response.json()
            matching = [x for x in payload["rows"] if x["slot"] == row.slot]
            assert len(matching) == 1 and matching[0]["low"] <= matching[0]["point"] <= matching[0]["high"]
            return time.perf_counter() - start

        durations = await asyncio.gather(*(fetch(r) for r in sample.itertuples()))
        check["forecast"] = {"concurrent_requests": len(durations), "median_seconds": statistics.median(durations),
                             "maximum_seconds": max(durations)}
        forbidden = await client.get("/api/networks/madrid_core/observed/forecast",
                                     params={"day": "2026-09-01", "detector": 6650, "horizon": 5})
        assert forbidden.status_code == 422
        if not include_jobs:
            return check
        common = {"network_id": "madrid_core", "level": "low", "seeds": [11]}
        edge = "137355366#1"
        bodies = {"/api/control/incident": {**common, "include_signals": False, "disruption": {
            "kind": "closure", "edges": [edge], "start": 600, "end": 1200}},
            "/api/analysis/detour-study": {**common, "edge": edge, "shares": [0, .5], "smart": False,
                                           "closure_start": 600, "closure_end": 1200},
            "/api/analysis/workzone": {**common, "edges": [edge], "hours": .25, "days": 1, "lanes_closed": 0}}
        check["jobs"] = []
        for endpoint, body in bodies.items():
            start = time.perf_counter()
            response = await client.post(endpoint, json=body)
            response.raise_for_status()
            jid = response.json()["job_id"]
            while time.perf_counter() - start < 220:
                status = (await client.get(f"/api/jobs/{jid}")).json()
                if status["status"] in {"done", "failed"}:
                    break
                await asyncio.sleep(.5)
            if status["status"] != "done":
                raise RuntimeError(f"{endpoint} did not finish: {status}")
            options = status["analysis"].get("ranking") or status["analysis"]["options"]
            evidence = [r["reliability"] for r in options if r["reliability"]]
            expected = {"/api/control/incident": (4, 3), "/api/analysis/detour-study": (2, 1),
                        "/api/analysis/workzone": (5, 5)}[endpoint]
            assert (len(options), len(evidence)) == expected and all(r["pairs"] == 1 for r in evidence)
            result = {"endpoint": endpoint, "status": "done", "options": len(options),
                      "options_with_reliability": len(evidence), "runtime_s": time.perf_counter() - start}
            check["jobs"].append(result)
            print(json.dumps(result), flush=True)
    return check


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socketless-windows", action="store_true")
    parser.add_argument("--skip-jobs", action="store_true")
    args = parser.parse_args()
    if args.socketless_windows:
        socketless_windows_policy()
    work = ROOT / "experiments/madrid/api_check_atomic"
    work.mkdir(parents=True, exist_ok=True)
    server.CFG = load_config(overrides={"paths": {"experiments_dir": str(work), "registry_db": str(work / "registry.sqlite"),
                                                   "models_dir": str(work / "models"), "synthetic_dir": str(work / "demand")}})
    evidence = asyncio.run(exercise(not args.skip_jobs))
    evidence["transport"] = "In-process ASGI; no external server or browser"
    evidence["socketless_windows"] = args.socketless_windows
    out = ROOT / "reports/madrid_core/forecast_replay"
    (out / "local_api_check.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2), flush=True)


if __name__ == "__main__":
    main()
