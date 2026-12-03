"""Urban Digital Twin prototype package.

Windows DLL load-order workaround (diagnosed in this project)
-----------------------------------------------------------
libsumo ships its own ``arrow.dll`` and a newer ``sqlite3.dll`` (used by
SUMO's parquet output and GDAL/PROJ). Windows keeps only one DLL per name
per process, so the import order matters:

1. ``pyarrow`` must be imported BEFORE libsumo (otherwise pandas cannot
   read/write Parquet: "Unable to find a usable engine"), and
2. libsumo must be imported BEFORE Python's ``sqlite3`` (otherwise libsumo
   fails with "DLL load failed ... The specified procedure could not be
   found" and the code would fall back to the ~10x slower TraCI).

Importing the ``src`` package performs the imports in this order. The
pinned versions (pyarrow 23.x matching libsumo 1.27.1) are in requirements.txt.
"""
try:  # pragma: no cover - environment dependent
    import pyarrow as _pyarrow  # noqa: F401
    import pyarrow.parquet as _pq  # noqa: F401
except Exception:
    _pyarrow = None
try:  # pragma: no cover - environment dependent
    import libsumo as _libsumo  # noqa: F401
except Exception:  # libsumo is optional; src.simulation.backend reports the reason
    _libsumo = None
