"""Parse SUMO outputs and compute performance metrics.

Metric definitions (also documented in docs/METHODOLOGY.md):

=========================  =================================================
vehicles_loaded            vehicles in the (synthetic) demand file
trips_completed            vehicles that reached their destination
trips_unfinished           loaded - completed - stranded (still driving or
                           never inserted when the run ended)
stranded_trips             vehicles removed because no route to their
                           destination existed while a road was closed
completion_rate            trips_completed / vehicles_loaded
mean/median/p95 travel     arrival - depart of completed trips (s)
mean_time_loss_s           SUMO timeLoss of completed trips: time lost
                           against driving at the allowed speed (s)
total_delay_veh_h          sum over ALL vehicles of timeLoss + departDelay
                           (insertion backlog); unfinished vehicles count up
                           to the end of the run, never-inserted vehicles
                           count their full waiting time (vehicle-hours)
throughput_veh_h           vehicles arrived during the demand window per hour
mean_network_speed_ms      time-average of the mean speed of running vehicles
mean/max_halting_veh       vehicles with speed < 0.1 m/s network-wide (queue
                           proxy), averaged / maximum over time
max_edge_queue_veh         largest number of halting vehicles observed on a
                           single edge (10 s sampling)
teleports                  SUMO gridlock resolutions (failure indicator)
=========================  =================================================
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pandas as pd

TRIP_FIELDS = ("depart", "arrival", "duration", "routeLength", "waitingTime", "timeLoss",
               "departDelay", "rerouteNo")


EMISSION_FIELDS = {"CO2_abs": "co2_mg", "fuel_abs": "fuel_mg", "NOx_abs": "nox_mg", "PMx_abs": "pmx_mg"}


def parse_tripinfo(path: Path) -> pd.DataFrame:
    rows = []
    for _, el in ET.iterparse(str(path), events=("end",)):
        if el.tag == "tripinfo":
            row = {"id": el.get("id"), "vtype": el.get("vType", "")}
            for f in TRIP_FIELDS:
                v = el.get(f)
                row[f] = float(v) if v not in (None, "") else np.nan
            row["vaporized"] = el.get("vaporized", "")
            em = el.find("emissions")
            for src, dst in EMISSION_FIELDS.items():
                v = em.get(src) if em is not None else None
                row[dst] = float(v) if v not in (None, "") else np.nan
            rows.append(row)
            el.clear()
    df = pd.DataFrame(rows, columns=["id", "vtype", *TRIP_FIELDS, "vaporized", *EMISSION_FIELDS.values()])
    # Vehicles removed by the runner (stranded by a closure) are written by SUMO with
    # vaporized="traci" and an arrival time; they did NOT reach their destination.
    df["finished"] = (df["arrival"] >= 0) & (df["vaporized"].fillna("") == "")
    return df


def parse_summary(path: Path) -> pd.DataFrame:
    rows = []
    for _, el in ET.iterparse(str(path), events=("end",)):
        if el.tag == "step":
            rows.append({k: float(el.get(k, "nan")) for k in
                         ("time", "loaded", "inserted", "running", "waiting", "ended", "arrived",
                          "halting", "meanSpeed", "meanWaitingTime", "meanTravelTime")})
            el.clear()
    return pd.DataFrame(rows)


def parse_statistics(path: Path) -> dict:
    root = ET.parse(path).getroot()
    out: dict[str, float] = {}
    for tag in ("vehicles", "teleports", "vehicleTripStatistics"):
        el = root.find(tag)
        if el is not None:
            for k, v in el.attrib.items():
                try:
                    out[f"{tag}.{k}"] = float(v)
                except ValueError:
                    pass
    return out


def compute_metrics(trips: pd.DataFrame, summary: pd.DataFrame, stats: dict,
                    edge_states: pd.DataFrame | None, loaded: int, demand: pd.DataFrame,
                    demand_duration: int, end_time: float, stranded: int = 0) -> dict:
    """Compute the metric set from parsed outputs. ``demand`` has columns id, depart."""
    done = trips[trips["finished"]]
    tt = done["duration"].to_numpy()
    # Vehicles that never entered the network have no tripinfo record.
    seen = set(trips["id"])
    never = demand[~demand["id"].isin(seen)]
    never_delay = np.clip(end_time - never["depart"].to_numpy(), 0, None).sum()
    delay = (trips["timeLoss"].fillna(0) + trips["departDelay"].fillna(0)).sum() + never_delay
    arrived_window = int(((done["arrival"] <= demand_duration)).sum())
    running = summary[summary["running"] > 0] if len(summary) else summary
    m = {
        "vehicles_loaded": int(loaded),
        "trips_completed": int(len(done)),
        "stranded_trips": int(stranded),
        "trips_unfinished": int(max(loaded - len(done) - stranded, 0)),
        "completion_rate": float(len(done) / loaded) if loaded else 0.0,
        "mean_travel_time_s": float(np.mean(tt)) if len(tt) else float("nan"),
        "median_travel_time_s": float(np.median(tt)) if len(tt) else float("nan"),
        "p95_travel_time_s": float(np.percentile(tt, 95)) if len(tt) else float("nan"),
        "mean_time_loss_s": float(done["timeLoss"].mean()) if len(done) else float("nan"),
        "total_delay_veh_h": float(delay / 3600.0),
        "throughput_veh_h": float(arrived_window / (demand_duration / 3600.0)),
        "mean_network_speed_ms": float(running["meanSpeed"].mean()) if len(running) else float("nan"),
        "mean_halting_veh": float(summary["halting"].mean()) if len(summary) else float("nan"),
        "max_halting_veh": float(summary["halting"].max()) if len(summary) else float("nan"),
        "max_edge_queue_veh": float(edge_states["max_halt"].max()) if edge_states is not None and len(edge_states) else float("nan"),
        "teleports": int(stats.get("teleports.total", 0)),
        "clearance_time_s": float(done["arrival"].max()) if len(done) else float("nan"),
        "end_time_s": float(end_time),
    }
    return m


def emission_metrics(trips: pd.DataFrame) -> dict:
    """Network totals of SUMO's emission device (HBEFA proxy classes; indicative only)."""
    if "co2_mg" not in trips or trips["co2_mg"].isna().all():
        return {}
    return {"co2_kg": float(trips["co2_mg"].sum() / 1e6), "fuel_kg": float(trips["fuel_mg"].sum() / 1e6),
            "nox_g": float(trips["nox_mg"].sum() / 1e3), "pmx_g": float(trips["pmx_mg"].sum() / 1e3)}


