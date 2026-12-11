"""Ajustes del notch: valores por defecto, límites, carga y guardado en JSON.

Sin niveles de pago: todas las opciones están disponibles.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from . import secret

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
PRAYER_METHODS = ["auto", "kemenag", "mwl", "isna", "egypt", "umm_al_qura", "karachi", "singapore", "jakim",
                  "turkey", "gulf", "kuwait", "qatar", "dubai", "france", "russia", "morocco"]
TRANSLATE_TARGETS = ["auto", "es", "en", "fr", "de", "it", "pt", "id", "ja", "ko", "zh", "ar", "ru"]
REMIND_MIN = [0, 5, 10, 15, 30, 60]
# Ajustes secretos: en el JSON van cifrados (DPAPI); en memoria, en claro.
SECRET_KEYS = ("gemini_key", "calendar_url")
# Páginas del panel abierto, en el orden de siempre. "widgets" es nueva: va al final.
PAGE_KEYS = ["music", "focus", "water", "shelf", "todo", "today", "prayer", "widgets"]
# Páginas con su propio interruptor (de antes de poder ocultar cualquiera): se mantienen a la par
# con `hidden_pages`.
PAGE_TOGGLES = {"today": "today_page", "prayer": "prayer_page", "widgets": "widgets_page"}


def _shifts() -> dict[str, int]:
    return {p: 0 for p in PRAYERS}


def _hidden_default() -> list[str]:
    return ["today", "prayer"]  # igual que antes: Hoy y Oración apagadas de fábrica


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
    show_clock: bool = True  # hora en la cabecera del panel abierto
    show_date: bool = True  # fecha en la cabecera del panel abierto
    # Páginas: orden y cuáles no se muestran (claves de PAGE_KEYS)
    page_order: list = field(default_factory=lambda: list(PAGE_KEYS))
    hidden_pages: list = field(default_factory=_hidden_default)
    # Widgets y clima
    widgets_page: bool = True
    weather_on: bool = True
    weather_city: str = "auto"  # "auto" (ubicación de Windows), nombre de ciudad o "custom"
    weather_lat: float = 0.0
    weather_lon: float = 0.0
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
    prayer_use_location: bool = False  # ubicación de Windows (o coordenadas propias) en vez de la ciudad
    prayer_method: str = "auto"  # "auto" = según el país
    # Pregunta (Gemini)
    gemini_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_vertex: bool = False  # clave de Google Cloud (Vertex AI exprés)
    gemini_endpoint: str = ""  # "aistudio" | "vertex": el que funcionó al validar la clave
    ask_hotkey: bool = True  # Ctrl+Alt+Q
    translate_target: str = "auto"
    # OCR
    ocr_hotkey: bool = True  # Ctrl+Alt+T
    # Calendario por URL iCal
    calendar_url: str = ""
    calendar_remind_min: int = 10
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
        self.prayer_method = pick(self.prayer_method, PRAYER_METHODS, d.prayer_method)
        self.translate_target = pick(self.translate_target, TRANSLATE_TARGETS, d.translate_target)
        self.calendar_remind_min = pick(self.calendar_remind_min, REMIND_MIN, d.calendar_remind_min)
        self.gemini_endpoint = pick(self.gemini_endpoint, ["", "aistudio", "vertex"], "")
        self.gemini_key = self.gemini_key.strip()
        self.calendar_url = self.calendar_url.strip()
        if not self.gemini_model.strip():
            self.gemini_model = d.gemini_model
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
        self.weather_lat = round(min(90.0, max(-90.0, float(self.weather_lat))), 2)
        self.weather_lon = round(min(180.0, max(-180.0, float(self.weather_lon))), 2)
        if not isinstance(self.weather_city, str) or not self.weather_city:
            self.weather_city = d.weather_city
        order = [k for i, k in enumerate(self.page_order) if k in PAGE_KEYS and k not in self.page_order[:i]]
        self.page_order = order + [k for k in PAGE_KEYS if k not in order]  # páginas nuevas, al final
        self.hidden_pages = [k for k in PAGE_KEYS if k in self.hidden_pages]
        return self

    # ------------------------------------------------------------ páginas

    def page_visible(self, key: str) -> bool:
        return key not in self.hidden_pages

    def set_page_visible(self, key: str, visible: bool) -> None:
        """Muestra u oculta una página; si tiene interruptor propio, también lo cambia."""
        hidden = [k for k in self.hidden_pages if k != key]
        if not visible:
            hidden.append(key)
        self.hidden_pages = [k for k in PAGE_KEYS if k in hidden]
        if key in PAGE_TOGGLES:
            setattr(self, PAGE_TOGGLES[key], visible)

    def sync_pages(self, changed: str) -> None:
        """Mantiene a la par los interruptores de página (today_page…) y `hidden_pages`.
        Manda lo que se acaba de cambiar."""
        if changed in PAGE_TOGGLES.values():
            key = next(k for k, v in PAGE_TOGGLES.items() if v == changed)
            self.set_page_visible(key, bool(getattr(self, changed)))
        else:
            for key, attr in PAGE_TOGGLES.items():
                setattr(self, attr, key not in self.hidden_pages)

    def scale(self) -> float:
        """Factor de tamaño del notch. Decisión: "auto" = 100 %; Qt ya aplica el escalado de Windows."""
        return 1.0 if self.size == "auto" else int(self.size) / 100

    # ------------------------------------------------------------ disco

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        for k in SECRET_KEYS:
            data[k] = secret.protect(data[k])
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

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
        raw = raw if isinstance(raw, dict) else {}
        for k, v in raw.items():
            if k not in known:
                continue
            if k in SECRET_KEYS:
                v = secret.unprotect(v)
            cur = getattr(s, k)
            if isinstance(cur, float) and type(v) is int:  # 0 en el JSON es un float válido
                v = float(v)
            if type(v) is type(cur) or (isinstance(cur, dict) and isinstance(v, dict)):
                setattr(s, k, v)
        if "hidden_pages" in raw:
            s.clamp()
            s.sync_pages("hidden_pages")  # manda la lista: los interruptores la siguen
        else:
            # Ajustes de antes de poder ocultar páginas: se ocultan las que tenían su interruptor
            # apagado (p. ej. Oración con prayer_page en False); el resto se ve como siempre.
            s.hidden_pages = [k for k, attr in PAGE_TOGGLES.items() if not getattr(s, attr)]
        return s.clamp()


def minutes_to_hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"
