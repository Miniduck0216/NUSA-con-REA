"""Estado del notch: píldora cerrada o panel expandido.

Lógica pura, sin Qt. Decide cuándo abrir o cerrar a partir de
eventos de puntero, con retardos para que no parpadee.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Mode(Enum):
    PILL = "pill"
    EXPANDED = "expanded"


@dataclass
class HoverState:
    """Convierte "puntero dentro/fuera" en un modo estable.

    Decisión de diseño: abrir tras 150 ms y cerrar tras 400 ms.
    Abrir rápido se siente vivo; cerrar con retardo evita que el
    panel se cierre si el puntero pasa por un borde.
    """

    open_delay: float = 0.15
    close_delay: float = 0.40
    mode: Mode = Mode.PILL
    _target: Mode | None = None
    _since: float | None = None

    def pointer(self, inside: bool, now: float) -> Mode:
        target = Mode.EXPANDED if inside else Mode.PILL
        if target is self.mode:
            self._target = None
            self._since = None
            return self.mode
        if target is not self._target:
            self._target = target
            self._since = now
        delay = self.open_delay if target is Mode.EXPANDED else self.close_delay
        since = now if self._since is None else self._since
        if now - since >= delay:
            self.mode = target
            self._target = None
            self._since = None
        return self.mode
