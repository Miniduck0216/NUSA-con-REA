"""Animación con muelles: movimiento continuo que se adapta si el destino cambia a mitad.

Un muelle con amortiguación algo por debajo de la crítica rebota apenas al llegar:
se siente vivo sin parecer de goma. Independiente de los FPS.
"""

from __future__ import annotations

import math


class Spring:
    def __init__(self, value: float = 0.0, stiffness: float = 260.0, damping_ratio: float = 0.82) -> None:
        self.value = value
        self.target = value
        self.velocity = 0.0
        self.k = stiffness
        self.c = 2 * damping_ratio * math.sqrt(stiffness)

    def set(self, target: float) -> None:
        self.target = target

    def snap(self, value: float) -> None:
        self.value = self.target = value
        self.velocity = 0.0

    @property
    def settled(self) -> bool:
        return abs(self.target - self.value) < 1e-3 and abs(self.velocity) < 1e-2

    def step(self, dt: float) -> float:
        dt = max(0.0, min(dt, 0.05))  # una pausa larga no debe lanzar el muelle
        n = max(1, int(dt / 0.004) + 1)
        h = dt / n
        for _ in range(n):
            a = self.k * (self.target - self.value) - self.c * self.velocity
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
