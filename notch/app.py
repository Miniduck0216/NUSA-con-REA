"""Ventana del notch. Todo se pinta a mano sobre una ventana fija y transparente:
la forma del notch crece, encoge y cambia de tamaño con muelles (sin redimensionar la ventana),
y los píxeles transparentes dejan pasar el ratón a lo que hay debajo.
"""

from __future__ import annotations

import math
import os
import queue
import threading
from collections import deque
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QMimeData, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QDrag,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtCore import QFileInfo, QSize
from PySide6.QtGui import QImageReader
from PySide6.QtWidgets import (
    QApplication,
    QFileIconProvider,
    QGraphicsOpacityEffect,
    QLineEdit,
    QMenu,
    QSystemTrayIcon,
    QWidget,
)

from . import ask_view, calc, gemini, ics, prayer, system
from . import weather as wx
from .ask import AskSession
from .anim import Spring, approach, clamp01, ease_out_back, ease_out_cubic, lerp, stagger
from .battery import Battery, read_battery
from .data import (
    IMAGE_SUFFIXES,
    ClipboardHistory,
    Notification,
    NotificationFeed,
    Shelf,
    TodoList,
    current_lyric_index,
    is_sensitive_clipboard,
    parse_task_input,
    parse_time_range,
)
from .hud import (
    ChangeDetector,
    Hud,
    audio_device_popup,
    battery_popup,
    bluetooth_changes,
    bluetooth_popup,
    brightness_hud,
    caps_hud,
    is_headphones,
    language_hud,
    numlock_hud,
    ring_value,
    should_pause_on_output_change,
    volume_hud,
    wifi_popup,
)
from .icons import HAND_WRIST
from .idle import eyes_at, is_idle, read_idle_seconds
from .keyhook import KeyHook
from .osdhook import ShowWatcher, should_hide
from .lyrics import LyricsService
from .pages import CLIP_CARD_GAP, CLIP_CARD_W, DAYS_ES, MONTHS_ES, PAGES, WIDGETS_VISIBLE, shelf_max_scroll, shelf_strip
from .pages import _paint_art as paint_art
from .settings import Settings
from .state import HoverState, Mode
from .winnotif import NotificationTracker
from .timers import IDLE, SHORT_BREAK, WORK, Pomodoro, WaterPlan
from .ui import Ui, color, font, logo_image, notch_path, text_width
from .appicon import accent_from_pixels, fallback_color

PANEL_W, PANEL_H = 560, 204  # más compacto (antes 600×226: se veía demasiado grande)
# El panel abierto se dibuja al 80 % (2/3 quedaba demasiado justo para la letra); la píldora no cambia.
PANEL_SCALE = 0.8
OPEN_SWITCH = 0.38  # apertura a la que se pasa de la escala de la píldora a la del panel
# Dentro del panel pequeño, letra e iconos más grandes que el resto (si no, quedaban diminutos).
PANEL_TEXT = 1.3
PANEL_ICON = 1.3
PILL_SIZES = {
    "status": (240, 34), "minimal": (130, 28), "hud": (340, 36), "card": (440, 74),
    "toast": (340, 36), "notif": (420, 68), "focus": (240, 34), "music": (300, 34), "music-lyric": (440, 34), "eyes": (210, 46), "wave": (210, 46),
}
EAR = 10
TOAST_SECONDS = 5.0
EVENT_COLOR = "#bf5af2"  # eventos del calendario iCal (solo lectura): morado, distinto de las tareas
OCR_ACCENT = "#30d158"
XFADE_S = 0.24  # fundido cruzado entre contenidos de la píldora
STAY_S = 3.0  # segundos que sigue visible tras quitar el ratón (auto-ocultar)
WAVE_S = 2.0  # duración del saludo de la mascota al volver al PC
WAVE_IN_S = 0.45  # la mano entra con un pequeño rebote
WAVE_OUT_S = 0.4  # y se va encogiendo y desvaneciendo
WAVE_HZ = 2.3  # vaivenes por segundo
CLIP_PINS_FILE = "clipboard_pins.json"  # fijados del portapapeles: se guardan aunque no se recuerde el historial
DEFAULT_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "mi-notch"
PHASE_NAMES = {"work": "Enfoque", "short_break": "Descanso", "long_break": "Descanso largo"}
DAYS = DAYS_ES
MONTHS = MONTHS_ES


def _smooth(t: float) -> float:
    t = clamp01(t)
    return t * t * (3 - 2 * t)


def wave_hand(elapsed: float) -> tuple[float, float, float, float]:
    """Pose de la mano del saludo a los `elapsed` segundos: (escala, opacidad, giro en grados, bajada 0..1).

    Entra subiendo desde abajo con un rebote suave, se agita desde la muñeca con un vaivén que se va
    amortiguando y al final se encoge mientras se desvanece. Al acabar la opacidad ya es 0: no salta
    ni parpadea."""
    e = max(0.0, min(WAVE_S, elapsed))
    u = clamp01(e / WAVE_IN_S)
    out = _smooth((WAVE_S - e) / WAVE_OUT_S)
    scale = ease_out_back(u, 1.25) * (0.72 + 0.28 * out)
    alpha = ease_out_cubic(e / 0.25) * out
    env = _smooth((e - 0.05) / 0.35) * math.exp(-1.15 * max(0.0, e - WAVE_IN_S))
    angle = 6 + 20 * math.sin(2 * math.pi * WAVE_HZ * (e - 0.12)) * env
    return scale, alpha, angle, 1 - ease_out_cubic(u)


class SystemProbe:
    """Acceso al sistema real. Los tests lo sustituyen por uno falso (tests/fakes.py)."""

    real = True  # sistema real: se instala el gancho de teclado (los tests usan uno falso)

    def __init__(self) -> None:
        self._audio = system.AudioReader()
        self._bright = system.BrightnessWatcher()
        self._worker = None

    caps = staticmethod(system.caps_lock_on)
    numlock = staticmethod(system.num_lock_on)
    language = staticmethod(system.input_language)
    fullscreen = staticmethod(system.fullscreen_busy)
    battery = staticmethod(read_battery)
    chime = staticmethod(system.chime)
    set_startup = staticmethod(system.set_start_with_windows)
    get_startup = staticmethod(system.get_start_with_windows)

    def audio(self):
        return self._audio.read()

    def set_mute(self, muted: bool) -> bool:
        return self._audio.set_mute(muted)

    def set_volume(self, level: int) -> bool:
        return self._audio.set_level(level)

    def brightness(self):
        return self._bright.value

    def brightness_event(self):
        """(contador de cambios, brillo). El contador sube en cada aviso de Windows."""
        return self._bright.seq, self._bright.value

    shell_windows = staticmethod(system.shell_windows)
    hide_window = staticmethod(system.hide_window)

    def hide_asus_osd(self, now: float):
        if not hasattr(self, "_asus_guard"):
            self._asus_guard = system.AsusOsdGuard()
        return self._asus_guard.check(now)

    def bt_battery(self, name: str) -> int | None:
        return self._w().bt_battery.get(name)

    def classes_under(self, points, own_hwnd):
        return system.window_classes_at(points, own_hwnd)

    def wifi_async(self, callback) -> None:
        threading.Thread(target=lambda: callback(system.wifi_info()), daemon=True).start()

    # Clima: red y ubicación de verdad (los tests usan un sistema falso sin ellas: solo caché)
    weather_fetch = staticmethod(wx.http_fetch)
    weather_locate = staticmethod(wx.windows_location)
    # Tasas de cambio, calendario iCal y Gemini: red de verdad (el sistema falso no tiene red)
    rates_fetch = staticmethod(calc.http_get)
    calendar_fetch = staticmethod(ics.http_get)
    gemini_stream = staticmethod(gemini.http_stream)
    gemini_request = staticmethod(gemini.http_request)

    @staticmethod
    def ocr_recognize(img):
        from .ocr import recognize

        return recognize(img)

    @staticmethod
    def activate_app(aumid: str, app: str) -> None:
        """Trae al frente (o abre) la app de un aviso, en un hilo: buscar ventanas cuesta un poco."""
        from .appactivate import activate

        threading.Thread(target=lambda: activate(aumid, app), name="mi-notch-abrir-app", daemon=True).start()

    def _w(self):
        if self._worker is None:
            from .media import WinRTWorker

            self._worker = WinRTWorker()
            self._worker.start()
        return self._worker

    def media(self):
        return self._w().media

    def media_command(self, name: str, arg=None) -> None:
        self._w().command(name, arg)

    def bluetooth(self):
        w = self._w()
        return w.bt_connected if w.available else None

    def windows_notifications(self):
        """(estado de acceso, lista de avisos o None)."""
        w = self._w()
        return w.notif_state.get("access", "no-package"), w.notifications


class VsyncClock(QObject):
    """Marca el ritmo de los frames con el refresco real del monitor.

    Un hilo espera en DwmFlush (vuelve cuando el compositor de Windows presenta un frame) y avisa al hilo
    de la interfaz. Solo corre mientras hay animación; en reposo duerme en un Event (0 % de CPU). Si un
    aviso aún no se ha atendido no se manda otro: los frames nunca se acumulan."""

    frame = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.pending = False
        self._on = threading.Event()
        self._quit = False
        self._thread = threading.Thread(target=self._loop, name="mi-notch-vsync", daemon=True)
        self._thread.start()

    @staticmethod
    def available() -> bool:
        if os.name != "nt" or QApplication.platformName() != "windows":
            return False
        import ctypes

        try:
            enabled = ctypes.c_int(0)
            ctypes.windll.dwmapi.DwmIsCompositionEnabled(ctypes.byref(enabled))
            return bool(enabled.value)
        except (OSError, AttributeError):
            return False

    def run(self, on: bool) -> None:
        if on and not self._on.is_set():
            self._on.set()
        elif not on and self._on.is_set():
            self._on.clear()

    def stop(self) -> None:
        self._quit = True
        self._on.set()

    def _loop(self) -> None:
        import ctypes

        flush = ctypes.windll.dwmapi.DwmFlush
        last = time.perf_counter()
        while not self._quit:
            self._on.wait()
            if self._quit:
                break
            flush()
            t = time.perf_counter()
            if t - last < 0.002:  # DWM sin componer (pantalla apagada, sesión remota): no girar en vacío
                time.sleep(0.004)
                t = time.perf_counter()
            last = t
            if not self.pending and self._on.is_set():
                self.pending = True
                self.frame.emit()


class TaskEdit(QLineEdit):
    escaped = Signal()

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self.escaped.emit()
            return
        super().keyPressEvent(e)


MENU_STYLE = (
    "QMenu { background: #1c1c1e; color: #f2f2f7; border: 1px solid #3a3a3c; border-radius: 8px; padding: 4px; }"
    " QMenu::item { padding: 5px 22px 5px 14px; border-radius: 5px; }"
    " QMenu::item:selected { background: #5e5ce6; } QMenu::item:disabled { color: #636366; }"
    " QMenu::separator { height: 1px; background: #3a3a3c; margin: 4px 8px; }")


class AskEdit(QLineEdit):
    """Campo de Pregunta: Enter envía, Esc cierra, Tab cambia de modo, ↑ recupera la última pregunta.
    Seleccionar, copiar, pegar, deshacer y rehacer son los de QLineEdit (menú contextual en español)."""

    escaped = Signal()
    tabbed = Signal()
    recall = Signal()

    def event(self, e) -> bool:  # Tab no debe mover el foco: cambia entre Pregunta y Traducir
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab):
            self.tabbed.emit()
            return True
        return super().event(e)

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self.escaped.emit()
            return
        if e.key() == Qt.Key_Up and not self.text():
            self.recall.emit()
            return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLE)
        has_sel = self.hasSelectedText()
        clip = bool(QApplication.clipboard().text())
        items = [("Deshacer", self.undo, self.isUndoAvailable()), ("Rehacer", self.redo, self.isRedoAvailable()),
                 None, ("Cortar", self.cut, has_sel), ("Copiar", self.copy, has_sel), ("Pegar", self.paste, clip),
                 ("Eliminar", self.del_, has_sel), None, ("Seleccionar todo", self.selectAll, bool(self.text()))]
        for item in items:
            if item is None:
                menu.addSeparator()
                continue
            label, fn, ok = item
            act = menu.addAction(label, fn)
            act.setEnabled(ok)
        menu.exec(e.globalPos())


