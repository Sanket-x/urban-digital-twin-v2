"""SQLite registry of simulation runs and experiments.

Schema (see docs/ARCHITECTURE.md):

runs(run_id PK, created_at, name, network_id, vehicles_per_hour, demand_profile,
     seed, demand_duration, max_duration, incident_edges, incident_start,
     incident_end, response, compliance, period, min_gain, signal_plan, status,
     error, runtime_s, backend, output_dir, scenario_json, source)
metrics(run_id, key, value)                       PK(run_id, key)
experiments(name PK, description, created_at, config_json)
experiment_runs(experiment, run_id, role)         PK(experiment, run_id, role)

Detailed per-run outputs (trips, time series, edge states) stay in the run
directory as Parquet files; the registry stores the index and the metrics.
"""
from __future__ import annotations

import datetime as _dt
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    name TEXT,
    network_id TEXT NOT NULL,
    vehicles_per_hour INTEGER NOT NULL,
    demand_profile TEXT NOT NULL,
    seed INTEGER NOT NULL,
    demand_duration INTEGER NOT NULL,
    max_duration INTEGER NOT NULL,
    incident_edges TEXT,
    incident_start INTEGER,
    incident_end INTEGER,
    response TEXT,
    compliance REAL,
    period INTEGER,
    min_gain REAL,
    signal_plan TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed')),
    error TEXT,
    runtime_s REAL,
    backend TEXT,
    output_dir TEXT NOT NULL,
    scenario_json TEXT NOT NULL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS metrics (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value REAL,
    PRIMARY KEY (run_id, key)
);
CREATE TABLE IF NOT EXISTS experiments (
    name TEXT PRIMARY KEY,
    description TEXT,
    created_at TEXT NOT NULL,
    config_json TEXT
);
CREATE TABLE IF NOT EXISTS experiment_runs (
    experiment TEXT NOT NULL REFERENCES experiments(name) ON DELETE CASCADE,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    role TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (experiment, run_id, role)
);
CREATE INDEX IF NOT EXISTS idx_runs_network ON runs(network_id);
"""


class Registry:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---------------------------------------------------------------- write
    def record_run(self, result, source: str = "", experiment: str | None = None, role: str = "") -> None:
        sc = result.scenario
        inc = sc.incident
        r = sc.response
        row = (result.run_id, _dt.datetime.now().isoformat(timespec="seconds"), sc.name, sc.network_id,
               sc.vehicles_per_hour, sc.demand_profile, sc.seed, sc.demand_duration, sc.max_duration,
               ",".join(inc.edges) if inc else None, inc.start if inc else None, inc.end if inc else None,
               r.name if inc else None, r.compliance if inc else None, r.period if inc else None,
               r.min_gain if inc else None, sc.signal_plan, result.status, result.error, result.runtime_s,
               result.backend, str(result.output_dir), json.dumps(sc.to_dict()), source)
        with self._conn() as c:
            c.execute("""INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                         ON CONFLICT(run_id) DO UPDATE SET
                         name=CASE WHEN runs.name LIKE 'Showcase%' THEN runs.name ELSE excluded.name END,
                         status=excluded.status,
                         error=excluded.error, runtime_s=COALESCE(excluded.runtime_s, runs.runtime_s),
                         source=COALESCE(runs.source, excluded.source)""", row)
            c.execute("DELETE FROM metrics WHERE run_id=?", (result.run_id,))
            c.executemany("INSERT INTO metrics VALUES (?,?,?)",
                          [(result.run_id, k, float(v)) for k, v in result.metrics.items()
                           if isinstance(v, (int, float))])
            if experiment:
                c.execute("INSERT OR IGNORE INTO experiments VALUES (?,?,?,?)",
                          (experiment, "", _dt.datetime.now().isoformat(timespec="seconds"), None))
                c.execute("INSERT OR IGNORE INTO experiment_runs VALUES (?,?,?)",
                          (experiment, result.run_id, role))

    def record_experiment(self, name: str, description: str, config: dict) -> None:
        with self._conn() as c:
            c.execute("""INSERT INTO experiments VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET
                         description=excluded.description, config_json=excluded.config_json""",
                      (name, description, _dt.datetime.now().isoformat(timespec="seconds"),
                       json.dumps(config)))

    def update_metrics(self, run_id: str, metrics: dict) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM metrics WHERE run_id=?", (run_id,))
            c.executemany("INSERT INTO metrics VALUES (?,?,?)",
                          [(run_id, k, float(v)) for k, v in metrics.items() if isinstance(v, (int, float))])

    def delete_run(self, run_id: str) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM runs WHERE run_id=?", (run_id,))

    # ----------------------------------------------------------------- read
    def completed_counts(self) -> dict[str, int]:
        """Count successful runs by network without loading run or metric records."""
        with self._conn() as c:
            return dict(c.execute("SELECT network_id, COUNT(*) FROM runs WHERE status='ok' GROUP BY network_id"))

    def runs(self, network_id: str | None = None, status: str | None = None) -> pd.DataFrame:
        q = "SELECT * FROM runs WHERE 1=1"
        args: list = []
        if network_id:
            q += " AND network_id=?"
            args.append(network_id)
        if status:
            q += " AND status=?"
            args.append(status)
        q += " ORDER BY created_at DESC"
        with self._conn() as c:
            return pd.read_sql_query(q, c, params=args)

    def metrics_wide(self, run_ids: list[str] | None = None) -> pd.DataFrame:
        with self._conn() as c:
            df = pd.read_sql_query("SELECT * FROM metrics", c)
        if run_ids is not None:
            df = df[df["run_id"].isin(run_ids)]
        if df.empty:
            return pd.DataFrame()
        return df.pivot(index="run_id", columns="key", values="value")

    def runs_with_metrics(self, network_id: str | None = None) -> pd.DataFrame:
        runs = self.runs(network_id)
        if runs.empty:
            return runs
        m = self.metrics_wide(list(runs["run_id"]))
        if m.empty:
            return runs
        m = m.drop(columns=[c for c in m.columns if c in runs.columns])
        return runs.merge(m, left_on="run_id", right_index=True, how="left")

    def experiment_runs(self, experiment: str) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql_query(
                "SELECT r.*, er.role FROM experiment_runs er JOIN runs r ON r.run_id = er.run_id "
                "WHERE er.experiment=?", c, params=(experiment,))

    def experiments(self) -> pd.DataFrame:
        with self._conn() as c:
            return pd.read_sql_query(
                "SELECT e.name, e.description, e.created_at, COUNT(er.run_id) AS runs "
                "FROM experiments e LEFT JOIN experiment_runs er ON e.name = er.experiment "
                "GROUP BY e.name ORDER BY e.created_at DESC", c)

    def get_run(self, run_id: str) -> dict | None:
        with self._conn() as c:
            c.row_factory = sqlite3.Row
            row = c.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                return None
            out = dict(row)
            out["metrics"] = {k: v for k, v in c.execute("SELECT key, value FROM metrics WHERE run_id=?", (run_id,))}
        return out
