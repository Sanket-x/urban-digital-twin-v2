"""Test SUMO's alternate insertion scheduler with the frozen Madrid inputs."""
from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from scripts.madrid_movement_passages import entries  # noqa: E402
from src.experiments.madrid_calibration import geh  # noqa: E402
from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> None:
    frozen = ROOT / "experiments/madrid/candidate_validation_2026-11-16/movement_counts/retimed"
    work = ROOT / "experiments/madrid/completion_eager_insert/seed1"
    out = ROOT / "reports/madrid_core/completion_checks/insertion_retry"
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    source_run = json.loads((frozen / "result.json").read_text())
    command = json.loads((frozen / "command.json").read_text())
    inputs = {p: sha256(ROOT / p) for p in source_run["inputs"]}
    if inputs != source_run["inputs"]:
        raise ValueError("Frozen simulation input changed")
    additional = [Path(p) for p in command[command.index("-a") + 1].split(",")]
    edge_output = frozen / "edgedata.add.xml"
    isolated_output = work / edge_output.name
    isolated_output.write_bytes(edge_output.read_bytes())
    command[command.index("-a") + 1] = ",".join(str(isolated_output if p == edge_output else p) for p in additional)
    command.remove("--no-step-log")
    command.extend(["--eager-insert", "true", "--step-log.period", "900"])
    protocol = {"change": "Retry subsequent queued vehicles after the first failed insertion, keeping SUMO safety checks",
                "seed": 1, "original_gate": {"roads_passing": 29, "roads": 33, "collisions": 0},
                "holdout_labels_used_in_design": False, "inputs": {**inputs, **{
                    p.relative_to(ROOT).as_posix(): sha256(p) for p in [*additional, frozen / "command.json", Path(__file__)]}}}
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2) + "\n", encoding="utf-8")
    (work / "command.json").write_text(json.dumps(command, indent=2) + "\n", encoding="utf-8")
    print("Started seed 1 with eager insertion", flush=True)
    with (work / "sumo.log").open("wb") as log:
        subprocess.run(command, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1200)
    stats = ET.parse(work / "stats.xml").getroot()
    waiting = int(stats.find("vehicles").get("waiting"))
    teleports = int(stats.find("teleports").get("total"))
    collisions = int(stats.find("safety").get("collisions"))
    rows = pd.read_csv(frozen / "geh_by_edge.csv").rename(columns={"simulated_vph": "baseline_vph", "geh": "baseline_geh"})
    rows["simulated_vph"] = rows.edge.map(entries(work / "sim_edgedata.xml")).fillna(0)
    rows["geh"] = geh(rows.simulated_vph, rows.observed_vph)
    rows.to_csv(out / "scores.csv", index=False)
    metrics = {key: {"roads": len(group), "frozen_passing": int(group.baseline_geh.lt(5).sum()),
                     "trial_passing": int(group.geh.lt(5).sum()),
                     "frozen_mae_vph": float(abs(group.baseline_vph - group.observed_vph).mean()),
                     "trial_mae_vph": float(abs(group.simulated_vph - group.observed_vph).mean())}
               for key, group in rows.groupby("set") if key != "other"}
    result = {"frozen": {key: source_run[key] for key in ("not_inserted", "teleports", "collision_events")},
              "trial": {"not_inserted": waiting, "teleports": teleports, "collision_events": collisions},
              "scores": metrics, "single_seed_gate_met": metrics["validation"]["trial_passing"] >= 29 and collisions == 0}
    (out / "evidence.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2), flush=True)


if __name__ == "__main__":
    main()
