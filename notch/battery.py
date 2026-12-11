"""Estado de batería vía GetSystemPowerStatus (Win32, sin dependencias)."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field

UNKNOWN_TIME = 0xFFFFFFFF


@dataclass(frozen=True)
class Battery:
    percent: int
    charging: bool  # enchufado (ACLineStatus = 1)
    # Segundos de autonomía que estima Windows (None si no lo sabe o está enchufado). Fuera de la
    # comparación: cambia cada pocos segundos y no debe contar como "cambio de batería" (avisos, repintado).
    seconds_left: int | None = field(default=None, compare=False)


def _parse_status(ac_line: int, percent: int, life_time: int = UNKNOWN_TIME) -> Battery | None:
    """Convierte los campos crudos de SYSTEM_POWER_STATUS. 255 = desconocido."""
    if percent == 255:
        return None
    life = None if life_time in (UNKNOWN_TIME, -1) or life_time <= 0 or ac_line == 1 else int(life_time)
    return Battery(percent=percent, charging=ac_line == 1, seconds_left=life)


def remaining_text(b: Battery) -> str:
    """'Enchufado', '3,5 h restantes', '40 min restantes' o 'Calculando…'."""
    if b.charging:
        return "Enchufado"
    if not b.seconds_left:
        return "Calculando…"
    mins = round(b.seconds_left / 60)
    if mins < 60:
        return f"{mins} min restantes"
    hours = round(mins / 30) / 2  # a la media hora
    return f"{hours:g} h restantes".replace(".", ",")


def read_battery() -> Battery | None:
    """Batería actual, o None si no hay batería o no es Windows."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class SYSTEM_POWER_STATUS(ctypes.Structure):
        # Bytes sin signo: 255 = desconocido (con wintypes.BYTE, que tiene signo, salía -1).
        _fields_ = [
            ("ACLineStatus", ctypes.c_ubyte),
            ("BatteryFlag", ctypes.c_ubyte),
            ("BatteryLifePercent", ctypes.c_ubyte),
            ("SystemStatusFlag", ctypes.c_ubyte),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    status = SYSTEM_POWER_STATUS()
    ok = ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
    if not ok:
        return None
    return _parse_status(status.ACLineStatus, status.BatteryLifePercent, status.BatteryLifeTime)
