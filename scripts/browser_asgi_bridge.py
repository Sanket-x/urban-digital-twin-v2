"""Serve local browser requests over pipes for the desktop app and browser tests."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from scripts.madrid_local_api_check import socketless_windows_policy  # noqa: E402
from src.api import server  # noqa: E402
from src.config import load_config  # noqa: E402

ACTION_PATHS = {"/api/runs", "/api/calibration/geh", "/api/control/incident", "/api/analysis/detour-study"}
DESKTOP_ACTION_PATHS = {"/api/analysis/workzone", "/api/networks/build"}


async def serve(*, desktop: bool) -> None:
    actions_enabled = desktop or os.environ.get("UDT_BROWSER_CHECK_ACTIONS") == "1"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False),
                                 base_url="http://udt.test", headers={"accept-encoding": "identity"}) as client:
        while line := await asyncio.to_thread(sys.stdin.readline):
            request = json.loads(line)
            try:
                path = request["path"]
                if not path.startswith("/") or path.startswith("//"):
                    raise ValueError("Expected a local request path")
                if request["method"] == "GET":
                    response = await client.get(path)
                elif request["method"] == "POST" and actions_enabled and (
                    path in ACTION_PATHS or re.fullmatch(r"/api/runs/[a-z0-9_-]+/animate", path)
                    or (desktop and path in DESKTOP_ACTION_PATHS)
                ):
                    response = await client.post(path, json=request["body"])
                elif request["method"] == "POST" and path == "/api/analysis/workzone":
                    work = ROOT / "experiments/madrid/completion_browser"
                    work.mkdir(parents=True, exist_ok=True)
                    server.CFG = load_config(overrides={"paths": {"experiments_dir": str(work),
                                                                  "registry_db": str(work / "registry.sqlite"),
                                                                  "models_dir": str(work / "models"),
                                                                  "synthetic_dir": str(work / "demand")}})
                    response = await client.post(path, json=request["body"])
                else:
                    raise ValueError("This request is outside the local browser scope")
                reply = {"status": response.status_code, "body": base64.b64encode(response.content).decode("ascii"),
                         "content_type": response.headers.get("content-type", "application/octet-stream")}
            except Exception as exc:
                reply = {"error": str(exc)}
            print(json.dumps({"id": request["id"], **reply}), flush=True)


if __name__ == "__main__":
    if sys.platform == "win32":
        socketless_windows_policy()
    asyncio.run(serve(desktop="--desktop" in sys.argv))
