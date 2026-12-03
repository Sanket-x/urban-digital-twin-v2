"""Select the SUMO control interface.

``libsumo`` runs SUMO in-process and is roughly 10x faster than the socket
based ``traci`` for the per-edge state sampling used by the digital twin
(measured on this network: about 6 s vs 64 s for a 1-hour, 1 300 veh/h run).
Both expose the same module-level API (``start``, ``simulationStep``,
``edge``, ``vehicle``, ...), so results are identical; only speed differs.
``libsumo`` allows only one simulation per process, so the dashboard and the
experiment runner execute simulations in worker processes.

See ``src/__init__.py`` for a Windows DLL-order issue that can make libsumo
unavailable; when that happens a warning with the reason is logged instead of
falling back silently.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)
_warned = False


def get_backend():
    """Return ``(module, name)``. Set UDT_BACKEND=traci to force TraCI."""
    global _warned
    if os.environ.get("UDT_BACKEND", "").lower() != "traci":
        try:
            import libsumo  # type: ignore

            return libsumo, "libsumo"
        except ImportError as exc:  # pragma: no cover - depends on installation
            if not _warned:
                log.warning("libsumo unavailable (%s); using the slower TraCI socket interface. "
                            "Import 'src' (which loads libsumo first) before sqlite3 to avoid this.", exc)
                _warned = True
    import traci  # type: ignore

    return traci, "traci"
