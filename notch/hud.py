"""HUD y popups: detección de cambios y contenido. Lógica pura.

- HUD compacto (una línea): Bloq Mayús, volumen, brillo, idioma.
- Tarjeta (dos líneas, icono en círculo, indicador a la derecha): batería, Wi-Fi, Bluetooth.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .battery import Battery
from .idle import ring_color

HUD_SECONDS = 1.6
CARD_SECONDS = 3.2


@dataclass(frozen=True)
class Hud:
    icon: str
    label: str
    value: str = ""
    level: float | None = None  # 0..1: barra (HUD) o anillo/barras (tarjeta)
    sub: str = ""
    card: bool = False
    accent: str = "#ffffff"
    right: str = "text"  # "text" | "bars" | "ring" | "icon:<nombre>" | "icon-dim:<nombre>"

    @property
    def seconds(self) -> float:
        return CARD_SECONDS if self.card else HUD_SECONDS


class ChangeDetector:
    """Devuelve (anterior, nuevo) cuando el valor cambia. La primera lectura no cuenta como cambio,
    para no mostrar un HUD al arrancar."""

    _UNSET = object()

    def __init__(self) -> None:
        self._last = self._UNSET

    def update(self, value):
        if value is None:
            return None
        if self._last is self._UNSET:
            self._last = value
            return None
        if value != self._last:
            old, self._last = self._last, value
            return old, value
        return None


# ---------------------------------------------------------------- HUD compacto

def caps_hud(on: bool) -> Hud:
    return Hud("caps", "Bloq Mayús", "Activado" if on else "Desactivado",
               accent="#ffd60a" if on else "#ffffff")


def numlock_hud(on: bool) -> Hud:
    return Hud("numpad", "Bloq Num", "Activado" if on else "Desactivado",
               accent="#64d2ff" if on else "#ffffff")


def volume_hud(level: int, muted: bool) -> Hud:
    if muted:
        return Hud("mute", "Volumen", "Silencio", 0.0)
    return Hud("volume", "Volumen", f"{level}%", level / 100)


def brightness_hud(level: int) -> Hud:
    return Hud("sun", "Brillo", f"{level}%", level / 100, accent="#ffd60a")


def language_hud(locale_name: str) -> Hud:
    return Hud("keyboard", "Idioma", locale_name)


# ---------------------------------------------------------------- tarjetas

def battery_popup(old: Battery | None, new: Battery) -> Hud | None:
    """Tarjeta al enchufar/desenchufar o al cruzar 20 % y 10 % descargando."""
    if old is None:
        return None
    pct = f"{new.percent}%"
    color = ring_color(new.percent, new.charging)
    if new.charging and not old.charging:
        return Hud("bolt", "Cargando", pct, new.percent / 100, "Cargador conectado", True, color, "text")
    if old.charging and not new.charging:
        return Hud("battery", "Cargador desconectado", pct, new.percent / 100,
                   f"Queda {new.percent} %", True, color, "text")
    for limit in (20, 10):
        if not new.charging and old.percent > limit >= new.percent:
            return Hud("battery-low", "Batería baja", pct, new.percent / 100,
                       "Conecta el cargador", True, color, "text")
    return None


def wifi_popup(online: bool, ssid: str | None, signal: int | None) -> Hud:
    if not online:
        return Hud("wifi-off", ssid or "Wi-Fi", sub="Desconectado", card=True, accent="#8e8e93",
                   right="icon-dim:wifi")
    level = None if signal is None else signal / 100
    return Hud("wifi", ssid or "Red", sub="Conectado", level=level, card=True, accent="#5ac8fa",
               right="bars" if level is not None else "icon:wifi")


_AUDIO_HINT = re.compile(r"buds|pods|head|auricular|airpods|speaker|altavoz|parlante|sound|audio|wh-|wf-", re.I)


_HEADPHONE_HINT = re.compile(r"buds|pods|head|auricular|airpods|earphone|cascos|hands-free|manos libres|wh-|wf-",
                             re.I)


def is_headphones(name: str | None) -> bool:
    """¿Parecen auriculares? (no altavoces). Decide si quitarlos debe pausar la música."""
    return bool(name) and bool(_HEADPHONE_HINT.search(name))


def should_pause_on_output_change(old: str | None, new: str | None, bt_names: set[str] | None = None) -> bool:
    """La salida de audio pasa de unos auriculares (o un dispositivo Bluetooth) a otra cosa:
    como en el móvil, la música no debe seguir sonando por los altavoces."""
    if not old or old == new:
        return False
    was_bt = any(n and n.lower() in old.lower() for n in (bt_names or ()))
    return (is_headphones(old) or was_bt) and not is_headphones(new)


def bluetooth_popup(name: str, connected: bool, battery: int | None = None) -> Hud:
    """Tarjeta de dispositivo Bluetooth. Decisión: icono de auriculares si el nombre lo sugiere.
    Si Windows publica la batería del dispositivo, anillo alrededor del icono y "Conectado · 70 %"."""
    right = "headphones" if _AUDIO_HINT.search(name) else "bluetooth"
    sub = "Conectado" if connected else "Desconectado"
    level = None
    if connected and battery is not None:
        sub += f" · {battery}%"
        level = battery / 100
    return Hud("bluetooth", name, sub=sub, level=level, card=True,
               accent="#5ac8fa" if connected else "#8e8e93",
               right=("icon:" if connected else "icon-dim:") + right)


def audio_device_popup(name: str) -> Hud:
    """Respaldo si no hay acceso a Bluetooth: cambio del dispositivo de audio por defecto."""
    return Hud("headphones", name, sub="Salida de audio", card=True, accent="#0a84ff", right="icon:volume")


def bluetooth_changes(old: set[str], new: set[str]) -> list[tuple[str, bool]]:
    """[(nombre, conectado)] ordenado: primero desconexiones y luego conexiones."""
    return [(n, False) for n in sorted(old - new)] + [(n, True) for n in sorted(new - old)]


# ---------------------------------------------------------------- anillo

def ring_value(
    mode: str,
    battery: Battery | None,
    water_fraction: float,
    todo_progress: tuple[int, int],
) -> tuple[float, str] | None:
    """(fracción 0..1, color) del anillo junto al reloj, o None si no hay anillo.

    Decisión: en modo auto sin batería (PC de escritorio) no hay anillo.
    """
    if mode == "off":
        return None
    if mode == "water":
        return water_fraction, "#0a84ff"
    if mode == "todo":
        done, total = todo_progress
        return (done / total if total else 0.0), "#30d158"
    if battery is None:
        return None
    return battery.percent / 100, ring_color(battery.percent, battery.charging)
