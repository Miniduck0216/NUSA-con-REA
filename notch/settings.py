"""Ajustes del notch: valores por defecto, límites, carga y guardado en JSON.

Sin niveles de pago: todas las opciones están disponibles.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

SIZES = ["auto", "100", "115", "130", "150"]
RING_MODES = ["auto", "water", "todo", "off"]
STYLES = ["classic", "floating"]
OPEN_ON = ["hover", "click"]
ANIMATION = ["normal", "fast"]
SNOOZE = [5, 10, 15]
WEEK_START = ["sunday", "monday"]
CAL_VIEW = ["month", "week"]
WATER_GOALS = [1500, 2000, 2500, 3000]
PRAYERS = ["Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya"]


def _shifts() -> dict[str, int]:
    return {p: 0 for p in PRAYERS}


@dataclass
class Settings:
    # General
    start_with_windows: bool = False
    size: str = "auto"
    minimal_notch: bool = False
    mascot: bool = True
    sounds: bool = True
    hide_fullscreen: bool = True
    auto_hide: bool = True  # oculto hasta llevar el ratón al borde superior
    # Anillo
    ring_mode: str = "auto"
    # Pantalla
    display_index: int = 0
    # Apariencia
    style: str = "classic"
    glass: bool = False
    glass_tint: int = 40
    open_on: str = "hover"
    page_icons: bool = True
    animation: str = "normal"
    # Música
    show_lyrics: bool = True
    # Avisos
    notif_show: bool = True
    notif_preview: bool = False
    today_page: bool = False
    # Tareas
    todo_remind_start: bool = True
    todo_remind_end: bool = True
    snooze_min: int = 10
    # Calendario
    week_start: str = "sunday"
    calendar_view: str = "month"
    # Pomodoro (minutos)
    pomo_focus: int = 25
    pomo_short: int = 5
    pomo_long: int = 15
    # Agua
    water_on: bool = True
    water_goal_ml: int = 1500
    bottle_ml: int = 500
    active_from: int = 8 * 60  # minutos desde medianoche
    active_until: int = 17 * 60
    # Oración
    prayer_page: bool = False
    prayer_city: str = "Jakarta"
    prayer_at_time: bool = True
    prayer_before10: bool = False
    prayer_sound: bool = False
    prayer_pause_media: bool = False
    # Música: pausar al quitarse los auriculares (como en el móvil)
    pause_on_headphones: bool = True
    prayer_shift: dict = field(default_factory=_shifts)
    # Estante y portapapeles
    shelf_empty_on_start: bool = True
    clipboard_on: bool = False
    clipboard_max: int = 20
    clipboard_remember: bool = False
    # HUD y popups
    hud_volume: bool = True
    take_volume_keys: bool = True
    hide_windows_osd: bool = True  # ocultar el aviso de brillo de Windows (experimental)
    hide_asus_osd: bool = True  # ocultar el aviso de ASUS (AsusOSD: Bloq Num, Bloq Mayús, brillo…)  # el notch atiende las teclas de volumen: no sale el aviso de Windows
    hud_brightness: bool = True
    hud_caps: bool = True
    hud_numlock: bool = True
    hud_language: bool = True
    pop_battery: bool = True
    pop_wifi: bool = True
    pop_bluetooth: bool = True

    # ------------------------------------------------------------ límites

    def clamp(self) -> "Settings":
        def pick(value, allowed, default):
            return value if value in allowed else default

        d = Settings()
        self.size = pick(self.size, SIZES, d.size)
        self.ring_mode = pick(self.ring_mode, RING_MODES, d.ring_mode)
        self.style = pick(self.style, STYLES, d.style)
        self.open_on = pick(self.open_on, OPEN_ON, d.open_on)
        self.animation = pick(self.animation, ANIMATION, d.animation)
        self.snooze_min = pick(self.snooze_min, SNOOZE, d.snooze_min)
        self.week_start = pick(self.week_start, WEEK_START, d.week_start)
        self.calendar_view = pick(self.calendar_view, CAL_VIEW, d.calendar_view)
        self.water_goal_ml = pick(self.water_goal_ml, WATER_GOALS, d.water_goal_ml)
        self.display_index = max(0, int(self.display_index))
        self.glass_tint = min(100, max(0, int(self.glass_tint)))
        self.pomo_focus = min(120, max(1, int(self.pomo_focus)))
        self.pomo_short = min(60, max(1, int(self.pomo_short)))
        self.pomo_long = min(90, max(1, int(self.pomo_long)))
        self.bottle_ml = min(1000, max(100, int(self.bottle_ml)))
        self.active_from = min(23 * 60 + 30, max(0, int(self.active_from)))
        self.active_until = min(24 * 60, max(self.active_from + 30, int(self.active_until)))
        self.clipboard_max = min(50, max(1, int(self.clipboard_max)))
        shifts = _shifts()
        for p in PRAYERS:
            try:
                shifts[p] = min(30, max(-30, int(self.prayer_shift.get(p, 0))))
            except (TypeError, ValueError, AttributeError):
                pass
        self.prayer_shift = shifts
        return self

    def scale(self) -> float:
        """Factor de tamaño del notch. Decisión: "auto" = 100 %; Qt ya aplica el escalado de Windows."""
        return 1.0 if self.size == "auto" else int(self.size) / 100

    # ------------------------------------------------------------ disco

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Settings":
        """Lee el JSON. Ignora claves desconocidas y corrige valores fuera de rango.

        Un archivo dañado no impide arrancar: se usan los valores por defecto.
        """
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        known = {f.name for f in fields(cls)}
        s = cls()
        for k, v in raw.items() if isinstance(raw, dict) else []:
            if k in known and (type(v) is type(getattr(s, k)) or isinstance(getattr(s, k), dict)):
                setattr(s, k, v)
        return s.clamp()


def minutes_to_hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"
