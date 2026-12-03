"""Shared helpers for the Streamlit dashboard."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd
import streamlit as st

from src.config import PROJECT_ROOT, AppConfig, load_config
from src.metrics.extract import METRIC_INFO
from src.storage.registry import Registry

KEY_METRICS = ["total_delay_veh_h", "mean_travel_time_s", "median_travel_time_s", "throughput_veh_h",
               "trips_completed", "trips_unfinished", "stranded_trips", "mean_halting_veh",
               "max_edge_queue_veh", "teleports"]


@st.cache_resource
def get_config() -> AppConfig:
    return load_config()


def get_registry() -> Registry:
    return Registry(get_config().paths.registry_db)


def available_networks(cfg: AppConfig) -> list[str]:
    d = cfg.paths.networks_dir
    if not d.exists():
        return []
    nets = [p.name for p in sorted(d.iterdir()) if (p / "network.net.xml").exists() and not p.name.startswith("_")]
    return sorted(nets, key=lambda n: (n != cfg.study_area.id, n))


@st.cache_data(show_spinner=False)
def network_info(net_dir: str) -> dict:
    p = Path(net_dir) / "network_info.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


@st.cache_data(show_spinner="Loading network geometry ...")
def load_geometry(net_path: str) -> pd.DataFrame:
    from src.visualization.maps import network_geometry

    return network_geometry(net_path)


@st.cache_resource(show_spinner=False)
def load_router(net_path: str):
    import sumolib

    from src.data.network import network_graph
    from src.simulation.routing import EdgeRouter

    return EdgeRouter(network_graph(sumolib.net.readNet(net_path, withInternal=False)))


@st.cache_data(show_spinner=False)
def read_parquet(path: str) -> pd.DataFrame:
    return pd.read_parquet(path)


def fmt_metric(key: str, value) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "–"
    unit = METRIC_INFO.get(key, ("", "", ""))[1]
    if key == "completion_rate":
        return f"{100 * value:.1f} %"
    if isinstance(value, float) and abs(value) < 100 and not float(value).is_integer():
        return f"{value:.1f} {unit}".strip()
    return f"{value:,.0f} {unit}".strip()


def run_label(row) -> str:
    has_inc = isinstance(row.get("incident_edges"), str) and row["incident_edges"] != ""
    inc = f" · closure {row['incident_edges']} ({row['response']})" if has_inc else ""
    plan = f" · signals {row['signal_plan']}" if row.get("signal_plan", "default") != "default" else ""
    return f"{row['name']} · {row['vehicles_per_hour']} veh/h · seed {row['seed']}{inc}{plan}"


def launch_run(scenario_dict: dict, force: bool = False, progress_cb=None, timeout: int = 1800) -> dict:
    """Run a scenario in a separate Python process (SUMO crashes cannot kill the UI).

    Returns the result dictionary written by ``cli.py run``.
    """
    tmp = Path(tempfile.mkdtemp(prefix="udt_run_"))
    sc_file, prog_file, res_file = tmp / "scenario.json", tmp / "progress.json", tmp / "result.json"
    sc_file.write_text(json.dumps(scenario_dict), encoding="utf-8")
    cmd = [sys.executable, str(PROJECT_ROOT / "cli.py"), "run", "--scenario-json", str(sc_file),
           "--progress-file", str(prog_file), "--result-file", str(res_file), "--source", "dashboard"]
    if force:
        cmd.append("--force")
    log_file = tmp / "stdout.log"
    with open(log_file, "w", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, cwd=PROJECT_ROOT, stdout=log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while proc.poll() is None:
            if progress_cb and prog_file.exists():
                try:
                    progress_cb(json.loads(prog_file.read_text(encoding="utf-8")))
                except (json.JSONDecodeError, OSError):
                    pass
            if time.time() - t0 > timeout:
                proc.kill()
                return {"status": "failed", "error": f"timed out after {timeout} s"}
            time.sleep(0.4)
    if res_file.exists():
        return json.loads(res_file.read_text(encoding="utf-8"))
    tail = log_file.read_text(encoding="utf-8", errors="replace")[-2000:] if log_file.exists() else ""
    return {"status": "failed", "error": f"simulation process exited with code {proc.returncode}", "log": tail}


def launch_cli(args: list[str], timeout: int = 3600) -> tuple[int, str]:
    """Run another cli.py command in a subprocess and return (exit code, output tail)."""
    proc = subprocess.run([sys.executable, str(PROJECT_ROOT / "cli.py"), *args], cwd=PROJECT_ROOT,
                          capture_output=True, text=True, timeout=timeout)
    return proc.returncode, (proc.stdout + proc.stderr)[-3000:]


def provenance_note() -> None:
    st.caption("Road network © OpenStreetMap contributors (ODbL). Traffic demand is **synthetic** "
               "(seeded random trips); all speeds, delays and queues shown are **simulation outputs** "
               "from SUMO, not observations of real traffic.")
