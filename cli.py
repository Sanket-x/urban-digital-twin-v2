"""Command-line interface for the Urban Digital Twin prototype.

Examples (Windows, from the project folder, with the venv activated)::

    python cli.py check
    python cli.py build-network --download          # fetch OSM, clip, build network + plans
    python cli.py run --level peak --seed 1
    python cli.py run --level peak --seed 1 --closure 1392918733#0 --start 600 --end 2400 --response dynamic
    python cli.py experiment all --workers 8         # E0-E3 (about 30-40 min on a 12-thread laptop)
    python cli.py experiment v2 --workers 8          # version-2 experiments (E0b, E4, E5, E7, E8, E9)
    python cli.py report                             # figures + tables in reports/
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from src.config import load_config

log = logging.getLogger("udt")


def cmd_check(args, cfg) -> int:
    from src.simulation.backend import get_backend
    from src.simulation.sumo_env import SumoNotFoundError, find_sumo

    ok = True
    try:
        sumo = find_sumo()
        print(f"[ok] SUMO found: {sumo.home}")
        print(f"     {sumo.version}")
    except SumoNotFoundError as exc:
        print(f"[!!] {exc}")
        ok = False
    print(f"[ok] control interface: {get_backend()[1]}")
    for nid in (cfg.study_area.id, "grid_demo"):
        p = cfg.network_dir(nid) / "network.net.xml"
        print(f"[{'ok' if p.exists() else '!!'}] network '{nid}': {p}")
        ok &= p.exists() or nid == "grid_demo"
    model = cfg.paths.models_dir / "congestion_model.joblib"
    print(f"[{'ok' if model.exists() else '--'}] congestion model: {model if model.exists() else 'not trained yet (python cli.py experiment ml)'}")
    return 0 if ok else 1


def cmd_build_network(args, cfg) -> int:
    from src.data.network import build_grid_network, build_osm_network
    from src.data.osm import clip_osm, download_osm, osm_tag_summary
    from src.experiments.signals_experiment import ensure_reference_plans

    sa = cfg.study_area
    if args.download or not sa.raw_osm.exists():
        if not args.grid_only:
            print("Downloading OSM extract ...")
            print(json.dumps(download_osm(sa.bbox, sa.raw_osm, sa.osm_api_url), indent=2))
    if not args.grid_only:
        if sa.raw_osm.exists():
            print("Clipping:", clip_osm(sa.raw_osm, sa.clipped_osm, sa.bbox, sa.road_types))
            print("Raw OSM tag summary:", json.dumps(osm_tag_summary(sa.raw_osm)["tag_coverage"]))
        elif not sa.clipped_osm.exists():
            print("No OSM data available; use --download (needs internet) or --grid-only.")
            return 1
        net = build_osm_network(cfg)
        print("Built", net)
        ensure_reference_plans(cfg, sa.id)
        print("Reference signal plans (webster, actuated) written.")
    grid = build_grid_network(cfg)
    print("Built fallback grid network", grid)
    return 0


def _scenario_from_args(args, cfg):
    from src.experiments.common import level_scenario
    from src.simulation.scenario import Incident, Response, Scenario

    if args.scenario_json:
        return Scenario.from_dict(json.loads(Path(args.scenario_json).read_text(encoding="utf-8")))
    incident = None
    if args.closure:
        incident = Incident(edges=tuple(args.closure.split(",")), start=args.start, end=args.end)
    resp = Response(args.response, args.compliance, args.period, args.min_gain)
    network = args.network or cfg.study_area.id
    if args.vph:
        return Scenario(name=args.name or "cli-run", network_id=network, vehicles_per_hour=args.vph,
                        seed=args.seed, demand_profile=args.profile, incident=incident, response=resp,
                        signal_plan=args.plan, demand_duration=cfg.simulation.demand_duration,
                        max_duration=cfg.simulation.max_duration)
    return level_scenario(cfg, args.level, args.seed, network_id=network, name=args.name,
                          incident=incident, response=resp, signal_plan=args.plan)


def cmd_run(args, cfg) -> int:
    from src.models.congestion import CongestionPredictor
    from src.simulation.runner import run_scenario
    from src.storage.registry import Registry

    sc = _scenario_from_args(args, cfg)
    predictor = None
    model = cfg.models_dir_for(sc.network_id) / "congestion_model.joblib"
    if sc.incident and sc.response.name == "predictive":
        if not model.exists():
            print("The predictive response needs a trained model: python cli.py experiment ml", file=sys.stderr)
            return 2
        predictor = CongestionPredictor.load(model)
    progress_file = Path(args.progress_file) if args.progress_file else None

    def progress(t, tmax, info):
        if progress_file:
            progress_file.write_text(json.dumps({"t": t, "tmax": tmax, **info}), encoding="utf-8")

    res = run_scenario(cfg, sc, progress=progress, force=args.force, predictor=predictor,
                       record_trajectories=args.trajectories)
    Registry(cfg.paths.registry_db).record_run(res, source=args.source)
    summary = {"run_id": res.run_id, "status": res.status, "error": res.error, "cached": res.cached,
               "runtime_s": round(res.runtime_s, 2), "output_dir": str(res.output_dir), "metrics": res.metrics}
    if args.result_file:
        Path(args.result_file).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0 if res.status == "ok" else 1


def cmd_experiment(args, cfg) -> int:
    from src.experiments import baseline, incident_experiment, ml_experiment, signals_experiment
    from src.optimization.signals import CEMSettings

    which = args.name
    t0 = time.perf_counter()
    settings = CEMSettings(population=8, iterations=3) if args.quick else CEMSettings()
    if which in ("baseline", "all"):
        out = baseline.run(cfg, args.workers)
        print(out["levels_summary"].query("metric == 'total_delay_veh_h'").to_string(index=False))
    if which in ("ml", "all"):
        out = ml_experiment.run(cfg, args.workers)
        rep = out["report"]
        print("best model:", rep.best_model, json.dumps({k: round(v["mae"], 4) for k, v in rep.test.items()}))
    if which in ("signals", "all"):
        out = signals_experiment.run(cfg, args.workers, settings)
        print(out["paired"].to_string(index=False))
    if which in ("signals-robust", "all"):
        out = signals_experiment.run_robust(cfg, args.workers)
        print(out["paired"].to_string(index=False))
    if which in ("incidents", "all"):
        model = cfg.paths.models_dir / "congestion_model.joblib"
        out = incident_experiment.run(cfg, args.workers, model if model.exists() else None)
        print("selected dynamic setting:", out["best"])
        print(out["paired"].to_string(index=False))
    if which in V2_EXPERIMENTS or which == "v2":
        import pandas as pd

        from src.experiments import v2_experiments as v2

        for name in ([which] if which != "v2" else list(V2_EXPERIMENTS)):
            target = V2_EXPERIMENTS[name]
            if target.startswith("v2_ml."):
                from src.experiments import v2_ml

                fn = getattr(v2_ml, target.split(".", 1)[1])
            else:
                fn = getattr(v2, target)
            out = fn(cfg, args.workers)
            if name == "mixed-sweep":
                print(v2.summarize_sweep(out))
            elif isinstance(out, pd.DataFrame):
                print(out.head(15).to_string(index=False))
            else:
                key = "paired" if "paired" in out else next(iter(out))
                print(f"== {name}")
                print(out[key].to_string(index=False))
    print(f"done in {time.perf_counter() - t0:.0f} s")
    return 0


V2_EXPERIMENTS = {"mixed-sweep": "mixed_sweep", "max-pressure-tune": "max_pressure_tune",
                  "max-pressure": "max_pressure", "ambulance": "ambulance",
                  "weather": "weather", "detour-overload": "detour_overload", "policies": "policies",
                  "playbook": "playbook", "multi-horizon": "v2_ml.multi_horizon", "sensors": "v2_ml.sensor_study"}


def cmd_export_static(args, cfg) -> int:
    from src.export_static import export

    print(json.dumps(export(Path(args.out), with_day=args.with_day), indent=2))
    return 0


def cmd_build_places(args, cfg) -> int:
    from src.data.osm import download_osm
    from src.data.pois import build_places

    sa = cfg.study_area
    if args.download:
        if not sa.places_osm:
            print("set study_area.places_osm in the config to download a buildings-and-places extract")
            return 2
        print(json.dumps(download_osm(sa.bbox, sa.places_osm, sa.osm_api_url, places=True), indent=2))
    print(json.dumps(build_places(cfg), indent=2))
    return 0


def cmd_optimize_signals(args, cfg) -> int:
    from src.experiments.signals_experiment import optimise
    from src.optimization.signals import CEMSettings

    settings = CEMSettings(population=args.population, iterations=args.iterations, seed=args.cem_seed)
    seeds = tuple(int(s) for s in args.seeds.split(",")) if args.seeds else None

    def show(rec):
        print(f"iteration {rec['iteration']}: best so far J = {rec['best_so_far']:.2f} veh·h "
              f"(iteration mean {rec['iter_mean']:.2f})", flush=True)

    path, history = optimise(cfg, args.network, args.level, settings, args.workers, seeds, progress=show,
                             name=args.name)
    print("Saved plan:", path)
    return 0


def cmd_repair_metrics(args, cfg) -> int:
    """One-off migration: recompute trip-based metrics of stored runs (see METHODOLOGY / TEST_REPORT)."""
    from src.metrics.extract import repair_trip_metrics
    from src.storage.registry import Registry

    reg = Registry(cfg.paths.registry_db)
    changed = 0
    runs_dir = cfg.paths.experiments_dir / "runs"
    for d in sorted(runs_dir.iterdir()) if runs_dir.exists() else []:
        sc_file = d / "scenario.json"
        if not sc_file.exists():
            continue
        sc = json.loads(sc_file.read_text(encoding="utf-8"))
        if repair_trip_metrics(d, int(sc["demand_duration"])):
            changed += 1
            meta = json.loads((d / "metrics.json").read_text(encoding="utf-8"))
            if reg.get_run(d.name) is not None:
                reg.update_metrics(d.name, meta["metrics"])
    print(f"repaired {changed} run(s)")
    return 0


def cmd_serve(args, cfg) -> int:
    """Start the web app: FastAPI backend + built React frontend (frontend/dist)."""
    import socket

    import uvicorn

    if sys.platform == "win32":
        # Windows asyncio creates its wakeup socket over loopback. Probe with a
        # timeout so a blocked connection does not hang before Uvicorn listens.
        try:
            with socket.create_server(("127.0.0.1", 0)) as listener:
                with socket.create_connection(listener.getsockname(), timeout=1):
                    pass
        except OSError as exc:
            print(f"Windows could not open the local connection the web server needs ({exc}).", file=sys.stderr)
            print("Open site\\Start_Urban_Digital_Twin.cmd from Windows File Explorer to start it locally.", file=sys.stderr)
            return 1

    has_frontend = (Path(__file__).resolve().parent / "frontend" / "dist" / "index.html").is_file()
    if not has_frontend:
        print("Note: frontend/dist not found - API only. Build it with: cd frontend && npm install && npm run build")

    if not args.open_browser or not has_frontend:
        uvicorn.run("src.api.server:app", host=args.host, port=args.port, access_log=False)
        return 0

    import threading
    import webbrowser

    class BrowserServer(uvicorn.Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets=sockets)
            if self.started:
                host, port, *_ = self.servers[0].sockets[0].getsockname()
                host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(host, host)
                url = f"http://[{host}]:{port}/" if ":" in host else f"http://{host}:{port}/"
                print(f"Open {url} if your browser does not open automatically.", flush=True)
                threading.Thread(target=webbrowser.open_new_tab, args=(url,), daemon=True).start()

    server = BrowserServer(uvicorn.Config("src.api.server:app", host=args.host, port=args.port, access_log=False))
    server.run()
    return 0 if server.started else 1


def cmd_report(args, cfg) -> int:
    from src.visualization.report import build_report

    path = build_report(cfg)
    print("Report written to", path)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="AI Digital Twin for Urban Infrastructure")
    p.add_argument("--config", default=None, help="path to a YAML config (default: config/default.yaml)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check", help="verify SUMO, networks and model")

    b = sub.add_parser("build-network", help="download/clip OSM and build SUMO networks")
    b.add_argument("--download", action="store_true", help="(re)download the OSM extract")
    b.add_argument("--grid-only", action="store_true", help="only build the offline grid network")

    r = sub.add_parser("run", help="run one scenario")
    r.add_argument("--scenario-json")
    r.add_argument("--network")
    r.add_argument("--name")
    r.add_argument("--level", default="medium", choices=["low", "medium", "peak"])
    r.add_argument("--vph", type=int, help="custom vehicles per hour (overrides --level)")
    r.add_argument("--profile", default="uniform", choices=["uniform", "peaked"])
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--plan", default="default")
    r.add_argument("--closure", help="comma-separated edge ids to close")
    r.add_argument("--start", type=int, default=600)
    r.add_argument("--end", type=int, default=2400)
    r.add_argument("--response", default="none", choices=["none", "broadcast", "dynamic", "predictive"])
    r.add_argument("--compliance", type=float, default=0.5)
    r.add_argument("--period", type=int, default=180)
    r.add_argument("--min-gain", type=float, default=0.1)
    r.add_argument("--force", action="store_true", help="ignore cached results")
    r.add_argument("--trajectories", action="store_true", help="also record vehicle positions for the animated map")
    r.add_argument("--progress-file")
    r.add_argument("--result-file")
    r.add_argument("--source", default="cli")

    e = sub.add_parser("experiment", help="run controlled experiments")
    e.add_argument("name", choices=["baseline", "ml", "signals", "signals-robust", "incidents", "all", "v2",
                                    *V2_EXPERIMENTS])
    e.add_argument("--workers", type=int, default=None)
    e.add_argument("--quick", action="store_true", help="smaller CEM budget (for demos)")

    o = sub.add_parser("optimize-signals", help="Cross-Entropy signal-timing optimisation")
    o.add_argument("--network")
    o.add_argument("--level", default="peak", choices=["low", "medium", "peak"])
    o.add_argument("--population", type=int, default=16)
    o.add_argument("--iterations", type=int, default=8)
    o.add_argument("--seeds", help="comma-separated training seeds (default: config train seeds)")
    o.add_argument("--cem-seed", type=int, default=0)
    o.add_argument("--workers", type=int, default=None)
    o.add_argument("--name", default=None, help="plan name (default cem_<level>)")

    sub.add_parser("report", help="generate figures and tables from experiment outputs")
    sv = sub.add_parser("serve", help="start the web app (API + React frontend)")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--open-browser", action="store_true", help="open the website after the server starts")
    sub.add_parser("repair-metrics", help="recompute trip-based metrics of stored runs (one-off migration)")
    bp = sub.add_parser("build-places", help="extract points of interest and building footprints from the raw OSM")
    bp.add_argument("--download", action="store_true",
                    help="first download study_area.places_osm (buildings and places) from Overpass")
    ex = sub.add_parser("export-static", help="export a read-only static copy of the web app (public demo link)")
    ex.add_argument("--out", default="site")
    ex.add_argument("--with-day", action="store_true", help="include the 24-hour run (about 100 MB of windows)")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config(args.config)
    return {"check": cmd_check, "build-network": cmd_build_network, "run": cmd_run,
            "experiment": cmd_experiment, "optimize-signals": cmd_optimize_signals,
            "report": cmd_report, "repair-metrics": cmd_repair_metrics,
            "serve": cmd_serve, "build-places": cmd_build_places,
            "export-static": cmd_export_static}[args.cmd](args, cfg)


if __name__ == "__main__":
    sys.exit(main())
