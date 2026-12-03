import zipfile

import pytest

from scripts.madrid_october_resume import validate_archive


def test_october_archive_gate_accepts_matching_month_and_fields(tmp_path):
    path = tmp_path / "traffic.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("10-2026.csv", "id;fecha;intensidad\n123;2026-10-01 00:00:00;50\n")
    validate_archive(path)


def test_wrong_month_is_rejected_before_any_copy_or_confirmation(tmp_path):
    path = tmp_path / "traffic.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("09-2026.csv", "id;fecha;intensidad\n123;2026-09-01 00:00:00;50\n")
    with pytest.raises(ValueError, match="not October"):
        validate_archive(path)
