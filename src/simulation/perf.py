"""Process-level performance helpers.

On Windows 11 laptops with hybrid CPUs, processes without a foreground
window can be marked for "power throttling" (EcoQoS) and scheduled on
efficiency cores at low clock speed. Simulation workers are such processes.
:func:`disable_power_throttling` opts *the current process only* out of
execution-speed throttling via the documented ``SetProcessInformation``
API; it changes no system setting and is a no-op on other platforms.
"""
from __future__ import annotations

import ctypes
import os
from ctypes import wintypes

_PROCESS_POWER_THROTTLING = 4            # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
_EXECUTION_SPEED = 0x1                   # PROCESS_POWER_THROTTLING_EXECUTION_SPEED


class _ThrottlingState(ctypes.Structure):
    _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]


def disable_power_throttling() -> bool:
    """Ask Windows not to throttle this process. Returns True on success."""
    if os.name != "nt":
        return False
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetProcessInformation.restype = wintypes.BOOL
        state = _ThrottlingState(1, _EXECUTION_SPEED, 0)   # control speed, state 0 = not throttled
        ok = k32.SetProcessInformation(k32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                       ctypes.byref(state), ctypes.sizeof(state))
        return bool(ok)
    except Exception:  # pragma: no cover - depends on Windows build
        return False
