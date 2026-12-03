"""Download the official October archive and filter the original detector IDs, preserving old data."""
from __future__ import annotations

import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.experiments.madrid_validation import sha256  # noqa: E402


def main() -> int:
    import pandas as pd
    import requests

    protocol_path = ROOT / "config/madrid_october_confirmation.json"
    protocol = json.loads(protocol_path.read_text())
    folder = ROOT / "reports/madrid_core/confirmation_october"
    folder.mkdir(parents=True, exist_ok=True)
    model_dir = ROOT / "reports/madrid_core/validation/models"
    registered = folder / "registration.json"
    signature = {"protocol_sha256": sha256(protocol_path),
                 "model_sha256": {p.name: sha256(p) for p in sorted(model_dir.glob("*.joblib"))},
                 "registered_at_utc": datetime.now(timezone.utc).isoformat()}
    if registered.exists():
        old = json.loads(registered.read_text())
        if any(old[k] != signature[k] for k in ("protocol_sha256", "model_sha256")):
            raise ValueError("Confirmation protocol/models changed after registration")
    else:
        registered.write_text(json.dumps(signature, indent=2), encoding="utf-8")
    archive = ROOT / "data/raw/madrid/traffic/10-2026.zip"
    if not archive.exists():
        partial = archive.with_suffix(".zip.part")
        start = time.monotonic()
        with requests.get(protocol["download_url"], stream=True, timeout=(20, 40)) as response:
            response.raise_for_status()
            total = 0
            reported = 0
            with partial.open("wb") as stream:
                for chunk in response.iter_content(1024 * 1024):
                    stream.write(chunk)
                    total += len(chunk)
                    if total - reported >= 10 * 1024 * 1024:
                        print(f"October download: {total / 1024**2:.0f} MiB", flush=True)
                        reported = total
        if not zipfile.is_zipfile(partial):
            raise ValueError("Downloaded response is not a ZIP archive")
        partial.replace(archive)
        print(f"Download complete in {time.monotonic() - start:.1f}s", flush=True)
    from src.data.madrid import read_month

    old = pd.read_parquet(ROOT / "data/processed/madrid_core_counts.parquet", columns=["id"])
    ids = set(old.id.astype(int))
    data = read_month(archive, ids, chunksize=1_000_000)
    if not data.fecha.between("2026-10-01", "2026-10-31 23:59:59").all():
        raise ValueError("Downloaded archive has unexpected measurement dates")
    target = ROOT / "data/processed/madrid_core_counts_october.parquet"
    data.to_parquet(target, index=False)
    manifest = {"downloaded_at_utc": datetime.now(timezone.utc).isoformat(), "url": protocol["download_url"],
                "source": protocol["source_page"], "licence": protocol["source_licence"],
                "archive_sha256": sha256(archive), "counts_sha256": sha256(target), "rows": len(data),
                "detectors": int(data.id.nunique()), "first": str(data.fecha.min()), "last": str(data.fecha.max()),
                "protocol_sha256": sha256(protocol_path), "registration_sha256": sha256(registered)}
    (folder / "data_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
