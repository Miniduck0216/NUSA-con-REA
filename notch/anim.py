"""Animación con muelles: movimiento continuo que se adapta si el destino cambia a mitad.

Un muelle con amortiguación algo por debajo de la crítica rebota apenas al llegar:
se siente vivo sin parecer de goma. Independiente de los FPS.
"""

from __future__ import annotations

import math


class Spring:
    def __init__(self, value: float = 0.0, stiffness: float = 260.0, damping_ratio: float = 0.82,
                 precision: float = 1e-3) -> None:
        self.value = value
        self.target = value
        self.velocity = 0.0
        self.damping_ratio = damping_ratio
        self.c = 0.0
        self.k = stiffness  # fija también la amortiguación (ver la propiedad)
        # Distancia al destino a partir de la cual se da por llegado. Para muelles en píxeles basta con
        # centésimas: seguir moviendo milésimas invisibles solo gastaba frames.
        self.precision = precision

    @property
    def k(self) -> float:
        return self._k

    @k.setter
    def k(self, stiffness: float) -> None:
        # Al cambiar la rigidez (animación "rápida") se recalcula la amortiguación: si no, la proporción
        # cambiaba y el muelle pasaba a rebotar más de la cuenta.
        self._k = stiffness
        self.c = 2 * self.damping_ratio * math.sqrt(stiffness)

    def set(self, target: float) -> None:
        self.target = target

    def snap(self, value: float) -> None:
        self.value = self.target = value
        self.velocity = 0.0

    @property
    def settled(self) -> bool:
        return abs(self.target - self.value) < self.precision and abs(self.velocity) < self.precision * 10

    def step(self, dt: float) -> float:
        # Tiempo real: el muelle avanza lo que de verdad pasó (con 60, 144 o 165 Hz llega igual).
        # Una pausa muy larga (> 0,1 s) se recorta para no lanzarlo de golpe.
        dt = max(0.0, min(dt, 0.1))
        n = max(1, int(dt / 0.004) + 1)  # pasos internos de ≤ 4 ms: estable aunque el frame tarde
        h = dt / n
        for _ in range(n):
            a = self._k * (self.target - self.value) - self.c * self.velocity
            self.velocity += a * h
            self.value += self.velocity * h
        if self.settled:
            self.snap(self.target)
        return self.value


def approach(value: float, target: float, dt: float, rate: float = 14.0) -> float:
    """Acercamiento exponencial suave (para brillos de hover y opacidades)."""
    return target + (value - target) * math.exp(-rate * max(0.0, dt))


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1 - (1 - t) ** 3


def ease_out_back(t: float, overshoot: float = 1.7) -> float:
    """Llega un poco más allá y vuelve: da sensación de "pop" al aparecer."""
    t = clamp01(t)
    c3 = overshoot + 1
    return 1 + c3 * (t - 1) ** 3 + overshoot * (t - 1) ** 2


def stagger(t: float, index: int, delay: float = 0.06, duration: float = 0.3) -> float:
    """Progreso 0..1 del elemento `index` de una secuencia que entra en cascada."""
    return ease_out_cubic((t - index * delay) / duration)