def parse_edgedata(path: Path) -> pd.DataFrame:
    """SUMO edgeData (meandata) output: vehicles entering/leaving each edge per interval."""
    rows = []
    for _, el in ET.iterparse(str(path), events=("end",)):
        if el.tag == "interval":
            b, e = float(el.get("begin")), float(el.get("end"))
            for ed in el.findall("edge"):
                rows.append((b, e, ed.get("id"), float(ed.get("entered", 0)), float(ed.get("left", 0)),
                             float(ed.get("speed", "nan")), float(ed.get("density", "nan"))))
            el.clear()
    return pd.DataFrame(rows, columns=["begin", "end", "edge", "entered", "left", "speed", "density"])


def repair_trip_metrics(run_dir: Path, demand_duration: int) -> bool:
    """Recompute trip-based metrics of an existing run from its stored trips.parquet.

    Used once to correct runs produced before the vaporized-vehicle fix (removed
    'stranded' vehicles had been counted as completed). Delay-based metrics were
    never affected. Returns True if metrics.json was changed.
    """
    import json

    mpath, tpath = Path(run_dir) / "metrics.json", Path(run_dir) / "trips.parquet"
    if not (mpath.exists() and tpath.exists()):
        return False
    meta = json.loads(mpath.read_text(encoding="utf-8"))
    m = meta["metrics"]
    trips = pd.read_parquet(tpath)
    finished = (trips["arrival"] >= 0) & (trips["vaporized"].fillna("") == "")
    if finished.sum() == m.get("trips_completed"):
        return False
    done = trips[finished]
    tt = done["duration"].to_numpy()
    loaded, stranded = m["vehicles_loaded"], m.get("stranded_trips", 0)
    m.update({
        "trips_completed": int(len(done)),
        "trips_unfinished": int(max(loaded - len(done) - stranded, 0)),
        "completion_rate": float(len(done) / loaded) if loaded else 0.0,
        "mean_travel_time_s": float(np.mean(tt)) if len(tt) else float("nan"),
        "median_travel_time_s": float(np.median(tt)) if len(tt) else float("nan"),
        "p95_travel_time_s": float(np.percentile(tt, 95)) if len(tt) else float("nan"),
        "mean_time_loss_s": float(done["timeLoss"].mean()) if len(done) else float("nan"),
        "throughput_veh_h": float((done["arrival"] <= demand_duration).sum() / (demand_duration / 3600.0)),
        "clearance_time_s": float(done["arrival"].max()) if len(done) else float("nan"),
        "metrics_repaired": 1,
    })
    meta["metrics"] = m
    mpath.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return True


