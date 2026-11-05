"""Estado pasivo de la píldora cerrada: anillo de batería y mascota cuando el PC está inactivo.

La mascota tiene expresiones que se alternan solas: mira alrededor, parpadea, sonríe (^ ^)
y, si sigues lejos mucho rato, se adormece. Todo es función del tiempo: fácil de probar.
Lógica pura salvo `read_idle_seconds`, que consulta Win32.
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass

# Decisión: la mascota aparece tras 60 s sin teclado ni ratón. Bastante para no
# molestar mientras lees, poco para que se vea al dejar el PC.
IDLE_THRESHOLD_S = 60.0
BLINK_EVERY_S = 4.0
BLINK_LENGTH_S = 0.18
HAPPY_EVERY_S = 15.0
HAPPY_LENGTH_S = 2.4
SLEEPY_AFTER_S = 5 * 60.0


def is_idle(idle_seconds: float, threshold: float = IDLE_THRESHOLD_S) -> bool:
    return idle_seconds >= threshold


@dataclass(frozen=True)
class Eyes:
    openness: float  # 0 cerrado … 1 abierto
    look_x: float  # -1..1
    look_y: float  # -1..1
    mood: str  # "normal" | "happy" | "sleepy"

    @property
    def open(self) -> bool:
        return self.openness > 0.5


def _blink(t: float, every: float, length: float) -> float:
    """Apertura durante un parpadeo: baja y sube con curva suave, no de golpe."""
    phase = t % every
    if phase >= length:
        return 1.0
    return 0.5 + 0.5 * math.cos(2 * math.pi * phase / length)


SACCADE_EVERY_S = 1.35  # cada cuánto cambia de punto al que mira
SACCADE_S = 0.16  # lo que tarda el ojo en saltar al nuevo punto (rápido, como un ojo de verdad)


def _rand(n: int, salt: int) -> float:
    """Pseudoaleatorio estable 0..1 (el mismo t da siempre los mismos ojos: se puede probar)."""
    x = math.sin(n * 12.9898 + salt * 78.233) * 43758.5453
    return x - math.floor(x)


def _target(seg: int) -> tuple[float, float]:
    # Mira a sitios distintos; a veces vuelve al centro para que no parezca nervioso.
    if _rand(seg, 7) < 0.25:
        return 0.0, 0.0
    return _rand(seg, 1) * 2 - 1, (_rand(seg, 2) * 2 - 1) * 0.7


def _smoothstep(x: float) -> float:
    x = 0.0 if x < 0 else 1.0 if x > 1 else x
    return x * x * (3 - 2 * x)


def look_at(t: float) -> tuple[float, float]:
    """Mirada con sacadas: salta rápido a un punto, se queda (con un leve temblor) y vuelve a saltar."""
    seg = int(t // SACCADE_EVERY_S)
    local = t - seg * SACCADE_EVERY_S
    x0, y0 = _target(seg - 1)
    x1, y1 = _target(seg)
    u = _smoothstep(local / SACCADE_S)
    jitter = 0.04 * math.sin(t * 9.0)
    x = max(-1.0, min(1.0, x0 + (x1 - x0) * u + jitter))
    return x, y0 + (y1 - y0) * u


def eyes_at(t: float, idle_for: float = IDLE_THRESHOLD_S) -> Eyes:
    """Ojos en el instante t (segundos desde que empezó la animación)."""
    look_x, look_y = look_at(t)
    if idle_for >= SLEEPY_AFTER_S:
        # Adormecido: párpados a media asta que caen lento y se recuperan; mirada perezosa.
        droop = 0.25 + 0.15 * (0.5 + 0.5 * math.sin(t * 0.7))
        return Eyes(min(droop, _blink(t, 6.0, 0.6)), look_x * 0.3, 0.4, "sleepy")
    if (t % HAPPY_EVERY_S) > HAPPY_EVERY_S - HAPPY_LENGTH_S:
        return Eyes(1.0, 0.0, -0.2, "happy")
    blink = _blink(t, BLINK_EVERY_S, BLINK_LENGTH_S)
    if int(t // BLINK_EVERY_S) % 3 == 2:  # cada tres parpadeos, uno doble
        blink = min(blink, _blink(t - 0.3, BLINK_EVERY_S, BLINK_LENGTH_S))
    return Eyes(blink, look_x, look_y, "normal")


def ring_color(percent: int, charging: bool) -> str:
    """Color del anillo. Decisión: verde normal o cargando, ámbar ≤20 %, rojo ≤10 %."""
    if charging or percent > 20:
        return "#30d158"
    if percent > 10:
        return "#ff9f0a"
    return "#ff453a"


def read_idle_seconds() -> float:
    """Segundos desde la última entrada de teclado/ratón (GetLastInputInfo). 0 fuera de Windows."""
    if sys.platform != "win32":
        return 0.0
    import ctypes
    from ctypes import wintypes

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    info = LASTINPUTINFO(cbSize=ctypes.sizeof(LASTINPUTINFO))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0
