"""Estado de batería vía GetSystemPowerStatus (Win32, sin dependencias)."""

from __future__ import annotations

import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Battery:
    percent: int
    charging: bool


def _parse_status(ac_line: int, percent: int) -> Battery | None:
    """Convierte los campos crudos de SYSTEM_POWER_STATUS. 255 = desconocido."""
    if percent == 255:
        return None
    return Battery(percent=percent, charging=ac_line == 1)


def read_battery() -> Battery | None:
    """Batería actual, o None si no hay batería o no es Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", wintypes.BYTE),
            ("BatteryFlag", wintypes.BYTE),
            ("BatteryLifePercent", wintypes.BYTE),
            ("SystemStatusFlag", wintypes.BYTE),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    status = SYSTEM_POWER_STATUS()
    ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if not ok:
        return None
    return _parse_status(status.ACLineStatus, status.BatteryLifePercent)
