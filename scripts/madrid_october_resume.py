"""Import the official October ZIP from Downloads, then run both frozen confirmations once."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_validation import sha256  # noqa: E402


def validate_archive(path: Path) -> None:
    """Check the archive and first dated row before copying; full-month checks remain in the downloader."""
    with zipfile.ZipFile(path) as archive:
        csv = [entry for entry in archive.infolist() if entry.filename.lower().endswith(".csv")]
        if len(csv) != 1:
            raise ValueError("Expected exactly one historical traffic CSV in the archive")
        with archive.open(csv[0]) as stream:
            header = stream.readline().decode("utf-8-sig", errors="replace").strip().split(";")
            header = [value.strip('"') for value in header]
            if not {"id", "fecha", "intensidad"}.issubset(header):
                raise ValueError("The ZIP does not have the expected Madrid traffic fields")
            sample = stream.readline().decode("utf-8-sig", errors="replace").strip().split(";")
            date = sample[header.index("fecha")].strip('"') if len(sample) == len(header) else ""
            if not date.startswith("2026-10-"):
                raise ValueError("The archive's first dated record is not October 2026")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    folder = ROOT / "reports/madrid_core/october_resume"
    folder.mkdir(parents=True, exist_ok=True)
    canonical = ROOT / "data/raw/madrid/traffic/10-2026.zip"
    protocol = json.loads((ROOT / "config/madrid_october_confirmation.json").read_text())
    candidates = []
    if args.archive:
        candidates = [args.archive.resolve()]
    elif canonical.exists():
        candidates = [canonical]
    else:
        roots = {Path.home() / "Downloads", Path("C:/Users/Sanket Thakore/Downloads"), Path("D:/Downloads")}
        for directory in roots:
            if directory.is_dir():
                for pattern in ("208627-162-transporte-ptomedida-historico*.zip", "10-2026*.zip"):
                    candidates.extend(directory.glob(pattern))
        candidates = sorted(set(candidates), key=lambda p: p.stat().st_mtime, reverse=True)
    if not candidates:
        status = {"status": "waiting_for_official_archive", "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
                  "download_url": protocol["download_url"], "searched": "Project archive and normal Downloads locations",
                  "next_command": ".venv/Scripts/python.exe scripts/madrid_october_resume.py",
                  "point_models_refitted": False, "outcomes_inspected": False, "app_model_replaced": False}
        (folder / "STATUS.json").write_text(json.dumps(status, indent=2), encoding="utf-8")
        print("October ZIP not found. Save the official archive in Downloads and rerun this command.", flush=True)
        print(protocol["download_url"], flush=True)
        return 2
    selected = candidates[0]
    validate_archive(selected)
    if canonical.exists() and sha256(canonical) != sha256(selected):
        raise ValueError("A different canonical October archive already exists; refusing to replace it")
    if selected.resolve() != canonical.resolve():
        partial = canonical.with_suffix(".zip.importing")
        shutil.copyfile(selected, partial)
        if sha256(partial) != sha256(selected):
            raise ValueError("Archive copy checksum mismatch")
        partial.replace(canonical)
    manifest = {"imported_at_utc": datetime.now(timezone.utc).isoformat(), "source_path": str(selected),
                "archive_sha256": sha256(canonical), "expected_source_url": protocol["download_url"],
                "script_sha256": sha256(Path(__file__)), "remote_download_performed_by_this_script": False}
    (folder / "import_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    # Each existing runner verifies its preregistered model and method signatures before scoring.
    commands = [[sys.executable, str(ROOT / "scripts/madrid_october_download.py")],
                [sys.executable, str(ROOT / "scripts/madrid_october_confirm.py")],
                [sys.executable, str(ROOT / "scripts/madrid_stratified_intervals.py"), "--month", "october", "--cohort", "core"]]
    for command in commands:
        subprocess.run(command, cwd=ROOT, check=True)
    (folder / "STATUS.json").write_text(json.dumps({"status": "both_confirmation_runners_completed",
        "note": "Completion is not a claim that coverage passed; inspect the frozen confirmation reports",
        "archive_sha256": sha256(canonical), "app_model_replaced": False}, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
