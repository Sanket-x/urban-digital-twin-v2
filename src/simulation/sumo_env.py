"""Locate a SUMO installation and its binaries/tools.

Lookup order:
1. The ``SUMO_HOME`` environment variable (official Windows installer sets it).
2. The ``eclipse-sumo`` pip package (``import sumo``), used by requirements.txt.
"""
from __future__ import annotations

import functools
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


class SumoNotFoundError(RuntimeError):
    """Raised when SUMO binaries cannot be located."""


INSTALL_HINT = (
    "SUMO was not found. Install it with `pip install -r requirements.txt` "
    "(provides the eclipse-sumo package) or install SUMO from "
    "https://sumo.dlr.de/docs/Downloads.php and set the SUMO_HOME environment variable."
)


@dataclass(frozen=True)
class SumoInstallation:
    home: Path

    def binary(self, name: str) -> Path:
        exe = name + (".exe" if os.name == "nt" else "")
        path = self.home / "bin" / exe
        if not path.exists():
            raise SumoNotFoundError(f"SUMO binary '{exe}' not found in {path.parent}. {INSTALL_HINT}")
        return path

    def tool(self, *parts: str) -> Path:
        path = self.home.joinpath("tools", *parts)
        if not path.exists():
            raise SumoNotFoundError(f"SUMO tool not found: {path}")
        return path

    def data(self, *parts: str) -> Path:
        return self.home.joinpath("data", *parts)

    @property
    def version(self) -> str:
        return self.get_version()

    def get_version(self, timeout: float = 30) -> str:
        return _read_version(self.binary("sumo"), timeout)


@functools.lru_cache(maxsize=4)
def _read_version(binary: Path, timeout: float) -> str:
    out = subprocess.run([str(binary), "--version"], capture_output=True,
                         text=True, timeout=timeout, check=False)
    first = (out.stdout or "").splitlines()
    return first[0].strip() if first else "unknown"


def _candidate_homes() -> list[Path]:
    homes: list[Path] = []
    env = os.environ.get("SUMO_HOME")
    if env:
        homes.append(Path(env))
    try:
        import sumo  # type: ignore  # eclipse-sumo pip package

        homes.append(Path(sumo.SUMO_HOME))
    except Exception:  # pragma: no cover - depends on environment
        pass
    return homes


@functools.lru_cache(maxsize=1)
def find_sumo() -> SumoInstallation:
    """Return the first SUMO installation that contains a ``sumo`` binary."""
    for home in _candidate_homes():
        exe = home / "bin" / ("sumo.exe" if os.name == "nt" else "sumo")
        if exe.exists():
            inst = SumoInstallation(home=home.resolve())
            os.environ.setdefault("SUMO_HOME", str(inst.home))
            tools = str(inst.home / "tools")
            if tools not in sys.path:
                sys.path.append(tools)
            return inst
    raise SumoNotFoundError(INSTALL_HINT)


def sumo_available() -> bool:
    try:
        find_sumo()
        return True
    except SumoNotFoundError:
        return False


def run_tool(args: list[str], cwd: Path | None = None, timeout: int = 600) -> subprocess.CompletedProcess:
    """Run a SUMO command line program and raise with its stderr on failure."""
    proc = subprocess.run([str(a) for a in args], capture_output=True, text=True, cwd=cwd,
                          timeout=timeout, check=False)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").strip().splitlines()[-15:])
        raise RuntimeError(f"Command failed ({proc.returncode}): {Path(str(args[0])).name}\n{tail}")
    return proc
