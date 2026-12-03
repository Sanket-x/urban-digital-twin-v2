"""Madrid real-data pipeline: network -> detector matching -> counts -> demand calibration (experiment M1).

Every step reads config/madrid.yaml and the raw open-data files in data/raw/madrid/ (downloaded
manually with permission; see docs). Outputs:

    <net_root>/madrid_core/network.net.xml, network_info.json, detectors.csv
    data/processed/madrid_core_counts.parquet           (built once, reused)
    <out>/                                               calibration files, geh_by_edge.csv, summary.json

By default the network is built into the experiment folder, so network variants (e.g. a larger
junction-join distance) can be tested without touching networks/madrid_core used by the web app.
Pass --install to build into networks/ instead.

Examples
    python scripts/madrid_pipeline.py --out experiments/madrid/j10
    python scripts/madrid_pipeline.py --out experiments/madrid/j20 --join-dist 20 --tls-join-dist 30
    python scripts/madrid_pipeline.py --out experiments/madrid/final --join-dist 20 --tls-join-dist 30 --install
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.config import load_config  # noqa: E402

RAW = ROOT / "data" / "raw" / "madrid"
COUNTS = ROOT / "data" / "processed" / "madrid_core_counts.parquet"


def build_network(cfg) -> Path:
    from src.data.network import build_osm_network

    net = build_osm_network(cfg)
    info = json.loads((net.parent / "network_info.json").read_text(encoding="utf-8"))
    print(f"network: {info.get('edges')} edges, {info.get('junctions')} junctions, "
          f"{info.get('traffic_lights')} signals -> {net}")
    return net


def match(cfg, net_path: Path) -> Path:
    import sumolib

    from src.data.madrid import load_locations, match_detectors

    loc = load_locations(next((RAW / "locations").glob("pmed_ubicacion_*.csv")), cfg.study_area.bbox)
    det = match_detectors(sumolib.net.readNet(str(net_path)), loc)
    out = net_path.parent / "detectors.csv"
    det.to_csv(out, index=False)
    print(f"detectors: {det.edge.notna().sum()} of {len(det)} matched -> {out}")
    return out


def counts(cfg, detectors: Path) -> Path:
    import pandas as pd

    from src.data.madrid import build_counts

    if COUNTS.exists():
        print(f"counts: reusing {COUNTS}")
        return COUNTS
    ids = set(pd.read_csv(detectors)["id"].astype(int))
    df = build_counts(sorted((RAW / "traffic").glob("*.zip")), ids)
    COUNTS.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(COUNTS, index=False)
    print(f"counts: {len(df)} rows, {df.id.nunique()} detectors -> {COUNTS}")
    return COUNTS


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config" / "madrid.yaml"))
    ap.add_argument("--out", required=True, help="experiment output folder")
    ap.add_argument("--join-dist", type=float, default=None, help="netconvert --junctions.join-dist (m)")
    ap.add_argument("--tls-join-dist", type=float, default=None,
                    help="netconvert --tls.join-dist (m); 0 keeps every signal as its own program")
    ap.add_argument("--minimal-shape", action="store_true", help="netconvert --junctions.minimal-shape")
    ap.add_argument("--install", action="store_true", help="build into networks/ (used by the web app)")
    ap.add_argument("--skip-network", action="store_true", help="reuse an existing network in the target folder")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    cfg = load_config(args.config)
    sa = cfg.study_area
    sa = dataclasses.replace(
        sa,
        junctions_join_dist=sa.junctions_join_dist if args.join_dist is None else args.join_dist,
        tls_join_dist=sa.tls_join_dist if args.tls_join_dist is None else args.tls_join_dist,
        junctions_minimal_shape=sa.junctions_minimal_shape or args.minimal_shape)
    out = (ROOT / args.out).resolve()
    paths = cfg.paths if args.install else dataclasses.replace(cfg.paths, networks_dir=out / "network")
    cfg = dataclasses.replace(cfg, study_area=sa, paths=paths)

    net = cfg.network_dir(sa.id) / "network.net.xml"
    if not (args.skip_network and net.exists()):
        net = build_network(cfg)
    det = match(cfg, net)
    cnt = counts(cfg, det)

    from src.experiments.madrid_calibration import run

    summ = run(cfg, out, cnt, seed=args.seed)
    summ["network"] = {"junctions_join_dist": sa.junctions_join_dist, "tls_join_dist": sa.tls_join_dist,
                       "junctions_minimal_shape": sa.junctions_minimal_shape, "net": str(net)}
    (out / "summary.json").write_text(json.dumps(summ, indent=2), encoding="utf-8")
    print(json.dumps(summ, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