# Human-readable metadata for tables and the dashboard.
METRIC_INFO = {
    "total_delay_veh_h": ("Total delay", "veh·h", "lower"),
    "mean_travel_time_s": ("Mean travel time", "s", "lower"),
    "median_travel_time_s": ("Median travel time", "s", "lower"),
    "p95_travel_time_s": ("95th pct. travel time", "s", "lower"),
    "mean_time_loss_s": ("Mean time loss", "s", "lower"),
    "throughput_veh_h": ("Throughput (demand window)", "veh/h", "higher"),
    "trips_completed": ("Completed trips", "veh", "higher"),
    "trips_unfinished": ("Unfinished trips", "veh", "lower"),
    "stranded_trips": ("Stranded trips", "veh", "lower"),
    "completion_rate": ("Completion rate", "-", "higher"),
    "mean_network_speed_ms": ("Mean network speed", "m/s", "higher"),
    "mean_halting_veh": ("Mean halting vehicles", "veh", "lower"),
    "max_halting_veh": ("Max halting vehicles", "veh", "lower"),
    "max_edge_queue_veh": ("Max queue on one edge", "veh", "lower"),
    "teleports": ("Teleports (gridlock)", "count", "lower"),
    "clearance_time_s": ("Clearance time", "s", "lower"),
    "co2_kg": ("CO2 emitted (HBEFA proxy)", "kg", "lower"),
    "fuel_kg": ("Fuel used (HBEFA proxy)", "kg", "lower"),
    "nox_g": ("NOx emitted (HBEFA proxy)", "g", "lower"),
    "ambulance_travel_time_s": ("Ambulance travel time", "s", "lower"),
    "ambulance_time_loss_s": ("Ambulance time lost", "s", "lower"),
}


def compare_metrics(base: dict, other: dict, keys: list[str] | None = None) -> pd.DataFrame:
    """Absolute and percentage difference of ``other`` vs ``base``."""
    keys = keys or [k for k in METRIC_INFO if k in base and k in other]
    rows = []
    for k in keys:
        b, o = base.get(k), other.get(k)
        if b is None or o is None:
            continue
        diff = o - b
        pct = (diff / abs(b) * 100.0) if b not in (0, None) and np.isfinite(b) else np.nan
        label, unit, better = METRIC_INFO.get(k, (k, "", "lower"))
        improved = (diff < 0) if better == "lower" else (diff > 0)
        rows.append({"metric": label, "key": k, "unit": unit, "baseline": b, "scenario": o,
                     "abs_change": diff, "pct_change": pct,
                     "better_is": better, "improved": bool(improved) if diff != 0 else None})
    return pd.DataFrame(rows)