class NotchWindow(QWidget):
    def __init__(
        self,
        data_dir: Path = DEFAULT_DATA_DIR,
        idle_fn=read_idle_seconds,
        probe: SystemProbe | None = None,
        tray: bool = True,
        lyrics: LyricsService | None = None,
        keyhook: bool = True,
        weather: wx.WeatherService | None = None,
    ) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)

        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.probe = probe or SystemProbe()
        self.lyrics = lyrics or LyricsService()
        self._idle_fn = idle_fn

        self.settings = Settings.load(self._path("settings.json"))
        s = self.settings
        s.start_with_windows = self.probe.get_startup()

        # modelos
        self.hover = HoverState()
        self.pomo = Pomodoro()
        self.water = WaterPlan()
        self.todo = TodoList.load(self._path("todo.json"))
        self.shelf = Shelf()
        if s.shelf_empty_on_start:
            self._path("shelf.json").unlink(missing_ok=True)
        else:
            self.shelf.load(self._path("shelf.json"))
        self.clips = ClipboardHistory(max_items=s.clipboard_max)
        self.clips.load_pins(self._path(CLIP_PINS_FILE))  # los fijados se guardan siempre
        if s.clipboard_remember:
            self.clips.load(self._path("clipboard.json"))
        self.feed = NotificationFeed(preview=s.notif_preview)
        self.prayers = prayer.PrayerReminder()
        self.battery: Battery | None = self.probe.battery()
        self.weather = weather or wx.WeatherService(
            self._path("weather.json"), getattr(self.probe, "weather_fetch", None),
            getattr(self.probe, "weather_locate", None))
        self.sky_rgb: tuple | None = None  # color del cielo que se ve (se acerca poco a poco al real)
        # Cálculo rápido (tasas de cambio), calendario iCal, Pregunta (Gemini) y OCR
        self.rates = calc.RatesService(self._path("rates.json"), getattr(self.probe, "rates_fetch", None))
        self.calendar = ics.CalendarService(self._path("calendar.json"), getattr(self.probe, "calendar_fetch", None))
        self._cal_sent: set = set()
        self.ask = AskSession(self._gemini_job)
        self.ask_open = False
        self.ask_calc: calc.CalcResult | None = None
        self.ask_copied_at: float | None = None
        self.ask_max_scroll = 0.0
        self.ask_stick_bottom = True  # mientras llega la respuesta, se sigue el final (hasta que desplaces)
        self._ask_last_q = ""
        self._ask_was_active = False
        self._ask_inactive_since: float | None = None
        self._ocr_picker = None
        self._ocr_job = None
        self._prayer_cache: dict = {}
        self._region: str | None | bool = False  # país de Windows (se lee una vez)

        self._det = {k: ChangeDetector() for k in ("caps", "num", "lang", "volume", "device", "bright", "battery", "wifi")}
        self._det["battery"].update(self.battery)
        self._bt_prev: set[str] | None = None
        self._bt_pending_battery: tuple[str, float] | None = None
        self._key_events: deque[str] = deque()
        self._caps_state = bool(self.probe.caps())
        self._caps_hooked = False
        self._num_state = bool(self.probe.numlock())
        self._bright_seq = None
        self._last_bright_t: float | None = None
        self._hidden_osd: set[int] = set()
        self._show_watcher = None
        if keyhook and getattr(self.probe, "real", False):
            self._show_watcher = ShowWatcher(lambda *a: QTimer.singleShot(0, lambda a=a: self._on_window_shown(*a)))
            self._show_watcher.install()
        self._num_hooked = False
        self._keyhook = None
        if keyhook and getattr(self.probe, "real", False):
            self._keyhook = KeyHook(
                self._on_key_event,
                lambda: self.settings.take_volume_keys and self.settings.hud_volume,
            )
            self._keyhook.install()
        self._hotkeys = None
        if keyhook and getattr(self.probe, "real", False):
            from .hotkeys import GlobalHotkeys

            self._hotkeys = GlobalHotkeys({"ask": s.ask_hotkey, "ocr": s.ocr_hotkey}, self)
            self._hotkeys.triggered.connect(self._on_hotkey)
            self._hotkeys.failed_changed.connect(self._on_hotkey_failed)
            self._hotkeys.start()
        self._notif_tracker = NotificationTracker()
        self._brands: dict[str, tuple] = {}  # logo y color por app (avisos)
        self._headphones_paused_at = -10.0
        self._notif_access_warned = False
        self._wifi_pending = None
        self._last_poll: dict[str, float] = {}

        # estado de interfaz
        self._overlay: tuple[str, object, float] | None = None
        self._mode = Mode.PILL
        self._idle = False
        self._idle_since = None
        self._click_open = False
        self._hidden_fullscreen = False
        self._dragging_in = False
        self._press: tuple[str | None, QPointF, object] | None = None
        self._wheel_acc = 0
        self._hits: list[tuple[str, QRectF]] = []
        self._hover_amt: dict[str, float] = {}
        self._hover_id: str | None = None
        self.page = 0
        self.todo_sel: int | None = None
        self.todo_scroll = 0
        self.editing_task: object = None  # None | "add" | índice
        self.lyrics_open = False
        self.shelf_view = "files"  # "files" | "clip"
        self.clip_filter = "all"  # "all" | "pinned": qué tarjetas del portapapeles se ven
        self.copied_flash: tuple[str, float] | None = None  # (texto copiado, cuándo)
        self._wave_until = 0.0
        self._last_look_x = 0.0
        self._glow_cache: tuple | None = None
        self._pos_key = None
        self._pos_est = 0.0
        self._pos_t = time.monotonic()
        self.audio_muted = False
        self.art_image: QImage | None = None
        self.art_accent = "#ff375f"
        self._art_key = None
        self._last_media = None
        self.settings_window = None
        self.force_inside: bool | None = None
        self._hold_since: float | None = None
        self._drag_poll = False
        self._overlay_t0 = 0.0
        self._cur_pill: tuple = (None, None, None)  # (clave, tipo, contenido)
        self._xfade: tuple | None = None  # (tipo anterior, contenido anterior, inicio)

        # muelles
        w0, h0 = PILL_SIZES["status"]
        self.shape_w = Spring(w0, 320, 0.78)
        self.shape_h = Spring(h0, 320, 0.80)
        self.open = Spring(0.0, 240, 0.86)
        self.page_pos = Spring(0.0, 230, 0.95)
        self.lyrics_split = Spring(0.0, 200, 0.9)
        self.lyric_scroll = Spring(-1.0, 230, 0.9)  # las letras se deslizan con un muelle ágil
        self.water_gauge = Spring(0.0, 90, 0.9)
        self.focus_ring = Spring(0.0, 120, 1.0)
        self.drag_glow = Spring(0.0, 260, 1.0)
        self.dots_bar = Spring(0.0, 260, 0.85)
        self.hud_level = Spring(0.0, 150, 0.78)  # barras y anillos de HUD/tarjetas se llenan con rebote
        # Auto-ocultar: 0 = escondido sobre el borde de la pantalla, 1 = visible. Rebote leve al emerger.
        self.reveal = Spring(0.0 if self.settings.auto_hide else 1.0, 480, 0.78)  # rápido: HUD al instante
        self.ring_fill = Spring(0.0, 110, 0.86)  # el anillo junto a la hora se llena desde 0 al aparecer
        self.shelf_scroll = Spring(0.0, 240, 0.92)  # tiras del Estante: desplazamiento suave
        self.clip_scroll = Spring(0.0, 240, 0.92)
        self.wg_scroll = Spring(0.0, 170, 1.0)  # carrusel de Widgets: muelle suave, sin rebote
        self.wg_battery = Spring(0.0, 110, 0.9)  # el anillo de la batería se llena al llegar
        self.ask_fade = Spring(0.0, 260, 1.0)  # 0 páginas … 1 Pregunta (fundido entre las dos vistas)
        self.ask_scroll = Spring(0.0, 240, 0.95)  # desplazamiento de la respuesta
        # Las formas se miden en píxeles: con 0,02 px de precisión basta (antes seguían moviéndose
        # milésimas de píxel invisibles y se repintaba a la frecuencia del monitor sin motivo).
        for sp in (self.shape_w, self.shape_h, self.shelf_scroll, self.clip_scroll, self.ask_scroll):
            sp.precision = 0.02
        self._springs = [self.shape_w, self.shape_h, self.open, self.page_pos, self.lyrics_split,
                         self.lyric_scroll, self.water_gauge, self.focus_ring, self.drag_glow, self.dots_bar,
                         self.hud_level, self.reveal, self.ring_fill, self.shelf_scroll, self.clip_scroll,
                         self.wg_scroll, self.wg_battery, self.ask_fade, self.ask_scroll]
        self._icon_cache: dict[tuple, QPixmap | None] = {}
        self._icon_provider = None
        self._stay_until = 0.0
        self._covered = False  # ¿hay una ventana de una app detrás del notch?

        self.task_edit = TaskEdit(self)
        self.task_edit.setPlaceholderText("Nueva tarea · hora al final: 10:00 o 10:00-11:00 · Esc cancela")
        self.task_edit.setStyleSheet(
            "QLineEdit { background: #2c2c2e; color: white; border: 0; border-radius: 9px;"
            " padding: 4px 10px; font-size: 13px; selection-background-color: #30d158; }")
        self.task_edit.returnPressed.connect(self._task_commit)
        self.task_edit.escaped.connect(self._task_cancel)
        self.task_edit.hide()

        self.ask_edit = AskEdit(self)
        self.ask_edit.setStyleSheet(
            "QLineEdit { background: transparent; color: white; border: 0; padding: 0;"
            " selection-background-color: #5e5ce6; selection-color: white; }")
        pal = self.ask_edit.palette()
        pal.setColor(QPalette.PlaceholderText, QColor(255, 255, 255, 105))
        self.ask_edit.setPalette(pal)
        self.ask_edit.setMaxLength(4000)
        self._ask_fx = QGraphicsOpacityEffect(self.ask_edit)
        self._ask_fx.setOpacity(0.0)
        self.ask_edit.setGraphicsEffect(self._ask_fx)
        self.ask_edit.returnPressed.connect(self._ask_submit)
        self.ask_edit.escaped.connect(self.close_ask)
        self.ask_edit.tabbed.connect(self._ask_toggle_mode)
        self.ask_edit.recall.connect(lambda: self.ask_edit.setText(self._ask_last_q))
        self.ask_edit.textChanged.connect(self._ask_text_changed)
        self.ask_edit.hide()

        self._apply_settings()
        QApplication.clipboard().dataChanged.connect(self._on_clipboard)
        self._setup_network()
        self.tray = self._build_tray() if tray and QSystemTrayIcon.isSystemTrayAvailable() else None

        self._last_frame = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)
        self._frame_due = 0.0  # siguiente frame ideal (para no ir a destiempo con el monitor)
        # Con animación, en Windows real: un frame por refresco del monitor sincronizado con él (DWM).
        self._vsync = VsyncClock(self) if getattr(self.probe, "real", False) and VsyncClock.available() else None
        if self._vsync is not None:
            self._vsync.frame.connect(self._on_vsync)

    def _path(self, name: str) -> Path:
        return self.data_dir / name

    # ------------------------------------------------------------ páginas visibles

    def pages(self):
        """Páginas que se ven, en el orden de Ajustes → Páginas. Nunca ninguna: si se ocultan todas,
        queda Música."""
        s = self.settings
        by_key = {p.key: p for p in PAGES}
        out = [by_key[k] for k in s.page_order if k in by_key and s.page_visible(k)]
        return out or [by_key["music"]]

    def go_key(self, key: str) -> bool:
        """Va a la página `key` si está visible."""
        keys = [p.key for p in self.pages()]
        if key not in keys:
            return False
        self.go_page(keys.index(key))
        return True

    def go_page(self, index: int) -> None:
        n = len(self.pages())
        if index % n != self.page:
            self.water_gauge.snap(0.0)  # la página nueva muestra su cantidad llenándose
            self.focus_ring.snap(0.0)
            self.wg_battery.snap(0.0)
        self.page = index % n
        self._cur_key = self.pages()[self.page].key  # para seguir en ella si se reordena o se oculta otra
        self.page_pos.set(float(self.page))
        if self.page == 0 and self.page_pos.value > n - 1.5:  # vuelta: de la última a la primera
            self.page_pos.snap(-1.0)
            self.page_pos.set(0.0)
        elif self.page == n - 1 and self.page_pos.value < 0.5 and n > 2:
            self.page_pos.snap(float(n))
            self.page_pos.set(float(n - 1))

    def page_key(self) -> str:
        pages = self.pages()
        return pages[min(self.page, len(pages) - 1)].key

    # ------------------------------------------------------------ widgets y clima

    def widget_cards(self) -> list[str]:
        return ["week", "battery"] + (["weather"] if self.settings.weather_on else [])

    def wg_max_scroll(self) -> float:
        return float(max(0, len(self.widget_cards()) - WIDGETS_VISIBLE))

    def scroll_widgets(self, step: int) -> bool:
        """Desplaza el carrusel una tarjeta. False si ya estaba en el borde."""
        target = max(0.0, min(self.wg_max_scroll(), round(self.wg_scroll.target) + step))
        if target == self.wg_scroll.target:
            return False
        self.wg_scroll.set(target)
        return True

    def weather_place(self):
        return wx.resolve_location(self.settings, self.weather)

    def weather_forecast(self):
        """Pronóstico guardado para el sitio elegido (o el último que haya si no se sabe el sitio)."""
        fc = self.weather.forecast
        place = self.weather_place()
        if fc is None:
            return None
        if place is None:  # aún sin ubicación de Windows: lo último guardado; sin coordenadas elegidas, nada
            return fc if self.settings.weather_city == "auto" else None
        if wx.round_coords(place[0], place[1]) != (fc.lat, fc.lon):
            return None  # es de otro sitio: mejor "cargando" que el tiempo de otra ciudad
        return fc

    def _weather_tick(self, now: float, dt: float) -> bool:
        """Pide el clima cuando toca y acerca el color del cielo al real. True si el color se mueve."""
        s = self.settings
        if not (s.weather_on and s.page_visible("widgets")):
            return False
        if self._every("weather", 20.0, now):
            if s.weather_city == "auto":
                self.weather.locate_async()
            place = self.weather_place()
            if place is not None:
                self.weather.refresh(place[0], place[1])
        if self._mode is not Mode.EXPANDED or self.page_key() != "widgets":
            return False
        target = self._sky_target()
        if target is None:
            self.sky_rgb = None
            return False
        if self.sky_rgb is None:
            self.sky_rgb = target
            return True
        cur = tuple(approach(c, t, dt, 2.2) for c, t in zip(self.sky_rgb, target))
        moving = max(abs(c - t) for c, t in zip(cur, target)) > 0.6
        self.sky_rgb = cur if moving else target
        return moving

    def _sky_target(self):
        fc = self.weather_forecast()
        wall = datetime.now()
        cur = fc.current(wall.astimezone()) if fc else None
        if cur is None:
            return None
        cond = wx.condition(cur.symbol)
        rise, set_ = wx.sun_hours(fc.lat, fc.lon, wall.date(), wx.local_tz_hours(wall))
        return wx.sky_color(wall.hour + wall.minute / 60 + wall.second / 3600, cond, rise, set_)

    # ------------------------------------------------------------ bandeja y red

    @staticmethod
    def tray_icon() -> QIcon:
        """Icono de la bandeja dibujado a cada tamaño que Windows puede pedir (16 px a 100 %, 20 a 125 %,
        24 a 150 %…). Antes era uno de 32 px que Windows reducía: se veía borroso."""
        icon = QIcon()
        for size in (16, 20, 24, 32, 40, 48, 64):
            pix = QPixmap(size, size)
            pix.fill(Qt.transparent)
            p = QPainter(pix)
            p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
            p.scale(size / 32, size / 32)
            p.setBrush(QColor("black"))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(1, 8, 30, 16), 8, 8)
            p.setBrush(QColor("white"))
            p.drawRoundedRect(QRectF(11, 12, 3, 8), 1.5, 1.5)
            p.drawRoundedRect(QRectF(18, 12, 3, 8), 1.5, 1.5)
            p.end()
            icon.addPixmap(pix)
        return icon

    def _build_tray(self) -> QSystemTrayIcon:
        tray = QSystemTrayIcon(self.tray_icon(), self)
        tray.setToolTip("mi-notch")
        menu = QMenu()
        menu.addAction("Ajustes…", self.open_settings)
        self._tray_checks = {}
        for key, label in [("start_with_windows", "Iniciar con Windows"), ("auto_hide", "Ocultar cuando no se usa"),
                           ("mascot", "Mascota"), ("minimal_notch", "Notch mínimo")]:
            act = QAction(label, menu, checkable=True)
            act.setChecked(getattr(self.settings, key))
            act.toggled.connect(lambda v, k=key: self._set_setting(k, v))
            menu.addAction(act)
            self._tray_checks[key] = act
        menu.addSeparator()
        menu.addAction("Salir", QApplication.quit)
        tray.setContextMenu(menu)
        tray.show()
        self._tray_menu = menu
        return tray

    def _setup_network(self) -> None:
        self._net = None
        try:
            from PySide6.QtNetwork import QNetworkInformation

            if QNetworkInformation.loadDefaultBackend():
                self._net = QNetworkInformation.instance()
                self._net.reachabilityChanged.connect(lambda _r: self._request_wifi())
                self._net.transportMediumChanged.connect(lambda _m: self._request_wifi())
        except Exception:
            self._net = None
        self._request_wifi(seed=True)

    def _request_wifi(self, seed: bool = False) -> None:
        def done(info):
            self._wifi_pending = (info, seed)

        self.probe.wifi_async(done)

    def _handle_wifi(self) -> None:
        if self._wifi_pending is None:
            return
        info, seed = self._wifi_pending
        self._wifi_pending = None
        if info is None:
            return
        online, ssid, signal = info
        change = self._det["wifi"].update((online, ssid))
        if change and not seed and self.settings.pop_wifi:
            self.show_hud(wifi_popup(online, ssid if online else change[0][1], signal))

    # ------------------------------------------------------------ ajustes

    def open_settings(self, section: str | None = None) -> None:
        from .settings_window import SettingsWindow

        if self.settings_window is None:
            self.settings_window = SettingsWindow(
                self.settings, self._on_setting, self._on_settings_action, self._screen_names,
                self.notif_status_text, self.weather_status_text, gemini_check=self._gemini_check,
                calendar_status=self.calendar_status_text, prayer_status=self.prayer_status_text)
        if section:
            self.settings_window.show_section(section)
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def weather_status_text(self) -> str:
        place = self.weather_place()
        if not self.settings.weather_on:
            return "Apagado"
        if place is None:
            if self.settings.weather_city == "auto":
                return "Sin ubicación de Windows: elige una ciudad o escribe coordenadas"
            return "Escribe las coordenadas"
        fc = self.weather_forecast()
        when = f" · actualizado {datetime.fromtimestamp(fc.fetched):%H:%M}" if fc else ""
        return f"{place[2]} ({place[0]:.2f}, {place[1]:.2f}){when}"

    def calendar_status_text(self) -> str:
        if not self.settings.calendar_url:
            return "Sin calendario: pega la dirección secreta en formato iCal"
        if not ics.valid_url(self.settings.calendar_url):
            return "La dirección no parece una URL (debe empezar por https://)"
        c = self.calendar
        if c.busy and not c.fetched:
            return "Descargando…"
        when = f" · actualizado {datetime.fromtimestamp(c.fetched):%H:%M}" if c.fetched else ""
        if c.error:
            return f"{c.error}{when}"
        n = len(c.events)
        return f"{n} evento{'s' if n != 1 else ''} cerca de hoy{when}" if c.fetched else "Esperando la descarga…"

    def prayer_status_text(self) -> str:
        city, method, label, country = self.prayer_setup()
        where = f"{label} ({city.lat:.2f}, {city.lng:.2f})"
        auto = " (automático)" if self.settings.prayer_method == "auto" else ""
        cn = prayer.COUNTRY_NAMES.get(country or "", country or "país desconocido")
        return f"{where} · {cn} · {method.name}{auto}"

    def _gemini_check(self, key: str, model: str, vertex: bool) -> gemini.KeyCheck:
        """Comprobación de la clave (la llama Ajustes desde un hilo aparte)."""
        request = getattr(self.probe, "gemini_request", None)
        if request is None:
            return gemini.KeyCheck(False, "Sin conexión: no pude comprobar la clave")
        return gemini.validate_key(key, model, vertex, request)

    def _screen_names(self) -> list[str]:
        out = []
        for sc in QApplication.screens():
            g = sc.geometry()
            main = " · principal" if sc is QApplication.primaryScreen() else ""
            out.append(f"{g.width()}×{g.height()}{main}")
        return out

    def _set_setting(self, key: str, value) -> None:
        setattr(self.settings, key, value)
        self.settings.clamp()
        self._on_setting(key)

    def _on_setting(self, key: str) -> None:
        s = self.settings
        if key == "start_with_windows":
            if not self.probe.set_startup(s.start_with_windows):
                s.start_with_windows = not s.start_with_windows
                self.show_toast("No pude cambiar el inicio con Windows")
        if key == "clipboard_remember" and not s.clipboard_remember:
            self._path("clipboard.json").unlink(missing_ok=True)
        if key == "clipboard_on" and not s.clipboard_on:
            self._clip_clear()
        if key == "shelf_empty_on_start" and not s.shelf_empty_on_start:
            self.shelf.save(self._path("shelf.json"))
        if key == "show_lyrics" and not s.show_lyrics:
            self.lyrics_open = False
        current = getattr(self, "_cur_key", None)  # la de antes del cambio (los ajustes ya cambiaron)
        if key in ("hidden_pages", "page_order", "today_page", "prayer_page", "widgets_page"):
            s.sync_pages(key)
        if key == "weather_on":
            self.wg_scroll.set(min(self.wg_scroll.target, self.wg_max_scroll()))
        if key in ("ask_hotkey", "ocr_hotkey") and self._hotkeys is not None:
            name = key.split("_")[0]
            if not getattr(s, key) and self._keyhook is not None:
                self._keyhook.combos.discard(name)
            self._hotkeys.set_enabled(name, bool(getattr(s, key)))
        if key == "calendar_url":
            self._cal_sent.clear()
            self.calendar.refresh_now(s.calendar_url)
        if key.startswith(("prayer_", "weather_")):
            self._prayer_cache.clear()
        s.save(self._path("settings.json"))
        if getattr(self, "_tray_checks", None) and key in self._tray_checks:
            act = self._tray_checks[key]
            act.blockSignals(True)
            act.setChecked(getattr(s, key))
            act.blockSignals(False)
        keys = [p.key for p in self.pages()]
        if current in keys:  # al reordenar u ocultar otras, se sigue en la misma página
            self.page = keys.index(current)
        self._apply_settings()

    def _on_settings_action(self, name: str) -> None:
        if name == "water_reset":
            self.water.reset(datetime.now().toordinal())
        elif name == "notif_permission":
            QDesktopServices.openUrl(QUrl("ms-settings:privacy-notifications"))
        elif name == "location_permission":
            QDesktopServices.openUrl(QUrl("ms-settings:privacy-location"))
        elif name == "calendar_refresh":
            self.calendar.refresh_now(self.settings.calendar_url)
        elif name == "ocr_languages":
            QDesktopServices.openUrl(QUrl("ms-settings:regionlanguage"))

    def _apply_settings(self) -> None:
        s = self.settings
        self.pomo.work_s, self.pomo.short_break_s, self.pomo.long_break_s = (
            s.pomo_focus * 60, s.pomo_short * 60, s.pomo_long * 60)
        self.water.goal_ml, self.water.bottle_ml = s.water_goal_ml, s.bottle_ml
        self.water.active_from, self.water.active_until = s.active_from, s.active_until
        self.water.enabled = s.water_on
        self.clips.set_max(s.clipboard_max)
        self.feed.preview = s.notif_preview
        fast = s.animation == "fast"
        self.hover.open_delay, self.hover.close_delay = (0.05, 0.22) if fast else (0.12, 0.4)
        stiff = 1.6 if fast else 1.0
        self.shape_w.k = self.shape_h.k = 320 * stiff
        self.open.k = 240 * stiff
        self.page = min(self.page, len(self.pages()) - 1)
        self._cur_key = self.pages()[self.page].key
        self.page_pos.snap(float(self.page))
        self._place_window()
        self.update()

    # ------------------------------------------------------------ geometría

    def k(self) -> float:
        """Escala de lo que se ve ahora: con el panel abierto (o abriéndose) es PANEL_SCALE más pequeña.
        El cambio ocurre a media apertura (OPEN_SWITCH): ahí la píldora ya es transparente y el panel
        aún no se ve, así que no hay salto visible."""
        base = self.settings.scale()
        return base * PANEL_SCALE if self.open.value >= OPEN_SWITCH else base

    def base_k(self) -> float:
        """Escala de la píldora (sin la reducción del panel)."""
        return self.settings.scale()

    def _screen_geometry(self):
        screens = QApplication.screens()
        idx = self.settings.display_index
        sc = screens[idx] if idx < len(screens) else QApplication.primaryScreen()
        return sc.geometry()

    def _top(self) -> float:
        return 8 * self.base_k() if self.settings.style == "floating" else 0.0

    def _place_window(self, need_w: float | None = None, need_h: float | None = None) -> None:
        """Ventana justo del tamaño de la forma (más margen para las 'orejas' y el rebote).

        Antes era fija al tamaño del panel abierto: aunque los píxeles transparentes dejan pasar el
        ratón, una ventana pequeña es más ligera de repintar y no estorba nada.
        """
        k = self.k()
        if need_w is None:
            need_w, need_h = max(self.shape_w.value, self._target_shape()[0]), max(
                self.shape_h.value, self._target_shape()[1])
        w = round(need_w + (2 * EAR + 24) * k)
        w += w % 2  # ancho par: al cambiar de tamaño la forma no se corre medio píxel (centro = x + w / 2)
        h = round(need_h + 16 * k + self._top())
        g = self._screen_geometry()
        x, y = g.center().x() - w // 2, g.top()
        if (self.x(), self.y(), self.width(), self.height()) != (x, y, w, h):
            # Tamaño y posición en una sola operación: con setFixedSize + move eran dos y, entre una y
            # otra, Windows podía mostrar un frame con la forma corrida medio ancho (un salto al abrir).
            self.setMinimumSize(0, 0)
            self.setMaximumSize(16777215, 16777215)
            self.setGeometry(x, y, w, h)
            self.setFixedSize(w, h)

    def _fit_window(self) -> None:
        """Crece al momento si la forma lo necesita; encoge solo cuando los muelles han parado."""
        tw, th = self._target_shape()
        need_w = max(self.shape_w.value, tw)
        need_h = max(self.shape_h.value, th)
        k = self.k()
        cur_w = self.width() - (2 * EAR + 24) * k
        cur_h = self.height() - 16 * k - self._top()
        growing = need_w > cur_w + 0.5 or need_h > cur_h + 0.5
        settled = self.shape_w.settled and self.shape_h.settled
        if growing or (settled and (cur_w > need_w + 1 or cur_h > need_h + 1)):
            self._place_window(need_w, need_h)

    def _set_click_through(self, on: bool) -> None:
        """Con el notch cerrado los clics pasan a lo que hay debajo (WS_EX_TRANSPARENT).
        El hover sigue funcionando porque se lee la posición del cursor, no eventos de ratón."""
        if on == getattr(self, "_click_through", None) or QApplication.platformName() != "windows":
            return
        import ctypes

        hwnd = int(self.winId())
        user32 = ctypes.windll.user32
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        style = user32.GetWindowLongPtrW(hwnd, -20)  # GWL_EXSTYLE
        style = style | 0x20 if on else style & ~0x20  # WS_EX_TRANSPARENT
        user32.SetWindowLongPtrW(hwnd, -20, ctypes.c_ssize_t(style))
        self._click_through = on

    def pill_kind(self) -> tuple[str, object]:
        """Qué muestra la píldora cerrada. Prioridad: HUD/tarjeta/aviso > enfoque > música > ojos > hora."""
        now = time.monotonic()
        if self._overlay and now < self._overlay[2]:
            kind, payload = self._overlay[0], self._overlay[1]
            if kind == "hud" and payload.card:
                return "card", payload
            return kind, payload
        if self.pomo.phase != IDLE:
            m, sec = divmod(int(self.pomo.remaining(now)), 60)
            return "focus", f"{PHASE_NAMES.get(self.pomo.phase)} {m:02d}:{sec:02d}"
        media = self.media_state()
        if media is not None and media.playing:
            return ("music-lyric" if self._pill_lyric(media) else "music"), media
        if self.settings.mascot and now < self._wave_until:
            return "wave", ""
        if self._idle and self.settings.mascot:
            return "eyes", ""
        if self.settings.minimal_notch:
            return "minimal", datetime.now().strftime("%H:%M")
        return "status", datetime.now().strftime("%H:%M")

    # compatibilidad con tests anteriores
    def _pill_content(self):
        kind, payload = self.pill_kind()
        return ("status" if kind == "minimal" else "hud" if kind == "card" else kind), payload

    def _pill_text(self) -> str:
        kind, payload = self.pill_kind()
        if kind in ("hud", "card"):
            return payload.label
        if kind.startswith("music") or kind == "notif":
            return payload.title
        return payload

    def _target_shape(self) -> tuple[float, float]:
        k = self.base_k()
        if self._mode is Mode.EXPANDED:
            if self.ask_open:
                return ask_view.ASK_W * k * PANEL_SCALE, ask_view.panel_height(self, self._ask_ui())
            return PANEL_W * k * PANEL_SCALE, PANEL_H * k * PANEL_SCALE
        kind, payload = self.pill_kind()
        w, h = PILL_SIZES.get(kind, PILL_SIZES["status"])
        fit = self._fit_width(kind, payload)
        return (fit if fit is not None else w * k), h * k

    def _fit_width(self, kind: str, payload) -> float | None:
        """Ancho ajustado al contenido para hora, enfoque y avisos: la píldora no es más grande
        de lo que muestra. Decisión: 22 px de aire a cada lado."""
        k = self.base_k()
        pad = 22 * k
        if kind in ("status", "minimal"):
            f = font((13.5 if kind == "status" else 12.5) * k, 700)
            ring = 24 * k if kind == "status" and self._ring_now() else 0
            return text_width(payload, f) + ring + 2 * pad
        if kind in ("focus", "toast"):
            f = font(13 * k, 600)
            return min(PILL_SIZES["toast"][0] * k * 1.25, max(150 * k, text_width(str(payload), f) + 2 * pad + 8 * k))
        if kind == "music":  # anillo + hora + ecualizador
            f = font(13.5 * k, 700)
            return 24 * k + text_width(datetime.now().strftime("%H:%M"), f) + 34 * k + 2 * pad + 40 * k
        return None

    def shape_rect(self) -> QRectF:
        """Forma actual. Escondida, sube por encima del borde de la pantalla (fuera de vista)."""
        sw, sh = self.shape_w.value, self.shape_h.value
        hide = (1 - self.reveal.value) * (sh + self._top() + 12 * self.k())
        return QRectF((self.width() - sw) / 2, self._top() - hide, sw, sh)

    def _in_hot_zone(self) -> bool:
        """Cursor en el borde superior de la pantalla, a la altura del notch: hace que emerja."""
        g = self._screen_geometry()
        pos = QCursor.pos()
        half = self.shape_w.value / 2 + 70 * self.k()
        return pos.y() <= g.top() + 2 and abs(pos.x() - g.center().x()) <= half

    def _apply_mode(self, mode: Mode) -> None:
        if mode is self._mode:
            return
        self._mode = mode
        if mode is Mode.PILL:
            self._click_open = False
            if self.editing_task is not None:
                self._task_cancel()
        else:
            self._refill()  # al abrir, anillos y barras se llenan desde 0
        self.open.set(1.0 if mode is Mode.EXPANDED else 0.0)

    def _refill(self) -> None:
        """Lo que representa una cantidad (anillo, agua, pomodoro) vuelve a 0 y sube hasta su valor."""
        for sp in (self.ring_fill, self.water_gauge, self.focus_ring, self.wg_battery):
            sp.snap(0.0)

    # ------------------------------------------------------------ bucle

    def _every(self, name: str, seconds: float, now: float) -> bool:
        if now - self._last_poll.get(name, -1e9) >= seconds:
            self._last_poll[name] = now
            return True
        return False

    def _tick(self) -> None:
        now = time.monotonic()
        dt = now - self._last_frame
        self._last_frame = now
        wall = datetime.now()
        s = self.settings

        local = QPointF(self.mapFromGlobal(QCursor.pos()))
        over = self.shape_rect().adjusted(-3, -3, 3, 3).contains(local)
        # Con el notch cerrado los clics lo atraviesan, así que un archivo arrastrado encima no
        # llega como evento: se detecta botón izquierdo pulsado sobre la píldora durante 0,3 s.
        held = over and self._left_button_down()
        self._hold_since = (self._hold_since or now) if held else None
        self._drag_poll = bool(self._hold_since and now - self._hold_since > 0.3)
        if self._drag_poll and self._mode is Mode.PILL:
            self.go_key("shelf")
        inside = over or self._dragging_in or self._drag_poll
        if self.editing_task is not None:
            inside = True
        if self.force_inside is not None:  # tests y capturas: puntero simulado
            inside = self.force_inside
        if s.open_on == "click" and self._mode is Mode.PILL:
            inside = inside and (self._click_open or self._drag_poll)
        # Sobre un aviso, el panel no se abre: un clic abre la app que lo envió. Mientras el ratón está
        # encima, el aviso no se va.
        ov = self._overlay
        notif_hover = (over and ov is not None and ov[0] == "notif" and now < ov[2] and self._mode is Mode.PILL
                       and not self.ask_open and not self._drag_poll)
        if notif_hover:
            inside = False
            self._overlay = (ov[0], ov[1], max(ov[2], now + 1.2))
        if self.ask_open:
            inside = True
        self._apply_mode(self.hover.pointer(inside, now))
        self._set_click_through(
            self._mode is Mode.PILL and self.open.value < 0.5 and s.open_on == "hover"
            and not self._drag_poll and self.editing_task is None and not notif_hover and not self.ask_open)

        if self._every("fullscreen", 1.0, now):
            self._check_fullscreen()
        self._timers_and_reminders(now, wall)
        self._poll_hud(now)
        self._handle_wifi()
        self._poll_media(now)

        idle_s = self._idle_fn()
        was_eyes = self._idle and self.settings.mascot
        self._idle = is_idle(idle_s)
        if self._idle and self._idle_since is None:
            self._idle_since = now
        elif not self._idle:
            if was_eyes:  # vuelves al PC: la mascota te saluda con la mano antes de irse
                self._wave_until = now + WAVE_S
            self._idle_since = None

        # hover animado
        self._hover_id = self._hit_at(local) if (inside or notif_hover) else None
        moving = False
        for key in set(self._hover_amt) | ({self._hover_id} if self._hover_id else set()):
            target = 1.0 if key == self._hover_id else 0.0
            v = approach(self._hover_amt.get(key, 0.0), target, dt, 18.0)
            if abs(v - target) < 0.01:
                v = target
            else:
                moving = True
            if v == 0.0:
                self._hover_amt.pop(key, None)
            else:
                self._hover_amt[key] = v
        self.setCursor(Qt.PointingHandCursor if self._hover_id else Qt.ArrowCursor)

        # destinos de los muelles (después de leer HUD/avisos: un HUD nuevo hace emerger en este frame)
        self._update_reveal(now, over)
        tw, th = self._target_shape()
        self.shape_w.set(tw)
        self.shape_h.set(th)
        self.drag_glow.set(1.0 if self._dragging_in else 0.0)
        bar_hover = bool(self._hover_id and (self._hover_id == "dots" or self._hover_id.startswith("bar-")))
        self.dots_bar.set(1.0 if bar_hover and s.page_icons and self._mode is Mode.EXPANDED else 0.0)
        self.lyrics_split.set(1.0 if self.lyrics_open and self.page_key() == "music" else 0.0)
        self.water_gauge.set(self.water.fraction())
        self.wg_battery.set(self.battery.percent / 100 if self.battery else 0.0)
        if self._weather_tick(now, dt):
            moving = True
        if self._ask_tick(now, dt):
            moving = True
        self._ocr_poll()
        ring = self._ring_now()
        self.ring_fill.set(ring[0] if ring else 0.0)
        # El anillo del Pomodoro muestra lo que queda; sube desde 0 hasta ahí al llegar a la página.
        self.focus_ring.set(1 - self.pomo.progress(now) if self.pomo.phase != IDLE else 1.0)
        m = self.media_state()
        lines = self.lyrics_for(m)
        if isinstance(lines, list):
            cur = self.current_lyric_index(lines, self.media_position(m, now))
            self.lyric_scroll.set(float(cur if cur is not None else -1))
        kind, payload = self.pill_kind()
        # Fundido cruzado entre contenidos de la píldora (hora → HUD → hora…), no un salto.
        pkey = self._pill_key(kind, payload)
        if pkey != self._cur_pill[0]:
            if self._cur_pill[0] is not None:
                self._xfade = (self._cur_pill[1], self._cur_pill[2], now)
            self._cur_pill = (pkey, kind, payload)
        if self._xfade and now - self._xfade[2] > XFADE_S:
            self._xfade = None
        hud = payload if kind in ("hud", "card") else None
        if hud is not None and hud.level is not None:
            self.hud_level.set(hud.level)
        for sp in self._springs:
            if not sp.settled:
                sp.step(dt)
                moving = True
        if self._xfade or (self._overlay and now - self._overlay_t0 < 1.4 and kind in ("hud", "card", "notif")):
            moving = True  # entrada del HUD/tarjeta y fundidos: a la frecuencia del monitor
        if self.copied_flash and now - self.copied_flash[1] < 1.2:
            moving = True

        self._fit_window()
        self._position_task_edit()
        self._position_ask_edit()

        # Contenido vivo, por cuánto se mueve: ojos y tarjetas (formas que se desplazan) a 60 fps;
        # ecualizador, barra de la canción y cuenta atrás (cambian poco por frame) a 30 fps.
        hidden = self.reveal.value < 0.01 and self.reveal.target == 0.0
        live_fast = not hidden and kind in ("eyes", "wave", "card", "notif") and self._mode is Mode.PILL
        page = self.page_key()
        live_slow = not hidden and (
            (kind in ("music", "music-lyric") and self._mode is Mode.PILL)
            or (self._mode is Mode.EXPANDED and (
                (self.pomo.phase != IDLE and page == "focus")
                or (page == "music" and self.media_state() is not None)
                or (page == "widgets" and self.battery is not None and self.battery.charging))))
        fc = self.weather.forecast
        key = (self._mode, pkey, self.battery, wall.minute, fc.fetched if fc else None, self.weather.error)
        if moving or live_fast or live_slow or key != getattr(self, "_last_key", None):
            self._last_key = key
            self.update()
        self._schedule_frame(now, moving or kind == "wave", live_fast, live_slow)

    def _schedule_frame(self, now: float, animating: bool, live_fast: bool, live_slow: bool) -> None:
        """Cuándo llega el siguiente frame.

        Decisión: mientras algo se mueve (muelles, fundidos, hover, saludo), un frame por refresco del
        monitor. En Windows lo marca DWM (DwmFlush, en un hilo): frames alineados con el refresco real,
        sin el desfase de un temporizador de milisegundos enteros (16 ms en un monitor de 60 Hz son
        62,5 fps: cada pocos frames uno se mostraba dos veces y la animación daba un tironcito).
        Sin DWM: temporizador preciso con plazos fraccionarios (6, 7, 7, 6… ms ≈ 6,94 ms a 144 Hz).
        En reposo 40 ms como antes, suficiente para reaccionar al ratón sin gastar CPU."""
        if animating and self._vsync is not None:
            self._vsync.run(True)
            if self._timer.interval() != 40:
                self._timer.setInterval(40)  # el temporizador queda de respaldo
            return
        if self._vsync is not None:
            self._vsync.run(False)
        if animating:
            period = 1.0 / self._refresh_hz()
            if self._frame_due < now - period or self._frame_due > now + period:
                self._frame_due = now  # tras una pausa o un tirón: se vuelve a empezar desde ahora
            while self._frame_due <= now + 0.0005:  # un tick extra (tecla, aviso) no adelanta el plazo
                self._frame_due += period
            interval = max(1, round((self._frame_due - now) * 1000))
            self._timer.start(interval)  # reinicia desde ahora: el plazo compensa lo que tardó el frame
            return
        interval = 16 if live_fast else 33 if live_slow else 40
        if interval != self._timer.interval():  # cambiarlo reinicia el temporizador de Qt: solo si cambia
            self._timer.setInterval(interval)

    def _on_vsync(self) -> None:
        """Refresco del monitor (hilo de DWM). Si un frame aún no se ha atendido, se salta: nunca se
        acumulan."""
        if self._vsync is not None:
            self._vsync.pending = False
        self._tick()

    def _update_reveal(self, now: float, over: bool) -> None:
        """Auto-ocultar. Emerge con: ratón en el borde superior, ratón encima, panel abierto,
        aviso/HUD/tarjeta, ojos (PC inactivo), letra en pantalla o arrastre de archivos.
        Tras quitar el ratón se queda STAY_S segundos y vuelve a esconderse."""
        s = self.settings
        if self._every("covered", 0.25, now):
            self._covered = self._check_covered()
        # Fijo si no hay nada detrás (escritorio) o si el auto-ocultar está apagado.
        if not s.auto_hide or not self._covered:
            if self.reveal.target == 0.0:
                self.ring_fill.snap(0.0)
            self.reveal.set(1.0)
            return
        kind, _ = self.pill_kind()
        pointer = over or self._in_hot_zone() or self._mode is Mode.EXPANDED or self._drag_poll \
            or self.editing_task is not None or self.force_inside is True or self.ask_open
        if pointer:
            self._stay_until = now + STAY_S
        show = pointer or now < self._stay_until or kind in ("hud", "card", "toast", "notif", "eyes", "wave", "music-lyric")
        target = 1.0 if show else 0.0
        if target == 1.0 and self.reveal.target == 0.0:
            self.ring_fill.snap(0.0)  # al emerger, el anillo vuelve a llenarse desde 0
        self.reveal.set(target)

    def _check_covered(self) -> bool:
        """Mira 3 puntos bajo el notch (centro y lados). Si solo hay escritorio, no está tapando nada."""
        g = self._screen_geometry()
        sc = self.screen()
        dpr = sc.devicePixelRatio() if sc is not None else 1.0
        k = self.k()
        y = g.top() + 10 * k
        xs = (g.center().x() - 80 * k, g.center().x(), g.center().x() + 80 * k)
        pts = [(round(x * dpr), round(y * dpr)) for x in xs]
        classes = self.probe.classes_under(pts, int(self.winId()))
        result = system.area_covered(classes)
        return self._covered if result is None else result

    def closeEvent(self, event) -> None:  # noqa: N802
        if getattr(self, "_vsync", None) is not None:
            self._vsync.stop()
        if getattr(self, "_hotkeys", None) is not None:
            self._hotkeys.stop()
        if getattr(self, "ask", None) is not None:
            self.ask.cancel()
        super().closeEvent(event)

    def _refresh_hz(self) -> float:
        sc = self.screen()
        hz = sc.refreshRate() if sc is not None else 60.0
        return hz if 30 <= hz <= 500 else 60.0

    @staticmethod
    def _left_button_down() -> bool:
        if os.name != "nt":
            return False
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000)

    @staticmethod
    def _pill_key(kind: str, payload):
        if kind in ("hud", "card"):
            return kind, payload.label, payload.sub
        if kind.startswith("music"):
            return kind, payload.title
        if kind == "notif":
            return kind, payload.app, payload.title, payload.body
        if kind in ("focus", "eyes", "wave"):
            return (kind,)  # la cuenta atrás cambia cada segundo: sin fundido por segundo
        return kind, str(payload)

    def _timers_and_reminders(self, now: float, wall: datetime) -> None:
        s = self.settings
        phase = self.pomo.tick(now)
        if phase and phase != IDLE:
            self._remind(f"Tiempo cumplido · {PHASE_NAMES.get(phase, phase)} listo para empezar")
        if self.water.due(wall.hour * 60 + wall.minute, wall.toordinal()):
            self._remind("Hora de beber agua")
        for task, kind in self.todo.due_reminders(wall, s.todo_remind_start, s.todo_remind_end):
            self._remind(f"{'Empieza' if kind == 'start' else 'Se acabó el tiempo'}: {task.title}")
            self._save_todo()
        if self._every("prayer", 5.0, now):
            self._check_prayers(wall)
        if self._every("calendar", 5.0, now):
            self._calendar_tick(wall)
        if self._every("battery", 0.5, now):  # llamada barata: el aviso de cargador sale en ≤0,5 s
            self.battery = self.probe.battery()
            change = self._det["battery"].update(self.battery)
            if change and s.pop_battery:
                popup = battery_popup(*change)
                if popup:
                    self.show_hud(popup)

    def _check_fullscreen(self) -> None:
        busy = bool(self.probe.fullscreen()) and self.settings.hide_fullscreen and not self.ask_open
        if busy and not self._hidden_fullscreen:
            self._hidden_fullscreen = True
            self.hide()
        elif not busy and self._hidden_fullscreen:
            self._hidden_fullscreen = False
            self.show()

    def _check_prayers(self, wall: datetime) -> None:
        s = self.settings
        if not (s.prayer_at_time or s.prayer_before10 or s.prayer_pause_media):
            return
        times = self.prayer_times(wall.date())
        for name, kind in self.prayers.check(times, wall, s.prayer_at_time or s.prayer_pause_media,
                                             s.prayer_before10):
            if kind == "now" and s.prayer_pause_media:
                m = self.media_state()
                if m is not None and m.playing:
                    self.probe.media_command("pause")
            if kind == "now" and not s.prayer_at_time:
                continue
            self.show_toast(f"{name}: {'ahora' if kind == 'now' else 'en 10 minutos'}")
            if s.prayer_sound:
                self.probe.chime()

    # ---- oración: ciudad o ubicación, y método según el país

    def _windows_region(self) -> str | None:
        if self._region is False:
            self._region = prayer.windows_region() if getattr(self.probe, "real", False) else None
        return self._region

    def prayer_setup(self) -> tuple[prayer.City, prayer.Method, str, str | None]:
        """(sitio, método, nombre que se muestra, país). Con "Usar mi ubicación": la de Windows o las
        coordenadas propias de Widgets; si no hay ninguna, la ciudad elegida."""
        s = self.settings
        city, label, country = None, "", None
        if s.prayer_use_location:
            g = self.weather.geo()
            if g is None and (s.weather_lat, s.weather_lon) != (0.0, 0.0):
                g = (s.weather_lat, s.weather_lon)
            if g is not None:
                city = prayer.City("Tu ubicación", g[0], g[1], wx.local_tz_hours())
                label = "Tu ubicación"
                country = prayer.country_at(g[0], g[1], self._windows_region())
        if city is None:
            city = prayer.city_by_name(s.prayer_city)
            label = city.name
            country = prayer.CITY_COUNTRY.get(city.name)
        method = prayer.method_for_country(country) if s.prayer_method == "auto" else prayer.method_by_key(s.prayer_method)
        return city, method, label, country

    def prayer_times(self, day) -> dict:
        """Horarios de un día (en caché: no se recalculan en cada frame)."""
        s = self.settings
        city, method, _label, _c = self.prayer_setup()
        key = (city, method.key, day, tuple(sorted(s.prayer_shift.items())))
        hit = self._prayer_cache.get(key)
        if hit is None:
            if len(self._prayer_cache) > 8:
                self._prayer_cache.clear()
            hit = self._prayer_cache[key] = prayer.prayer_times(city, day, s.prayer_shift, method)
        return hit

    def prayer_label(self) -> str:
        _city, method, label, _c = self.prayer_setup()
        return f"{label} · {prayer.METHOD_SHORT.get(method.key, method.name)}"

    def calendar_events(self) -> list:
        return self.calendar.events if self.settings.calendar_url else []

    def _calendar_tick(self, wall: datetime) -> None:
        s = self.settings
        self.calendar.tick(s.calendar_url)
        if s.prayer_use_location and self._every("prayer_geo", 20.0, time.monotonic()):
            self.weather.locate_async()
        for e in ics.due_reminders(self.calendar_events(), wall, s.calendar_remind_min, self._cal_sent):
            mins = max(1, math.ceil((e.start - wall).total_seconds() / 60 - 0.01))
            sub = f"En {mins} min" + (f" · {e.location}" if e.location else "")
            self.show_hud(Hud("calendar", e.title, f"{e.start:%H:%M}", sub=sub, card=True, accent=EVENT_COLOR))
            if s.sounds:
                self.probe.chime()

    # ---- atajos globales: Pregunta y OCR

    def _on_hotkey(self, name: str) -> None:
        if name == "ask":
            if self.ask_open and self.isActiveWindow() and self.ask_edit.hasFocus():
                self.close_ask()
            else:
                self.open_ask()
        elif name == "ocr":
            self.start_ocr()

    def _on_hotkey_failed(self, name: str) -> None:
        """Otra app ya tenía la combinación: la atiende el gancho de teclado (si está), que llega antes."""
        from .hotkeys import HOTKEYS

        if self._keyhook is not None and self._keyhook.installed:
            self._keyhook.combos.add(name)  # sin aviso: el atajo funciona igual
        else:
            self.show_toast(f"{HOTKEYS[name][2]} está ocupado por otra app")

    # ---- Pregunta

    def _ask_ui(self) -> Ui:
        """Contexto de medida del panel de Pregunta (misma escala y letra que al pintar)."""
        return Ui(None, self.base_k() * PANEL_SCALE, {}, 1.0, PANEL_TEXT, PANEL_ICON)

    def _gemini_job(self, key: str, endpoint: str, model: str, body: dict):
        stream = getattr(self.probe, "gemini_stream", None)
        request = getattr(self.probe, "gemini_request", None) or (lambda *a: (0, b""))
        if stream is None:  # sin red (sistema falso): falla como sin conexión
            def stream(*_a):
                raise gemini.GeminiError("Sin conexión: no pude llegar a Gemini. Revisa tu red.", 0, "offline")
        job = gemini.StreamJob(key, endpoint, model, body, stream, request)
        return job.start(sync=bool(getattr(self.probe, "gemini_sync", False)))

    def open_ask(self, mode: str | None = None) -> None:
        """Abre el notch en modo Pregunta con el cursor en el campo de texto."""
        self.ask.forget_if_stale()
        if mode in ("ask", "translate"):
            self.ask.mode = mode
        self.ask_open = True
        self._ask_was_active, self._ask_inactive_since = False, None
        if self.editing_task is not None:
            self._task_cancel()
        self.ask_fade.set(1.0)
        self.hover.mode = Mode.EXPANDED
        self._apply_mode(Mode.EXPANDED)
        self.reveal.set(1.0)
        self._set_click_through(False)
        self._update_ask_placeholder()
        self._ask_text_changed(self.ask_edit.text())
        if self.isHidden():
            self.show()
        self._position_ask_edit(force=True)
        self.raise_()
        self.activateWindow()
        self._bring_to_front()
        self.ask_edit.setFocus(Qt.ShortcutFocusReason)
        self.ask_edit.selectAll()
        self._tick()

    def close_ask(self) -> None:
        if not self.ask_open:
            return
        self.ask_open = False
        self.ask.cancel()
        self.ask_fade.set(0.0)
        self.ask_edit.clearFocus()
        self.ask_edit.hide()
        self.hover.mode = Mode.PILL
        self._apply_mode(Mode.PILL)
        if self._hidden_fullscreen:
            self.hide()
        self.update()

    def _bring_to_front(self) -> None:
        """Trae la ventana al frente para que el campo reciba el teclado (ver system.force_foreground)."""
        system.force_foreground(int(self.winId()))

    def _update_ask_placeholder(self) -> None:
        self.ask_edit.setPlaceholderText(
            "Texto para traducir…" if self.ask.mode == "translate" else "Pregunta lo que quieras…")

    def _ask_toggle_mode(self) -> None:
        self._ask_set_mode("translate" if self.ask.mode == "ask" else "ask")

    def _ask_set_mode(self, mode: str) -> None:
        if mode == self.ask.mode:
            return
        self.ask.cancel()
        self.ask.mode = mode
        self.ask.reveal = float(len(self.ask.target_text()))
        self.ask_scroll.snap(0.0)
        self.ask_stick_bottom = True
        self._update_ask_placeholder()
        self._ask_text_changed(self.ask_edit.text())
        self.update()

    def _ask_text_changed(self, text: str) -> None:
        """Termina en "=": se calcula al momento (sin Gemini)."""
        self.ask_calc = calc.quick_answer(text, self.rates) if self.ask.mode == "ask" else None
        self.update()

    def ask_copy_text(self) -> str:
        return self.ask.copy_text()

    def _ask_copy(self, text: str) -> None:
        if text:
            QApplication.clipboard().setText(text)
            self.ask_copied_at = time.monotonic()

    def _ask_submit(self) -> None:
        text = self.ask_edit.text()
        if self.ask_calc is not None:
            self._ask_copy(self.ask_calc.value)  # Enter con un cálculo: copia el resultado
            return
        s = self.settings
        endpoint = s.gemini_endpoint or ("vertex" if s.gemini_vertex else "aistudio")
        if self.ask.mode == "translate":
            started = self.ask.translate(text, s.translate_target, s.gemini_key, endpoint, s.gemini_model)
        else:
            started = self.ask.ask(text, s.gemini_key, endpoint, s.gemini_model)
            if started:
                self._ask_last_q = text.strip()
                self.ask_edit.clear()
        if started:
            self.ask_stick_bottom = True
            if self.ask.mode == "translate":
                self.ask_scroll.snap(0.0)
        self._tick()

    def _ask_tick(self, now: float, dt: float) -> bool:
        """Recoge la respuesta, la hace aparecer poco a poco y mueve el campo. True si hay animación."""
        a = self.ask
        changed = a.poll()
        if a.model_changed:  # el modelo elegido no existía: se usa (y se guarda) el flash más nuevo
            self.settings.gemini_model = a.model_changed
            a.model_changed = None
            self.settings.save(self._path("settings.json"))
        moving = a.advance(dt) or changed
        if self.ask_calc is not None and self.ask_calc.pending:
            self._ask_text_changed(self.ask_edit.text())  # llegaron (o no) las tasas
            moving = True
        if self.ask_open and (a.busy or (self.ask_copied_at is not None and now - self.ask_copied_at < 1.5)):
            moving = True
        if self.ask_open and getattr(self.probe, "real", False):
            # Como un lanzador: si el foco se va a otra ventana (y el ratón no está encima), se cierra.
            # Solo si llegó a tener el foco: si Windows no dejó traerlo al frente, no desaparece solo.
            if self.isActiveWindow():
                self._ask_was_active, self._ask_inactive_since = True, None
            elif self._ask_was_active and not self.shape_rect().contains(QPointF(self.mapFromGlobal(QCursor.pos()))):
                self._ask_inactive_since = self._ask_inactive_since or now
                if now - self._ask_inactive_since > 0.5:
                    self.close_ask()
        return moving

    def _position_ask_edit(self, force: bool = False) -> None:
        if not self.ask_open:
            if self.ask_edit.isVisible():
                self.ask_edit.hide()
            return
        k = self.k()
        r = ask_view.edit_rect(self.shape_rect(), k).toRect()
        if self.ask_edit.geometry() != r:
            self.ask_edit.setGeometry(r)
        f = font(13.5 * k * PANEL_TEXT, 500)
        if self.ask_edit.font() != f:
            self.ask_edit.setFont(f)
        a = clamp01((self.open.value - 0.45) / 0.45) * clamp01(self.ask_fade.value)
        if abs(self._ask_fx.opacity() - a) > 0.01 or (a in (0.0, 1.0) and self._ask_fx.opacity() != a):
            self._ask_fx.setOpacity(a)
        if not self.ask_edit.isVisible():
            self.ask_edit.show()
            self.ask_edit.setFocus()

    # ---- OCR

    def start_ocr(self) -> None:
        """Capa para elegir una zona de la pantalla; su texto acaba en el portapapeles."""
        if self._ocr_picker is not None or self._ocr_job is not None:
            return
        from .ocr import OcrPicker

        self._ocr_picker = OcrPicker(self._ocr_picked)
        self._ocr_picker.start()

    def _ocr_picked(self, img) -> None:
        self._ocr_picker = None
        if img is None or img.isNull():
            return
        from .ocr import OcrJob, recognize

        self._ocr_job = OcrJob(img, getattr(self.probe, "ocr_recognize", None) or recognize)
        self.show_hud(Hud("scan", "Leyendo texto…", accent=OCR_ACCENT))

    def _ocr_poll(self) -> None:
        job = self._ocr_job
        if job is None:
            return
        try:
            kind, value = job.result.get_nowait()
        except queue.Empty:
            return
        self._ocr_job = None
        if kind == "ok" and value.strip():
            QApplication.clipboard().setText(value)
            n = value.count("\n") + 1
            preview = " ".join(value.split())
            self.show_hud(Hud("scan", "Texto copiado", sub=preview, card=True, accent=OCR_ACCENT,
                              right="icon:copy", value=f"{n} línea{'s' if n != 1 else ''}"), restart=True)
        elif kind == "ok":
            self.show_hud(Hud("scan", "No encontré texto", sub="Prueba con una zona más grande o más nítida",
                              card=True, accent="#8e8e93", right="icon-dim:scan"), restart=True)
        else:
            self.show_hud(Hud("scan", "OCR no disponible", sub=str(value), card=True, accent="#ff9f0a",
                              right="icon-dim:scan"), restart=True)

    # ---- teclado (gancho): Bloq Mayús y volumen al instante

    def _on_key_event(self, event: str) -> None:
        """Llamado desde el gancho de teclado: solo encola y pide un frame ya (el gancho debe volver rápido)."""
        self._key_events.append(event)
        QTimer.singleShot(0, self._drain_keys)

    def _drain_keys(self) -> None:
        s = self.settings
        while self._key_events:
            ev = self._key_events.popleft()
            if ev == "caps":
                self._caps_hooked = True  # desde ahora manda el gancho: no se mezcla con GetKeyState
                self._caps_state = not self._caps_state
                self._det["caps"].update(self._caps_state)
                if s.hud_caps:
                    self.show_hud(caps_hud(self._caps_state), restart=True)
            elif ev == "num":
                self._num_hooked = True
                self._num_state = not self._num_state
                self._det["num"].update(self._num_state)
                if s.hud_numlock:
                    self.show_hud(numlock_hud(self._num_state), restart=True)
            elif ev.startswith("hotkey-"):
                self._on_hotkey(ev[7:])
            elif ev in ("up", "down", "mute"):
                audio = self.probe.audio()
                if not audio:
                    continue
                level, muted, _ = audio
                if ev == "mute":
                    muted = not muted
                    self.probe.set_mute(muted)
                else:
                    level = max(0, min(100, level + (2 if ev == "up" else -2)))  # paso de Windows: 2 %
                    self.probe.set_volume(level)
                    if muted:  # como Windows: subir/bajar quita el silencio
                        muted = False
                        self.probe.set_mute(False)
                self.audio_muted = muted
                self._det["volume"].update((level, muted))
                self.show_hud(volume_hud(level, muted))
        self._tick()  # pintar ya, sin esperar al siguiente tick

    def _poll_hud(self, now: float) -> None:
        s = self.settings
        if not (self._keyhook and self._keyhook.installed) and not self._caps_hooked:  # sin gancho: se lee
            change = self._det["caps"].update(self.probe.caps())
            if change and s.hud_caps:
                self.show_hud(caps_hud(change[1]))
        if not (self._keyhook and self._keyhook.installed) and not self._num_hooked:
            change = self._det["num"].update(self.probe.numlock())
            if change and s.hud_numlock:
                self.show_hud(numlock_hud(change[1]))
        if self._every("lang", 0.5, now):
            change = self._det["lang"].update(self.probe.language())
            if change and s.hud_language:
                self.show_hud(language_hud(change[1]))
        # Cambios de volumen hechos fuera de las teclas (mezclador, otra app). Las teclas de volumen
        # llegan al instante por el gancho; esto es solo respaldo: 4 veces por segundo (leer por COM cuesta).
        if self._every("audio", 0.25, now):
            audio = self.probe.audio()
            if audio:
                level, muted, name = audio
                self.audio_muted = muted
                change = self._det["volume"].update((level, muted))
                if change and s.hud_volume:
                    self.show_hud(volume_hud(level, muted))
                change = self._det["device"].update(name)
                if change and s.pop_bluetooth and self.probe.bluetooth() is None:
                    self.show_hud(audio_device_popup(change[1]))
                if change and s.pause_on_headphones and should_pause_on_output_change(
                        change[0], change[1], self._bt_prev):
                    self._pause_for_headphones()
        seq, level = self.probe.brightness_event()  # aviso de Windows en cada cambio (sin sondeo)
        if seq != self._bright_seq:
            first = self._bright_seq is None
            self._bright_seq = seq
            if not first and level is not None:
                if s.hud_brightness:
                    self.show_hud(brightness_hud(level))
                self._on_brightness_changed(now)
        if s.hide_asus_osd:  # cada frame: el aviso de ASUS se oculta en cuanto aparece
            rect = self.probe.hide_asus_osd(now)
            if rect is not None:
                self._log_osd("asusosd.exe", "CNewOsd", rect, action="fuera-de-pantalla")
        if self._every("winnotif", 1.0, now):
            self._poll_windows_notifications()
        if self._every("bt", 0.1, now):
            conn = self.probe.bluetooth()
            if conn is not None:
                if self._bt_prev is not None:
                    for name, connected in bluetooth_changes(self._bt_prev, conn):
                        # Quitarse los auriculares (se desconectan): la música se pausa al momento,
                        # sin esperar a que Windows cambie la salida a los altavoces.
                        if not connected and s.pause_on_headphones and is_headphones(name):
                            self._pause_for_headphones()
                        if not s.pop_bluetooth:
                            continue
                        self.show_hud(bluetooth_popup(name, connected, self.probe.bt_battery(name)))
                        if connected:
                            self._bt_pending_battery = (name, now + 4.0)
                self._bt_prev = set(conn)
            # la batería del dispositivo llega un poco después de conectar: actualizar la tarjeta
            pend = self._bt_pending_battery
            if pend and now < pend[1]:
                level = self.probe.bt_battery(pend[0])
                cur = self._overlay[1] if self._overlay and self._overlay[0] == "hud" else None
                if level is not None and cur is not None and cur.label == pend[0] and cur.level is None:
                    self.show_hud(bluetooth_popup(pend[0], True, level))
                    self._bt_pending_battery = None
            elif pend:
                self._bt_pending_battery = None

    def _pause_for_headphones(self) -> None:
        """Pausa todo lo que suena. Una sola vez por desconexión (llegan dos señales: Bluetooth y
        cambio de salida de audio)."""
        now = time.monotonic()
        if now - self._headphones_paused_at < 3.0:
            return
        self._headphones_paused_at = now
        self.probe.media_command("pause_all")

    # ---- avisos ajenos (Windows / ASUS) que duplican al del notch

    def _screen_px(self) -> tuple[int, int]:
        g = self._screen_geometry()
        sc = self.screen()
        dpr = sc.devicePixelRatio() if sc is not None else 1.0
        return round(g.width() * dpr), round(g.height() * dpr)

    def _on_brightness_changed(self, now: float) -> None:
        """El aviso de Windows puede aparecer un instante ANTES de que nos llegue el cambio de brillo:
        se revisan también las ventanas aparecidas en los últimos 0,6 s."""
        self._last_bright_t = now
        self._log_osd("-", "brillo-cambiado", (0, 0, 0, 0), action="evento")
        if self._every("osd_snapshot", 30.0, now):  # diagnóstico: qué ventanas del shell están visibles
            try:
                for _h, exe, cls, vis, rect in self.probe.shell_windows():
                    if vis:
                        self._log_osd(exe, cls, rect, action="visible-al-cambiar-brillo")
            except Exception:
                pass
        if self._show_watcher is None:
            return
        for t, hwnd, exe, cls, rect in list(self._show_watcher.recent):
            if now - t <= 0.6:
                self._consider_shown(hwnd, exe, cls, rect, t, brightness_age=0.0)

    def _on_window_shown(self, hwnd, exe, cls, rect, t) -> None:
        age = None if self._last_bright_t is None else t - self._last_bright_t
        self._consider_shown(hwnd, exe, cls, rect, t, brightness_age=age if age is None or age >= 0 else None)

    def _consider_shown(self, hwnd, exe, cls, rect, t, brightness_age) -> None:
        s = self.settings
        reason = should_hide(exe, cls, rect, self._screen_px(), brightness_age, s.hide_asus_osd, s.hide_windows_osd)
        if reason and hwnd not in self._hidden_osd:
            self.probe.hide_window(hwnd)
            self._hidden_osd.add(hwnd)
            self._log_osd(exe, cls, rect)
        elif brightness_age is not None and brightness_age <= 0.6:
            self._log_osd(exe, cls, rect, action="visto")  # diagnóstico: qué apareció junto al cambio
        if len(self._hidden_osd) > 200:
            self._hidden_osd.clear()

    def _log_osd(self, exe: str, cls: str, rect, action: str = "oculto") -> None:
        """Registro mínimo (proceso, clase, posición; sin títulos) para poder ajustar la detección."""
        try:
            path = self._path("osd_diag.txt")
            if path.exists() and path.stat().st_size > 8000:
                return
            with path.open("a", encoding="utf-8") as f:
                print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {action} {exe} {cls} {rect}", file=f)
        except OSError:
            pass

    def _poll_windows_notifications(self) -> None:
        access, items = self.probe.windows_notifications()
        if access == "denied" and not self._notif_access_warned:
            self._notif_access_warned = True
            self.show_toast("Permite el acceso a notificaciones: Ajustes → Avisos")
        if items is None:
            return
        new, seed = self._notif_tracker.update(items)
        for n in reversed(new):  # Windows da el más reciente primero; el feed también lo pone primero
            if seed:
                self.feed.post(Notification(app=n.app, title=n.title, body=n.body, logo=n.logo, aumid=n.aumid))
            else:
                self.post_notification(n.app, n.title, n.body, logo=n.logo, aumid=n.aumid)

    def notif_status_text(self) -> str:
        access, _ = self.probe.windows_notifications()
        return {
            "allowed": "Activa: se leen los avisos de Windows",
            "denied": "Sin permiso. Actívalo en Configuración → Privacidad y seguridad → Notificaciones",
            "unspecified": "Esperando permiso de Windows",
            "error": "Error al leer los avisos de Windows",
        }.get(access, "No disponible: abre mi-notch desde el menú Inicio (paquete registrado)")

    def _poll_media(self, now: float) -> None:
        m = self.probe.media()
        self._last_media = m
        if m is None:
            if self.lyrics_open and self.page_key() != "music":
                self.lyrics_open = False
            return
        if m.key != self._art_key:
            self._art_key = m.key
            self._set_art(m.art)
            self.lyric_scroll.snap(-1.0)
        if self.settings.show_lyrics and m.title:
            self.lyrics.request(m.key, m.artist, m.title, m.album, m.duration)

    def _set_art(self, data: bytes | None) -> None:
        img = QImage.fromData(data) if data else QImage()
        self.art_image = None if img.isNull() else img
        if self.art_image is None:
            self.art_accent = "#ff375f"
            return
        avg = self.art_image.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
        h, sat, light, _ = avg.getHslF()
        # Acento legible sobre negro: tono de la carátula, saturado y claro.
        self.art_accent = QColor.fromHslF(max(0.0, h), min(1.0, max(0.55, sat * 1.4)), 0.66).name()

    def media_state(self):
        return self._last_media

    def media_position(self, m, now: float) -> float:
        """Posición de la canción suavizada. El reproductor solo publica la posición cada pocos cientos
        de ms y cada muestra puede adelantar o retrasar un poco: sin suavizar, las letras daban tirones.
        Avanza con el reloj propio y corrige el error poco a poco; si la diferencia es grande
        (otra canción, saltar a otro punto) se pone al día de golpe."""
        raw = m.position_at(now)
        dt = max(0.0, now - self._pos_t)
        self._pos_t = now
        est = self._pos_est + dt  # donde debería ir según nuestro reloj
        if m.key != self._pos_key or not m.playing or abs(raw - est) > 1.0:
            self._pos_key = m.key
            self._pos_est = raw
            return raw
        est += (raw - est) * min(0.25, dt * 2.5)
        self._pos_est = est
        return est

    # ---- iconos de archivos del Estante

    @staticmethod
    def is_thumbnail(path: Path) -> bool:
        return path.suffix.lower() in IMAGE_SUFFIXES and path.is_file()

    def file_pixmap(self, path: Path, px: int) -> QPixmap | None:
        """Imagen para un archivo del Estante: miniatura real si es imagen; si no, el icono que
        Windows asocia a ese tipo (Word, PDF, vídeo, carpeta…). En caché por ruta y fecha."""
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0.0
        key = (str(path), mtime, px)
        if key in self._icon_cache:
            return self._icon_cache[key]
        pix = None
        try:
            if self.is_thumbnail(path):
                reader = QImageReader(str(path))
                reader.setAutoTransform(True)
                size = reader.size()
                if size.isValid():
                    size.scale(px, px, Qt.KeepAspectRatioByExpanding)  # leer ya reducida: rápido
                    reader.setScaledSize(size)
                img = reader.read()
                pix = None if img.isNull() else QPixmap.fromImage(img)
            if pix is None:
                if self._icon_provider is None:
                    self._icon_provider = QFileIconProvider()
                icon = self._icon_provider.icon(QFileInfo(str(path)))
                sizes = icon.availableSizes()
                best = max(sizes, key=lambda s: s.width()) if sizes else QSize(px, px)
                pix = icon.pixmap(QSize(min(px, max(best.width(), 32)), min(px, max(best.height(), 32))))
        except Exception:
            pix = None
        if len(self._icon_cache) > 300:
            self._icon_cache.clear()
        self._icon_cache[key] = pix
        return pix

    def lyrics_for(self, m):
        return None if m is None else self.lyrics.get(m.key)

    @staticmethod
    def current_lyric_index(lines, position):
        return current_lyric_index(lines, position + 0.25)  # adelanto leve: la línea se ilumina al empezar a cantarse

    def _pill_lyric(self, m) -> str | None:
        if not (self.lyrics_open and self.settings.show_lyrics):
            return None
        lines = self.lyrics_for(m)
        if not isinstance(lines, list):
            return None
        i = self.current_lyric_index(lines, self.media_position(m, time.monotonic()))
        return lines[i][1] if i is not None and lines[i][1] else None

    def _remind(self, text: str) -> None:
        self.show_toast(text)
        if self.settings.sounds:
            self.probe.chime()

    def show_toast(self, text: str) -> None:
        self._overlay = ("toast", text, time.monotonic() + TOAST_SECONDS)

    def show_hud(self, hud: Hud, restart: bool = False) -> None:
        now = time.monotonic()
        prev = self._overlay[1] if self._overlay and self._overlay[0] == "hud" and now < self._overlay[2] else None
        same = prev is not None and prev.label == hud.label and prev.icon[:4] == hud.icon[:4] and not restart
        if not same:
            # HUD nuevo: entra desde cero (icono con rebote, texto en cascada, barra que se llena).
            self._overlay_t0 = now
            self.hud_level.snap(0.0)
        # Mismo HUD (p. ej. subir volumen varias veces): la barra se desliza al nuevo valor.
        self._overlay = ("hud", hud, now + hud.seconds)

    # ------------------------------------------------------------ pintura

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        k = self.k()
        s = self.settings
        r = self.shape_rect()
        opn = clamp01(self.open.value)
        classic = s.style == "classic"
        pill_r = r.height() / 2
        # Radio y orejas a partir de la escala del panel (fija), no de k(): k cambia de golpe a media
        # apertura y antes el radio de las esquinas saltaba ~2 px y las orejas otros 2.
        base = self.base_k()
        bottom_r = lerp(pill_r, 30 * base * PANEL_SCALE, opn)
        ear = lerp(EAR * base, EAR * base * PANEL_SCALE, opn) if classic else 0
        path = notch_path(r, bottom_r, bottom_r if not classic else 0, ear)

        alpha = 250
        if opn > 0 and s.glass:
            alpha = round(lerp(250, 60 + s.glass_tint * 1.9, opn))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawPath(path)

        kind, payload = self.pill_kind()
        pill_alpha = clamp01(1 - opn * 2.6)
        panel_alpha = clamp01((opn - 0.38) / 0.55)

        p.save()
        p.setClipPath(path)
        now = time.monotonic()
        x = ease_out_cubic((now - self._xfade[2]) / XFADE_S) if self._xfade else 1.0
        # El resplandor de la mascota se funde junto con los ojos (antes desaparecía de golpe al
        # terminar el saludo y se veía un parpadeo).
        mascot = ("eyes", "wave")
        glow = (x if kind in mascot else 0.0) + (1 - x if self._xfade and self._xfade[0] in mascot else 0.0)
        if glow > 0.001 and pill_alpha > 0:
            self._paint_glow(p, r, pill_alpha * min(1.0, glow))
        hits: list = []
        if pill_alpha > 0.01:
            k = self.base_k()  # la píldora nunca usa la escala del panel
            if self._xfade and x < 1:
                # lo anterior se desvanece subiendo; lo nuevo aparece desde abajo
                pk, pp = self._xfade[0], self._xfade[1]
                p.save()
                p.translate(0, -6 * k * x)
                old = Ui(p, k, self._hover_amt, pill_alpha * (1 - x))
                self._paint_pill(old, self._pill_rect(r, pk, pp), pk, pp)
                p.restore()
            p.save()
            p.translate(0, 6 * k * (1 - x))
            ui = Ui(p, k, self._hover_amt, pill_alpha * x)
            self._paint_pill(ui, self._pill_rect(r, kind, payload), kind, payload)
            p.restore()
            hits += ui.hits
        if panel_alpha > 0.01:
            k = self.k()
            boost = self.open.value >= OPEN_SWITCH
            ui = Ui(p, k, self._hover_amt, panel_alpha, PANEL_TEXT if boost else 1.0, PANEL_ICON if boost else 1.0)
            self._paint_panel(ui, r)
            hits += ui.hits
        p.restore()
        p.end()
        self._hits = hits

    def _paint_glow(self, p: QPainter, r: QRectF, a: float) -> None:
        """Resplandor cian→azul→violeta de la mascota. Se pinta en una imagen aparte: degradado de
        color en horizontal y transparencia en vertical en una sola capa. Antes eran dos rellenos
        superpuestos y su borde superior dejaba una línea visible sobre el negro del notch."""
        w, h = max(1, round(r.width())), max(1, round(r.height()))
        dpr = self.devicePixelRatioF()
        key = (w, h, dpr)
        if self._glow_cache is None or self._glow_cache[0] != key:
            img = QImage(round(w * dpr), round(h * dpr), QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            img.fill(Qt.transparent)
            gp = QPainter(img)
            gp.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0.0, QColor("#22d3ee"))
            g.setColorAt(0.5, QColor("#3b6cf6"))
            g.setColorAt(1.0, QColor("#a855f7"))
            gp.fillRect(QRectF(0, 0, w, h), g)
            gp.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            mask = QLinearGradient(0, 0, 0, h)
            mask.setColorAt(0.0, QColor(0, 0, 0, 0))
            mask.setColorAt(0.35, QColor(0, 0, 0, 0))
            mask.setColorAt(0.75, QColor(0, 0, 0, 150))
            mask.setColorAt(1.0, QColor(0, 0, 0, 245))
            gp.fillRect(QRectF(0, 0, w, h), mask)
            gp.end()
            self._glow_cache = (key, img)
        p.save()
        p.setOpacity(a)
        p.drawImage(QRectF(r.left(), r.top(), w, h), self._glow_cache[1])
        p.restore()

    # ---- píldora

    def _pill_rect(self, r: QRectF, kind: str, payload) -> QRectF:
        k = self.base_k()
        pw, ph = PILL_SIZES.get(kind, PILL_SIZES["status"])
        fit = self._fit_width(kind, payload)
        w = fit if fit is not None else pw * k
        return QRectF(r.center().x() - w / 2, r.top(), w, ph * k)

    def _paint_pill(self, ui: Ui, r: QRectF, kind: str, payload) -> None:
        k = ui.k
        if kind == "eyes":
            self._paint_eyes(ui, r)
        elif kind == "wave":
            # Con 0 (saludo acabado, aún en el fundido de salida) siguen los ojos felices, sin mano.
            self._paint_eyes(ui, r, waving=max(0.0, self._wave_until - time.monotonic()))
        elif kind in ("status", "minimal"):
            self._paint_status(ui, r, payload, minimal=kind == "minimal")
        elif kind == "hud":
            self._paint_hud(ui, r, payload)
        elif kind == "card":
            self._paint_card(ui, r, payload)
        elif kind == "notif":
            self._paint_notif(ui, r, payload)
        elif kind.startswith("music"):
            self._paint_music_pill(ui, r, payload, lyric=kind == "music-lyric")
        else:
            ui.text(r.adjusted(16 * k, 0, -16 * k, 0), payload, 13, 600, "white", 1, Qt.AlignCenter)

    def _ring_now(self):
        return ring_value(self.settings.ring_mode, self.battery, self.water.fraction(), self.todo.progress())

    def _paint_status(self, ui: Ui, r: QRectF, clock: str, minimal: bool = False) -> None:
        k = ui.k
        ring = None if minimal else self._ring_now()
        f = font(13.5 * k, 700)
        cw = text_width(clock, f)
        total = cw + (24 * k if ring else 0)
        x = r.center().x() - total / 2
        if ring:
            _, c = ring
            ui.ring(QPointF(x + 8 * k, r.center().y()), 7.5 * k, clamp01(self.ring_fill.value), c, 3 * k)
            x += 24 * k
        ui.text(QRectF(x, r.top(), cw + 4, r.height()), clock, 13.5, 700)

    def _anim_t(self) -> float:
        """Segundos desde que entró el HUD/tarjeta actual."""
        return time.monotonic() - self._overlay_t0

    def _paint_hud(self, ui: Ui, r: QRectF, hud: Hud) -> None:
        """HUD compacto: el icono entra con rebote, el texto en cascada y la barra se llena con muelle."""
        k = ui.k
        p = ui.p
        t = self._anim_t()
        pop = ease_out_back(t / 0.38)
        isz = 18 * k * max(0.0, pop)
        hop = 0.0
        if hud.icon == "caps" and hud.value == "Activado":
            hop = -4 * k * math.sin(math.pi * clamp01((t - 0.12) / 0.32))  # la flecha da un saltito
        ic = QPointF(r.left() + 27 * k, r.center().y() + hop)
        if isz > 0.5:
            ui.icon(hud.icon, QRectF(ic.x() - isz / 2, ic.y() - isz / 2, isz, isz), hud.accent)
        a1, a2 = stagger(t, 1, 0.06, 0.28), stagger(t, 2, 0.06, 0.28)
        ui.text(QRectF(r.left() + 46 * k - 8 * k * (1 - a1), r.top(), 120 * k, r.height()), hud.label, 13, 600,
                "white", a1)
        value = hud.value
        if hud.level is not None and value.endswith("%"):
            value = f"{round(clamp01(self.hud_level.value) * 100)}%"  # el número cuenta con la barra
        ui.text(QRectF(r.right() - 110 * k + 8 * k * (1 - a2), r.top(), 94 * k, r.height()), value, 13, 500,
                "white", 0.55 * a2, Qt.AlignRight | Qt.AlignVCenter)
        if hud.level is not None:
            track = QRectF(r.left() + 150 * k, r.center().y() - 2.5 * k, r.width() - 270 * k, 5 * k)
            grow = stagger(t, 1, 0.06, 0.3)
            track = QRectF(track.left(), track.top(), track.width() * grow, track.height())
            ui.bar(track, clamp01(self.hud_level.value), hud.accent)
            if self.hud_level.value > 0.02:  # brillo en la punta de la barra
                tip = QPointF(track.left() + track.width() * clamp01(self.hud_level.value), track.center().y())
                g = QRadialGradient(tip, 9 * k)
                g.setColorAt(0, color(hud.accent, 0.55 * ui.alpha))
                g.setColorAt(1, QColor(0, 0, 0, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(g)
                p.drawEllipse(tip, 9 * k, 9 * k)

    def _ripple(self, ui: Ui, c: QPointF, r0: float, r1: float, accent: str, t: float, period: float = 1.1,
                count: int = 2) -> None:
        """Ondas que salen del icono (conexión, carga). Se apagan solas tras `count` ondas."""
        p = ui.p
        for i in range(count):
            u = (t - i * period * 0.5) / period
            if 0 <= u <= 1:
                rad = lerp(r0, r1, ease_out_cubic(u))
                pen = QPen(color(accent, 0.55 * (1 - u) * ui.alpha), 2 * ui.k)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(c, rad, rad)

    def notif_lines(self, n: Notification) -> tuple[str, str, str]:
        """(app, título, mensaje) que se ven en la tarjeta. El mensaje solo con vista previa activada."""
        return n.app, n.title or n.app, (n.body if self.feed.preview and n.body else "")

    def _paint_notif(self, ui: Ui, r: QRectF, n: Notification) -> None:
        """Aviso al llegar, tranquilo: el logo de la app aparece con un fundido y un leve crecimiento (sin
        rebote ni ondas); quién lo envía (título) y qué dijo (si hay vista previa) suben y se funden en
        cascada. Al pasar el ratón se ilumina y una flecha indica que un clic abre la app."""
        k = ui.k
        p = ui.p
        t = self._anim_t()
        img, accent = self.app_brand(n)
        hv = ui.h("notif-open")
        if hv > 0.01:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(16 * hv * ui.alpha)))
            p.drawRoundedRect(r.adjusted(6 * k, 6 * k, -6 * k, -6 * k), r.height() / 2 - 6 * k, r.height() / 2 - 6 * k)
        e = ease_out_cubic(t / 0.5)
        c = QPointF(r.left() + 36 * k, r.center().y())
        size = 36 * k * (0.86 + 0.14 * e)
        badge = ui.derive(ui.alpha * clamp01(t / 0.3))
        badge.app_badge(QRectF(c.x() - size / 2, c.y() - size / 2, size, size), img, accent, n.app, glow=0.5 * e)
        tx = c.x() + 30 * k
        right = r.right() - 24 * k - 14 * k  # sitio para la flecha de abrir
        a1, a2 = stagger(t, 1, 0.08, 0.42), stagger(t, 2, 0.08, 0.46)
        app, title, body = self.notif_lines(n)
        meta = f"{app} · ahora" if body else "ahora"
        fm = ui.font(10.5, 600)
        mw = text_width(meta, fm) + 4
        y1 = r.top() + 13 * k
        rise1, rise2 = 5 * k * (1 - a1), 5 * k * (1 - a2)
        ui.text(QRectF(tx, y1 + rise1, max(10.0, right - tx - mw - 8 * k), 20 * k), title, 14.5, 650, "white", a1)
        ui.text(QRectF(right - mw, y1 + rise1, mw, 20 * k), meta, 10.5, 600, "white", 0.42 * a1,
                Qt.AlignRight | Qt.AlignVCenter)
        second = body if body else app
        ui.text(QRectF(tx, y1 + 21 * k + rise2, right - tx, 18 * k), second, 12.5, 500,
                "white" if body else accent, (0.66 if body else 0.85) * a2)
        if hv > 0.02:
            isz = 14 * k
            ui.icon("chevron-right", QRectF(r.right() - 26 * k - isz / 2, r.center().y() - isz / 2, isz, isz),
                    "white", 0.7 * hv)
        ui.hit("notif-open", r)

    def _paint_card(self, ui: Ui, r: QRectF, hud: Hud) -> None:
        """Tarjeta grande: círculo con rebote y ondas, texto en cascada, indicador derecho animado."""
        k = ui.k
        p = ui.p
        t = self._anim_t()
        dim = hud.right.startswith("icon-dim:") or hud.sub == "Desconectado"
        pop = ease_out_back(t / 0.42)
        c = QPointF(r.left() + 38 * k, r.center().y() + 2 * k)
        rad = 21 * k * max(0.0, pop)
        if not dim:
            self._ripple(ui, c, 21 * k, 34 * k, hud.accent, t)
        p.setPen(Qt.NoPen)
        p.setBrush(color(hud.accent if hud.icon != "bluetooth" else "#ffffff", (0.18 if hud.icon != "bluetooth" else 0.08) * ui.alpha))
        p.drawEllipse(c, rad, rad)
        if hud.level is not None and hud.right != "bars":  # batería (equipo o auriculares): el anillo se llena
            ui.ring(c, 21 * k, clamp01(self.hud_level.value), hud.accent, 4 * k, 0.15 * clamp01(pop))
        isz = 20 * k * max(0.0, pop)
        if hud.icon == "bolt":  # el rayo late mientras carga
            isz *= 1 + 0.08 * math.sin(t * 6.0) * clamp01(t / 0.4)
        if isz > 0.5:
            ui.icon(hud.icon, QRectF(c.x() - isz / 2, c.y() - isz / 2, isz, isz),
                    "white" if hud.icon == "bluetooth" else hud.accent)
        tx = c.x() + 34 * k
        a1, a2, a3 = stagger(t, 1, 0.07, 0.32), stagger(t, 2, 0.07, 0.32), stagger(t, 3, 0.07, 0.36)
        ui.text(QRectF(tx - 10 * k * (1 - a1), r.top() + 16 * k, r.width() - 190 * k, 24 * k), hud.label, 17, 650,
                "white", a1)
        ui.text(QRectF(tx - 10 * k * (1 - a2), r.top() + 40 * k, r.width() - 190 * k, 18 * k), hud.sub, 12.5, 500,
                "white", 0.55 * a2)
        right = QRectF(r.right() - 110 * k, r.top() + 6 * k, 90 * k, r.height() - 6 * k)
        if hud.right == "text":
            value = hud.value
            if hud.level is not None and value.endswith("%"):
                value = f"{round(clamp01(self.hud_level.value) * 100)}%"
            ui.text(right.translated(0, 6 * k * (1 - a3)), value, 30, 650, "white", a3,
                    Qt.AlignRight | Qt.AlignVCenter)
        elif hud.right == "bars":  # las barras de señal se encienden una a una y crecen
            lvl = hud.level or 0
            for i in range(4):
                g = ease_out_back((t - 0.15 - i * 0.09) / 0.3)
                h = (8 + i * 5) * k * max(0.15, g)
                x = right.right() - (4 - i) * 8 * k - 8 * k
                lit = lvl >= (i + 0.5) / 4 and g > 0.2
                p.setPen(Qt.NoPen)
                p.setBrush(color(hud.accent if lit else "#ffffff", (1 if lit else 0.18) * ui.alpha * clamp01(g + 0.3)))
                p.drawRoundedRect(QRectF(x, right.center().y() + 12 * k - h, 5 * k, h), 2.5 * k, 2.5 * k)
        elif hud.right.startswith(("icon:", "icon-dim:")):
            name = hud.right.split(":", 1)[1]
            cc = QPointF(right.right() - 26 * k, right.center().y())
            a = stagger(t, 3, 0.07, 0.4)
            if dim:  # desconectado: el icono se encoge y se apaga
                isz = 24 * k * lerp(1.15, 0.9, a)
                ui.icon(name, QRectF(cc.x() - isz / 2, cc.y() - isz / 2, isz, isz), "white", lerp(0.9, 0.4, a))
            else:  # conectado: doble anillo con halo; el exterior se dibuja alrededor y el icono entra con rebote
                halo = QRadialGradient(cc, 34 * k)
                halo.setColorAt(0.55, color(hud.accent, 0.22 * a * ui.alpha))
                halo.setColorAt(1.0, QColor(0, 0, 0, 0))
                p.setPen(Qt.NoPen)
                p.setBrush(halo)
                p.drawEllipse(cc, 34 * k, 34 * k)
                p.setBrush(color(hud.accent, 0.12 * a * ui.alpha))
                p.drawEllipse(cc, 24 * k, 24 * k)
                ui.ring(cc, 24 * k, a, hud.accent, 2 * k, 0.0)
                ui.ring(cc, 18 * k, a, hud.accent, 1.4 * k, 0.0)
                self._ripple(ui, cc, 24 * k, 32 * k, hud.accent, t - 0.3, 1.2, 1)
                isz = 24 * k * max(0.0, ease_out_back((t - 0.2) / 0.4))
                if isz > 0.5:
                    ui.icon(name, QRectF(cc.x() - isz / 2, cc.y() - isz / 2, isz, isz), "white", 1)

    def _equalizer(self, ui: Ui, right: float, cy: float, playing: bool, tint: str, bars: int = 5) -> None:
        """Ecualizador: barras que bailan con ritmos distintos (no en bloque) mientras suena."""
        k = ui.k
        p = ui.p
        t = time.monotonic()
        p.setPen(Qt.NoPen)
        p.setBrush(color(tint, ui.alpha))
        for i in range(bars):
            amp = (0.3 + 0.7 * abs(math.sin(t * (4.6 + i * 1.9) + i * 1.7) * math.cos(t * (1.3 + i * 0.4))))
            if not playing:
                amp = 0.22
            h = 4 * k + 13 * k * amp
            x = right - (bars - i) * 6 * k
            p.drawRoundedRect(QRectF(x, cy - h / 2, 3.2 * k, h), 1.6 * k, 1.6 * k)

    def _paint_music_pill(self, ui: Ui, r: QRectF, m, lyric: bool = False) -> None:
        """Cerrado con música: anillo + hora + ecualizador. Con letras activas: carátula + línea actual."""
        k = ui.k
        line = self._pill_lyric(m) if lyric else None
        if line:
            art = QRectF(r.left() + 12 * k, r.center().y() - 11 * k, 22 * k, 22 * k)
            paint_art(ui, art, self)
            ui.text(QRectF(art.right() + 10 * k, r.top(), r.width() - 90 * k, r.height()), line, 12.5, 650,
                    self.art_accent, 1.0)
            self._equalizer(ui, r.right() - 12 * k, r.center().y(), m.playing, self.art_accent, 4)
            return
        ring = self._ring_now()
        x = r.left() + 22 * k
        if ring:
            ui.ring(QPointF(x + 8 * k, r.center().y()), 7.5 * k, clamp01(self.ring_fill.value), ring[1], 3 * k)
        clock = datetime.now().strftime("%H:%M")
        ui.text(QRectF(r.left(), r.top(), r.width(), r.height()), clock, 13.5, 700, "white", 1, Qt.AlignCenter)
        self._equalizer(ui, r.right() - 18 * k, r.center().y(), m.playing, "white")

    def _paint_eyes(self, ui: Ui, r: QRectF, waving: float | None = None) -> None:
        """Ojos de la mascota. Miran con sacadas amplias, respiran (suben y bajan), se estiran un poco al
        saltar de un punto a otro. Con `waving` (segundos que quedan de saludo) saludan: ojos felices,
        mirando al frente, y una mano que se agita."""
        k = ui.k
        p = ui.p
        now = time.monotonic()
        t = now - (self._idle_since or now)
        eyes = eyes_at(t, self._idle_fn())
        mood = "happy" if waving is not None else eyes.mood
        look_x, look_y = (0.0, -0.2) if waving is not None else (eyes.look_x, eyes.look_y)
        breathe = 1.2 * k * math.sin(now * 1.7)
        cx = r.center().x() + look_x * 10 * k
        cy = r.center().y() - 3 * k + look_y * 5 * k + breathe
        # velocidad de la mirada → los ojos se estiran un poco en la dirección del salto. Por segundo,
        # no por frame: antes a 165 Hz se estiraban casi 3 veces menos que a 60 Hz.
        dt = max(1e-3, now - getattr(self, "_last_look_t", now - 1 / 60))
        self._last_look_t = now
        speed = abs(look_x - self._last_look_x) / dt / 60
        self._last_look_x = look_x
        stretch = min(0.35, speed * 6)
        for dx in (-15 * k, 15 * k):
            ex = cx + dx
            if mood == "happy":  # ^ ^
                pen = QPen(color("white", ui.alpha), 4 * k)
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                p.drawArc(QRectF(ex - 7 * k, cy - 3 * k, 14 * k, 12 * k), 20 * 16, 140 * 16)
                continue
            h = max(2.5 * k, 22 * k * eyes.openness)
            w = 11 * k * (1 + stretch)
            h *= 1 - stretch * 0.4
            top = cy + 11 * k - h if mood == "sleepy" else cy - h / 2
            for grow, a in ((7 * k, 0.07), (3.5 * k, 0.14)):  # brillo suave alrededor
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(200, 230, 255, int(255 * a * ui.alpha)))
                p.drawRoundedRect(QRectF(ex - w / 2 - grow, top - grow, w + 2 * grow, h + 2 * grow),
                                  (w + 2 * grow) / 2, min((w + 2 * grow) / 2, (h + 2 * grow) / 2))
            p.setBrush(color("white", ui.alpha))
            p.drawRoundedRect(QRectF(ex - w / 2, top, w, h), w / 2, min(w / 2, h / 2))
        if waving:
            self._paint_wave_hand(ui, QPointF(cx + 45 * k, cy + 12 * k), WAVE_S - waving)

    def _paint_wave_hand(self, ui: Ui, wrist: QPointF, elapsed: float) -> None:
        """Mano del saludo, girando desde la muñeca (`wrist`). La pose sale de `wave_hand`."""
        scale, alpha, angle, drop = wave_hand(elapsed)
        size = 28 * ui.k * scale
        if size < 0.5 or alpha <= 0.0:
            return
        p = ui.p
        wx, wy = HAND_WRIST
        p.save()
        p.translate(wrist.x(), wrist.y() + 10 * ui.k * drop)
        p.rotate(angle)
        hand = ui.derive(ui.alpha * alpha)
        hand.isc = 1.0  # el icono se coloca respecto a la muñeca: sin crecer desde su centro
        hand.icon("hand", QRectF(-size * wx / 24, -size * wy / 24, size, size), "#ffcc4d")
        p.restore()

    # ---- panel

    def _paint_panel(self, ui: Ui, R: QRectF) -> None:
        """Páginas o Pregunta, con un fundido entre las dos vistas."""
        f = clamp01(self.ask_fade.value)
        if f < 0.99:
            sub = ui.derive(ui.alpha * (1 - f)) if f > 0.01 else ui
            self._paint_pages(sub, R)
            if sub is not ui:
                ui.hits.extend(sub.hits)
        if f > 0.01:
            sub = ui.derive(ui.alpha * f)
            ask_view.paint_ask(sub, R, self, time.monotonic())
            ui.hits.extend(sub.hits)

    def _paint_pages(self, ui: Ui, R: QRectF) -> None:
        k = ui.k
        p = ui.p
        pages = self.pages()
        pos = self.page_pos.value
        now = time.monotonic()

        # título que cruza de una página a otra
        for i, page in enumerate(pages):
            for wrap in (0, len(pages), -len(pages)):
                d = abs(i + wrap - pos)
                if d >= 1:
                    continue
                a = (1 - d) ** 2
                f = ui.font(16, 700)
                x = R.left() + 26 * k
                ui.text(QRectF(x, R.top() + 10 * k, 200 * k, 24 * k), page.title, 16, 700, "white", a)
                if page.accent_word:
                    tw = text_width(page.title + " ", f)
                    ui.text(QRectF(x + tw, R.top() + 10 * k, 140 * k, 24 * k), page.accent_word, 16, 700,
                            page.accent, a)

        # centro: anillo + fecha + hora (cada una se puede ocultar en Ajustes → Apariencia)
        wall = datetime.now()
        date, clock = self.header_texts(wall)
        fd, fc = ui.font(13, 500), ui.font(14, 700)
        ring = self._ring_now()
        dw = text_width(date, fd) if date else 0.0
        cw = text_width(clock, fc) if clock else 0.0
        total = dw + cw + (10 * k if date and clock else 0) + (26 * k if ring else 0)
        x = R.center().x() - total / 2
        # Nunca encima del título (ni de "Vaciar"): si choca, se corre a la derecha.
        x = max(x, self._title_end(ui, R) + 14 * k)
        cy = R.top() + 22 * k
        if ring:
            ui.ring(QPointF(x + 9 * k, cy), 8.5 * k, clamp01(self.ring_fill.value), ring[1], 3.2 * k)
            x += 26 * k
        if date:
            ui.text(QRectF(x, cy - 10 * k, dw + 4, 20 * k), date, 13, 500)
            x += dw + 10 * k
        if clock:
            ui.text(QRectF(x, cy - 10 * k, cw + 4, 20 * k), clock, 14, 700)

        # derecha de la cabecera: selector Archivos/Copiados en el Estante; si suena música, ecualizador
        if self.page_key() == "shelf" and self.settings.clipboard_on:
            box = QRectF(R.right() - 100 * k, R.top() + 9 * k, 74 * k, 26 * k)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(24 * ui.alpha)))
            p.drawRoundedRect(box, 13 * k, 13 * k)
            for i, (id_, icon) in enumerate((("sv-files", "tray"), ("sv-clip", "copy"))):
                half = QRectF(box.left() + 2 * k + i * 36 * k, box.top() + 2 * k, 34 * k, 22 * k)
                active = (self.shelf_view == "clip") == (i == 1)
                ui.button(id_, half, icon, fill="#5e5ce6" if active else None, bg_alpha=0, round_=True)
        else:
            m = self.media_state()
            if m is not None and m.playing:
                self._equalizer(ui, R.right() - 22 * k, R.top() + 22 * k, True, "white", 4)
        # "Vaciar" junto al título del Estante (archivos o copiados, según la vista)
        if self.page_key() == "shelf" and abs(self.page_pos.value - self.page) < 0.3:
            if self._can_clear():
                tw = text_width("Estante", ui.font(16, 700))
                ui.button("s-clear", QRectF(R.left() + 26 * k + tw + 12 * k, R.top() + 10 * k, self._clear_w(ui), 24 * k),
                          None, "Vaciar", bg_alpha=0.14)

        C = R.adjusted(48 * k, 46 * k, -48 * k, -30 * k)
        if len(pages) > 1:
            ay = C.center().y() - 11 * k
            ui.button("nav-prev", QRectF(R.left() + 13 * k, ay, 22 * k, 22 * k), "chevron-left", bg_alpha=0.18)
            ui.button("nav-next", QRectF(R.right() - 35 * k, ay, 22 * k, 22 * k), "chevron-right", bg_alpha=0.18)

        # con letras abiertas, un resplandor del color de la carátula sube desde abajo
        glow = clamp01(self.lyrics_split.value) * (1 - min(1.0, abs(self.page_pos.value - self.page)))
        if glow > 0.01 and self.page_key() == "music":
            g = QLinearGradient(0, R.top() + R.height() * 0.35, 0, R.bottom())
            g.setColorAt(0.0, QColor(0, 0, 0, 0))
            g.setColorAt(1.0, color(self.art_accent, 0.38 * glow * ui.alpha))
            p.fillRect(R, g)

        # páginas: deslizan y se funden
        for i, page in enumerate(pages):
            for wrap in (0, len(pages), -len(pages)):
                d = i + wrap - pos
                if abs(d) >= 1:
                    continue
                a = (1 - abs(d)) ** 1.6
                p.save()
                # Widgets necesita algo más de margen: el resplandor del clima no debe cortarse en seco.
                m = (36, 37, 17) if page.key == "widgets" else (40, 40, 22)
                p.setClipRect(R.adjusted(m[0] * k, m[1] * k, -m[0] * k, -m[2] * k))
                p.translate(d * C.width() * 0.45, 0)
                sub = ui.derive(ui.alpha * a)
                page.paint(sub, C, self, now)
                p.restore()
                if abs(d) < 0.5:
                    ui.hits.extend((hid, rect.translated(d * C.width() * 0.45, 0)) for hid, rect in sub.hits)

        self._paint_dots(ui, R, pages, pos)

    def header_texts(self, wall: datetime) -> tuple[str, str]:
        """(fecha, hora) de la cabecera del panel abierto; "" si está oculta en Ajustes."""
        s = self.settings
        date = f"{DAYS[wall.weekday()]} {wall.day} {MONTHS[wall.month - 1]}" if s.show_date else ""  # sin año
        return date, wall.strftime("%H:%M") if s.show_clock else ""

    def _title_end(self, ui: Ui, R: QRectF) -> float:
        """Borde derecho del título de la página actual (y del botón "Vaciar" del Estante)."""
        k = ui.k
        page = self.pages()[self.page % len(self.pages())]
        if not page.title:
            return R.left()
        f = ui.font(16, 700)
        end = R.left() + 26 * k + text_width(page.title + (" " + page.accent_word if page.accent_word else ""), f)
        if page.key == "shelf" and self._can_clear():
            end += 12 * k + self._clear_w(ui)
        return end

    def _can_clear(self) -> bool:
        """Si el Estante muestra "Vaciar": hay archivos, o copiados sin fijar en la vista "Todo"
        (los fijados no se vacían, así que en la vista de fijados no aparece)."""
        if self.settings.clipboard_on and self.shelf_view == "clip":
            return self.clip_filter == "all" and len(self.clips.items) > len(self.clips.pinned)
        return bool(self.shelf.paths)

    def clip_items(self) -> list[str]:
        """Tarjetas del portapapeles que se ven ahora (todas o solo las fijadas)."""
        return self.clips.view(self.clip_filter == "pinned")

    @staticmethod
    def _clear_w(ui: Ui) -> float:
        return text_width("Vaciar", ui.font(12.5, 500)) + 22 * ui.k

    def _paint_dots(self, ui: Ui, R: QRectF, pages, pos: float) -> None:
        k = ui.k
        p = ui.p
        n = len(pages)
        b = clamp01(self.dots_bar.value)
        cy = R.bottom() - 13 * k
        dots_w = n * 10 * k + 12 * k
        bar_w = lerp(dots_w, n * 32 * k + 52 * k, b)
        bar_h = lerp(10 * k, 30 * k, b)
        bar = QRectF(R.center().x() - bar_w / 2, cy - bar_h / 2, bar_w, bar_h)
        if b > 0.01:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(26 * b * ui.alpha)))
            p.drawRoundedRect(bar, bar_h / 2, bar_h / 2)
        ui.hit("dots", bar.adjusted(-8 * k, -6 * k, 8 * k, 4 * k))
        # puntos (se desvanecen al aparecer la barra)
        if b < 0.99:
            # Anchos continuos: el punto activo se estira y empuja a los demás, sin solaparse.
            gap = 4 * k
            actives = [clamp01(1 - min(abs(i - pos), abs(i - pos + n), abs(i - pos - n))) for i in range(n)]
            widths = [lerp(5 * k, 16 * k, a) for a in actives]
            x = R.center().x() - (sum(widths) + gap * (n - 1)) / 2
            for a, w in zip(actives, widths):
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, int(255 * lerp(0.35, 1.0, a) * ui.alpha * (1 - b))))
                p.drawRoundedRect(QRectF(x, cy - 2.5 * k, w, 5 * k), 2.5 * k, 2.5 * k)
                x += w + gap
        # barra de iconos de páginas + ajustes
        if b > 0.05:
            x0 = bar.left() + 12 * k
            sub = ui.derive(ui.alpha * b)
            for i, page in enumerate(pages):
                r = QRectF(x0 + i * 32 * k, cy - 13 * k, 26 * k, 26 * k)
                sub.button(f"bar-{i}", r, page.icon, bg_alpha=0,
                           icon_color=page.accent if i == self.page else "white")
            sep = x0 + n * 32 * k + 2 * k
            ui.hairline(QPointF(sep, cy - 8 * k), QPointF(sep, cy + 8 * k), QColor(255, 255, 255, int(60 * b * ui.alpha)))
            sub.button("bar-settings", QRectF(sep + 8 * k, cy - 13 * k, 26 * k, 26 * k), "gear", bg_alpha=0)
            ui.hits.extend(sub.hits)

    # ------------------------------------------------------------ ratón

    def _hit_at(self, pos: QPointF) -> str | None:
        """Control bajo el punto. Los controles concretos ganan a las zonas grandes (puntos, estante);
        entre varios, el último pintado (el de encima)."""
        under = [i for i, r in self._hits if r.contains(pos)]
        specific = [i for i in under if i not in ("dots", "s-zone")]
        return (specific or under or [None])[-1]

    def _hit_rect(self, id_: str) -> QRectF | None:
        return next((r for i, r in self._hits if i == id_), None)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        pos = event.position()
        hit = self._hit_at(pos)
        if self.settings.open_on == "click" and self._mode is Mode.PILL and hit != "notif-open":
            self._click_open = True
        self._press = (hit, pos, event.button())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._press:
            return
        id_, start, button = self._press
        if id_ and id_.startswith("s-file-") and (event.position() - start).manhattanLength() > 8:
            self._press = None
            self._drag_out(int(id_.rsplit("-", 1)[1]))

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._press:
            return
        id_, start, button = self._press
        self._press = None
        if id_ and id_ == self._hit_at(event.position()):
            self._on_action(id_, event.position(), button)
        elif id_ is None and self.editing_task is not None:
            self._task_cancel()  # clic en una zona vacía del panel: cerrar el cuadro de texto
            self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self._mode is not Mode.EXPANDED:
            return
        d = event.angleDelta()
        if self.ask_open:  # la rueda desplaza la respuesta
            step = d.y() if abs(d.y()) >= abs(d.x()) else d.x()
            target = max(0.0, min(self.ask_max_scroll, self.ask_scroll.target - step / 120 * 42 * self.k()))
            self.ask_scroll.set(target)
            self.ask_stick_bottom = target >= self.ask_max_scroll - 1
            return
        over = self._hit_at(event.position()) or ""
        if self.page_key() == "todo" and abs(d.y()) >= abs(d.x()) and (over.startswith("t-") or self._in_todo_card(event.position())):
            n = len(self.todo.tasks) + len(self.todo_events())
            self.todo_scroll = max(0, min(max(0, n - 4), self.todo_scroll + (1 if d.y() < 0 else -1)))
            self.update()
            return
        if self.page_key() == "shelf" and (over == "s-zone" or over.startswith(("s-file-", "s-clip-", "s-pin-"))):
            # La rueda mueve la tira del Estante (archivos o copiados), no cambia de página.
            step = d.x() if abs(d.x()) > abs(d.y()) else d.y()
            self._scroll_shelf(-step / 120 * 110 * self.k())
            return
        self._wheel_acc += d.x() if abs(d.x()) > abs(d.y()) else d.y()
        if abs(self._wheel_acc) >= 120:
            step = 1 if self._wheel_acc < 0 else -1
            self._wheel_acc = 0
            # En Widgets la rueda desplaza el carrusel; al llegar al borde, la siguiente cambia de página.
            if self.page_key() == "widgets" and self.scroll_widgets(step):
                return
            self.go_page(self.page + step)

    def _in_todo_card(self, pos: QPointF) -> bool:
        r = self._todo_card_rect()
        return r is not None and r.contains(pos)

    def _todo_card_rect(self) -> QRectF | None:
        k = self.k()
        R = self.shape_rect()
        C = R.adjusted(48 * k, 46 * k, -48 * k, -30 * k)
        return QRectF(C.left() + 226 * k, C.top(), C.width() - 226 * k, C.height())

    # ------------------------------------------------------------ acciones

    def _on_action(self, id_: str, pos: QPointF, button=Qt.LeftButton) -> None:
        now = time.monotonic()
        right = button == Qt.RightButton
        if self.editing_task is not None and id_ not in ("t-save", "t-cancel"):
            self._task_cancel()  # pulsar cualquier otra cosa cierra el cuadro de texto
        if id_.startswith("ask-"):
            self._ask_action(id_)
        elif id_ == "notif-open":
            ov = self._overlay
            if ov is not None and ov[0] == "notif":
                self._open_notification(ov[1])
                self._overlay = None  # el aviso se va al abrir la app
        elif id_.startswith("n-open-"):
            i = int(id_[7:])
            if i < len(self.feed.items):
                self._open_notification(self.feed.items[i])
        elif id_ == "t-save":
            self._task_commit()
        elif id_ == "t-cancel":
            self._task_cancel()
        elif id_.startswith("t-del-"):
            self.todo.remove(int(id_[6:]))
            self.todo_sel = None
            self._save_todo()
        elif id_ == "nav-prev":
            # En Widgets las flechas mueven primero el carrusel; en el borde, cambian de página.
            if not (self.page_key() == "widgets" and self.scroll_widgets(-1)):
                self.go_page(self.page - 1)
        elif id_ == "nav-next":
            if not (self.page_key() == "widgets" and self.scroll_widgets(1)):
                self.go_page(self.page + 1)
        elif id_ == "wg-week":
            self.go_key("todo")
        elif id_ == "wg-battery":
            QDesktopServices.openUrl(QUrl("ms-settings:batterysaver"))
        elif id_ == "wg-weather":
            self.open_settings("Widgets")
        elif id_.startswith("bar-") and id_ != "bar-settings":
            self.go_page(int(id_[4:]))
        elif id_ == "bar-settings":
            self.open_settings()
        # música
        elif id_ == "m-toggle":
            self.probe.media_command("toggle")
        elif id_ == "m-next":
            self.probe.media_command("next")
        elif id_ == "m-prev":
            self.probe.media_command("prev")
        elif id_ == "m-seek":
            r = self._hit_rect("m-seek")
            m = self.media_state()
            if r is not None and m is not None and m.duration > 0:
                self.probe.media_command("seek", clamp01((pos.x() - r.left()) / r.width()) * m.duration)
        elif id_ == "m-lyrics":
            self.lyrics_open = not self.lyrics_open
        elif id_ == "m-mute":
            if self.probe.set_mute(not self.audio_muted):
                self.audio_muted = not self.audio_muted
        elif id_.startswith("lyr-"):
            lines = self.lyrics_for(self.media_state())
            if isinstance(lines, list):
                self.probe.media_command("seek", lines[int(id_[4:])][0])
        # pomodoro
        elif id_ == "p-toggle":
            if self.pomo.phase == IDLE:
                self.pomo.start(now)
            elif self.pomo.paused:
                self.pomo.resume(now)
            else:
                self.pomo.pause(now)
        elif id_ == "p-reset":
            self.pomo.stop()  # reiniciar = parar y volver a la duración completa
        elif id_ == "p-short":
            self.pomo.start_phase(SHORT_BREAK, now)
        elif id_ == "p-focus":
            self.pomo.start_phase(WORK, now)
        # agua
        elif id_ == "w-drink":
            self.water.drink(datetime.now().toordinal())
        elif id_ == "w-settings":
            self.open_settings("Agua")
        elif id_ == "w-bell":
            self._set_setting("water_on", not self.settings.water_on)
        # estante
        elif id_.startswith("s-file-"):
            i = int(id_.rsplit("-", 1)[1])
            if right:
                self.shelf.remove(i)
                self._shelf_changed()
            else:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.shelf.paths[i])))
        elif id_ in ("sv-files", "sv-clip"):
            self.shelf_view = "clip" if id_ == "sv-clip" else "files"
        elif id_ == "s-clear":
            if self.settings.clipboard_on and self.shelf_view == "clip":
                self._clip_clear()
                self.clip_scroll.set(0.0)
            else:
                self.shelf.clear()
                self._shelf_changed()
        elif id_ in ("cf-all", "cf-pinned"):
            self.clip_filter = "pinned" if id_ == "cf-pinned" else "all"
            self.clip_scroll.set(0.0)
        elif id_.startswith("s-pin-"):  # fija o desfija la tarjeta, sin copiarla
            items = self.clip_items()
            i = int(id_.rsplit("-", 1)[1])
            if i < len(items):
                self.clips.toggle_pin(items[i])
                self._save_clips()
                self._scroll_shelf(0)  # si la tira se acortó, que no quede fuera de límites
        elif id_.startswith("s-clip-"):
            items = self.clip_items()
            i = int(id_.rsplit("-", 1)[1])
            if i < len(items):
                QApplication.clipboard().setText(items[i])
                self.copied_flash = (items[i], time.monotonic())
                self.show_toast("Copiado al portapapeles")
        # tareas
        elif id_ == "t-add":
            self._task_begin("add")
        elif id_ == "t-edit" and self.todo_sel is not None:
            self._task_begin(self.todo_sel)
        elif id_.startswith("t-check-"):
            self.todo.toggle(int(id_[8:]))
            self._save_todo()
        elif id_.startswith("t-row-"):
            i = int(id_[6:])
            if right:
                self.todo.remove(i)
                self.todo_sel = None
                self._save_todo()
            else:
                self.todo_sel = None if self.todo_sel == i else i
        elif id_ == "t-calendar":
            self.go_key("today")
        elif id_ == "n-clear":
            self.feed.clear()
        self.update()

    def _ask_action(self, id_: str) -> None:
        if id_ == "ask-close":
            self.close_ask()
        elif id_ == "ask-mode-ask":
            self._ask_set_mode("ask")
        elif id_ == "ask-mode-tr":
            self._ask_set_mode("translate")
        elif id_ == "ask-send":
            self._ask_submit()
        elif id_ == "ask-copy":
            self._ask_copy(self.ask_copy_text())
        elif id_ == "ask-calc-copy" and self.ask_calc is not None:
            self._ask_copy(self.ask_calc.value)
        elif id_ == "ask-clear":
            self.ask.clear()
            self.ask_scroll.snap(0.0)
            self.ask_stick_bottom = True
        elif id_ == "ask-settings":
            self.open_settings("Pregunta")
        elif id_ in ("ask-tgt-prev", "ask-tgt-next"):
            targets = ask_view.TARGETS
            cur = self.settings.translate_target
            i = targets.index(cur) if cur in targets else 0
            self._set_setting("translate_target", targets[(i + (1 if id_ == "ask-tgt-next" else -1)) % len(targets)])
            tr = self.ask.translation
            if tr is not None and tr.source and self.settings.gemini_key:  # se vuelve a traducir al nuevo idioma
                s = self.settings
                endpoint = s.gemini_endpoint or ("vertex" if s.gemini_vertex else "aistudio")
                self.ask.translate(tr.source, s.translate_target, s.gemini_key, endpoint, s.gemini_model)
        if self.ask_open and not self.ask_edit.hasFocus():
            self.ask_edit.setFocus()

    def _open_notification(self, n: Notification) -> None:
        fn = getattr(self.probe, "activate_app", None)
        if fn is not None:
            fn(n.aumid, n.app)

    def todo_events(self) -> list:
        """Eventos del calendario de hoy que se ven en la tarjeta de Tareas (solo lectura)."""
        return sorted(ics.events_on(self.calendar_events(), datetime.now().date()),
                      key=lambda e: (not e.all_day, e.start))  # primero los de todo el día

    # ---- edición de tareas

    def _task_begin(self, target) -> None:
        self.editing_task = target
        if target == "add":
            self.task_edit.clear()
        else:
            t = self.todo.tasks[target]
            when = ""
            if t.due:
                when = f" {t.due:%H:%M}" + (f"-{t.end:%H:%M}" if t.end else "")
            self.task_edit.setText(t.title + when)
        self._position_task_edit()
        self.task_edit.show()
        self.activateWindow()
        self.task_edit.setFocus()

    def _position_task_edit(self) -> None:
        if self.editing_task is None:
            return
        card = self._todo_card_rect()
        visible = self._mode is Mode.EXPANDED and self.page_key() == "todo" and self.open.value > 0.8
        if card is None or not visible:
            self.task_edit.hide()
            return
        k = self.k()
        r = QRectF(card.left() + 8 * k, card.top() + 6 * k, card.width() - 84 * k, 30 * k).toRect()
        if self.task_edit.geometry() != r:
            self.task_edit.setGeometry(r)
        self.task_edit.show()

    def _task_commit(self) -> None:
        title, when = parse_task_input(self.task_edit.text())
        try:
            start, end = parse_time_range(when, datetime.now())
            if self.editing_task == "add":
                self.todo.add(title, start, end)
            elif isinstance(self.editing_task, int):
                self.todo.update(self.editing_task, title, start, end)
        except ValueError:
            self.show_toast("Revisa la tarea: título y hora HH:MM o HH:MM-HH:MM")
            return
        self._save_todo()
        self._task_cancel()

    def _task_cancel(self) -> None:
        self.editing_task = None
        self.task_edit.hide()
        self.task_edit.clearFocus()

    def _save_todo(self) -> None:
        self.todo.save(self._path("todo.json"))

    # ---- estante: arrastrar hacia fuera y soltar dentro

    def _drag_out(self, index: int) -> None:
        if index >= len(self.shelf.paths):
            return
        path = self.shelf.paths[index]
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        drag = QDrag(self)
        drag.setMimeData(mime)
        dpr = self.devicePixelRatioF()
        pix = QPixmap(round(160 * dpr), round(36 * dpr))  # al tamaño físico: nítida con escala 125/150 %
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.transparent)
        pp = QPainter(pix)
        pp.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        pp.setBrush(QColor(30, 30, 32, 235))
        pp.setPen(Qt.NoPen)
        pp.drawRoundedRect(QRectF(0, 0, 160, 36), 10, 10)
        pp.setPen(QColor("white"))
        pp.setFont(font(12, 600))
        pp.drawText(QRectF(12, 0, 140, 36), Qt.AlignVCenter, path.name[:22])
        pp.end()
        drag.setPixmap(pix)
        drag.exec(Qt.CopyAction | Qt.MoveAction)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            self._dragging_in = True
            self.go_key("shelf")

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._dragging_in = False

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls() if u.isLocalFile()]
        self.shelf.add(paths)
        event.acceptProposedAction()
        self._dragging_in = False
        self.shelf_view = "files"
        self._shelf_changed(show_last=True)  # la tira se desliza hasta lo que acabas de soltar

    def _shelf_changed(self, show_last: bool = False) -> None:
        if not self.settings.shelf_empty_on_start:
            self.shelf.save(self._path("shelf.json"))
        self._scroll_shelf(1e9 if show_last else 0.0)  # recoloca dentro de los límites
        self.update()

    def _shelf_limits(self) -> tuple[float, float]:
        """(máximo de archivos, máximo de copiados) que se puede desplazar cada tira."""
        k = self.k()
        R = QRectF(0, 0, PANEL_W * k, PANEL_H * k)
        C = R.adjusted(48 * k, 46 * k, -48 * k, -30 * k)
        strip_w = shelf_strip(C, k).width()
        files = shelf_max_scroll(len(self.shelf.paths), strip_w, k)
        n = len(self.clip_items())
        clips = max(0.0, n * (CLIP_CARD_W + CLIP_CARD_GAP) * k - CLIP_CARD_GAP * k - C.width())
        return files, clips

    def _scroll_shelf(self, delta: float) -> None:
        clip_view = self.settings.clipboard_on and self.shelf_view == "clip"
        sp = self.clip_scroll if clip_view else self.shelf_scroll
        limit = self._shelf_limits()[1 if clip_view else 0]
        sp.set(max(0.0, min(limit, sp.target + delta)))
        if not clip_view:  # la otra tira también se recoloca si quedó fuera de límites
            self.clip_scroll.set(min(self.clip_scroll.target, self._shelf_limits()[1]))

    # ---- portapapeles

    def _on_clipboard(self) -> None:
        if not self.settings.clipboard_on:
            return
        mime = QApplication.clipboard().mimeData()
        if mime is None or is_sensitive_clipboard(mime.formats(), lambda f: mime.data(f).data()):
            return
        text = QApplication.clipboard().text()
        if self.clips.push(text):
            self._save_clips(pins=self.clips.is_pinned(text))  # un fijado copiado otra vez cambia su hora
            self.update()

    def _save_clips(self, pins: bool = True) -> None:
        """Historial a disco solo si se recuerda; los fijados, siempre."""
        if self.settings.clipboard_remember:
            self.clips.save(self._path("clipboard.json"))
        if pins:
            self.clips.save_pins(self._path(CLIP_PINS_FILE))

    def _clip_clear(self) -> None:
        """Vacía el historial; los fijados se quedan (y siguen guardados)."""
        self.clips.clear()
        self._path("clipboard.json").unlink(missing_ok=True)

    # ---- avisos

    def post_notification(self, app: str, title: str, body: str = "", logo=None, aumid: str = "") -> None:
        """Entrada de avisos. Windows solo deja leer sus notificaciones a apps empaquetadas (ver README).
        Al llegar sale una tarjeta con el logo y el color de la app (no una píldora de solo texto)."""
        n = Notification(app=app, title=title, body=body, logo=logo, aumid=aumid)
        self.feed.post(n)
        if self.settings.notif_show:
            self._overlay_t0 = time.monotonic()
            self._overlay = ("notif", n, time.monotonic() + TOAST_SECONDS)

    def app_brand(self, n: Notification) -> tuple[QImage | None, str]:
        """(logo, color) de la app de un aviso. Se calcula una vez por app y se guarda."""
        key = n.aumid or n.app
        hit = self._brands.get(key)
        if hit is not None and (hit[0] is not None or n.logo is None):
            return hit
        img = logo_image(n.logo)
        if img is not None:
            small = img.scaled(24, 24, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(
                QImage.Format_ARGB32)
            px = []
            for y in range(small.height()):
                for x in range(small.width()):
                    c = small.pixelColor(x, y)
                    px.append((c.red(), c.green(), c.blue(), c.alpha()))
            accent = accent_from_pixels(px) or fallback_color(n.app)
        else:
            accent = fallback_color(n.app)
        self._brands[key] = (img, accent)
        return img, accent

    def _set_preview(self, on: bool) -> None:
        self._set_setting("notif_preview", on)
