"""Temporizadores: sesión de enfoque (Pomodoro) y recordatorio de agua.

Lógica pura. El tiempo se pasa como argumento (`now`, en segundos)
para poder probarla sin esperar.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


WORK = "work"
SHORT_BREAK = "short_break"
LONG_BREAK = "long_break"
IDLE = "idle"


@dataclass
class Pomodoro:
    work_s: int = 25 * 60
    short_break_s: int = 5 * 60
    long_break_s: int = 15 * 60
    long_every: int = 4

    phase: str = IDLE
    completed_work: int = 0
    _started_at: float | None = None
    _paused_left: float | None = None

    def _duration(self, phase: str) -> int:
        return {
            WORK: self.work_s,
            SHORT_BREAK: self.short_break_s,
            LONG_BREAK: self.long_break_s,
        }[phase]

    def start(self, now: float) -> None:
        self.start_phase(WORK, now)

    def start_phase(self, phase: str, now: float) -> None:
        """Empieza directamente una fase (trabajo o descanso), desde cero."""
        self.phase = phase
        self._started_at = now
        self._paused_left = None

    @property
    def paused(self) -> bool:
        return self._paused_left is not None

    def duration(self) -> int:
        return 0 if self.phase == IDLE else self._duration(self.phase)

    def progress(self, now: float) -> float:
        """Fracción transcurrida de la fase actual, 0..1."""
        d = self.duration()
        return 0.0 if not d else 1 - self.remaining(now) / d

    def stop(self) -> None:
        self.phase = IDLE
        self._started_at = None
        self._paused_left = None

    def pause(self, now: float) -> None:
        if self.phase != IDLE and self._paused_left is None:
            self._paused_left = self.remaining(now)

    def resume(self, now: float) -> None:
        if self._paused_left is not None:
            self._started_at = now - (self._duration(self.phase) - self._paused_left)
            self._paused_left = None

    def remaining(self, now: float) -> float:
        if self.phase == IDLE:
            return 0.0
        if self._paused_left is not None:
            return self._paused_left
        started = now if self._started_at is None else self._started_at
        elapsed = now - started
        return max(0.0, self._duration(self.phase) - elapsed)

    def tick(self, now: float) -> str | None:
        """Avanza de fase si el tiempo acabó. Devuelve la fase nueva o None.

        Decisión: la fase nueva queda en pausa, lista para empezar. Antes empezaba sola y parecía
        que el temporizador "no se detenía, solo volvía a contar".
        """
        if self.phase == IDLE or self._paused_left is not None:
            return None
        if self.remaining(now) > 0:
            return None
        if self.phase == WORK:
            self.completed_work += 1
            next_phase = (
                LONG_BREAK if self.completed_work % self.long_every == 0 else SHORT_BREAK
            )
        else:
            next_phase = WORK
        self.phase = next_phase
        self._started_at = now
        self._paused_left = float(self._duration(next_phase))
        return next_phase


@dataclass
class WaterPlan:
    """Plan de agua: meta diaria repartida en botellas a lo largo de las horas activas.

    Decisión: los avisos se reparten a partes iguales; el último cae en la hora final.
    Solo avisa si vas por detrás del plan, y una vez por tramo.
    """

    goal_ml: int = 1500
    bottle_ml: int = 500
    active_from: int = 8 * 60
    active_until: int = 17 * 60
    enabled: bool = True
    drank_ml: int = 0
    _day: int | None = None
    _notified_slot: int = 0

    def bottles(self) -> int:
        return max(1, math.ceil(self.goal_ml / self.bottle_ml))

    def schedule(self) -> list[int]:
        """Minutos del día en que toca beber."""
        span = self.active_until - self.active_from
        n = self.bottles()
        return [self.active_from + round(span * k / n) for k in range(1, n + 1)]

    def _roll(self, day: int) -> None:
        if self._day != day:
            self._day = day
            self.drank_ml = 0
            self._notified_slot = 0

    def due(self, minute_of_day: int, day: int) -> bool:
        self._roll(day)
        if not self.enabled:
            return False
        passed = sum(1 for t in self.schedule() if t <= minute_of_day)
        behind = self.drank_ml // self.bottle_ml < passed
        if passed > self._notified_slot and behind:
            self._notified_slot = passed
            return True
        return False

    def drink(self, day: int) -> None:
        self._roll(day)
        self.drank_ml += self.bottle_ml

    def reset(self, day: int) -> None:
        self._roll(day)
        self.drank_ml = 0

    def fraction(self) -> float:
        return min(1.0, self.drank_ml / self.goal_ml)
