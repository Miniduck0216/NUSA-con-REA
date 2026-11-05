"""Ventana de ajustes: barra lateral con secciones y filas (interruptor, selector, contador)."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import prayer
from .settings import (
    ANIMATION,
    CAL_VIEW,
    OPEN_ON,
    PRAYERS,
    RING_MODES,
    SIZES,
    SNOOZE,
    STYLES,
    WATER_GOALS,
    WEEK_START,
    Settings,
    minutes_to_hhmm,
)

STYLE = """
QWidget { background: #1c1c1e; color: #f2f2f7; font-size: 13px; }
QListWidget { background: #161618; border: 0; padding: 8px; outline: 0; }
QListWidget::item { padding: 5px 10px; border-radius: 8px; }
QListWidget::item:selected { background: #2c2c2e; color: white; }
QFrame#card { background: #252527; border-radius: 10px; }
QWidget#row, QLabel, QCheckBox { background: transparent; }
QLabel#title { font-size: 20px; font-weight: 600; }
QLabel#section { color: #8e8e93; font-size: 12px; }
QLabel#sub { color: #8e8e93; font-size: 11px; }
QPushButton { background: #2c2c2e; border: 0; border-radius: 7px; padding: 5px 12px; }
QPushButton:checked { background: #5a5a5e; }
QPushButton#round { border-radius: 13px; min-width: 26px; max-width: 26px; padding: 4px; }
QCheckBox::indicator { width: 40px; height: 22px; border-radius: 11px; background: #3a3a3c; }
QCheckBox::indicator:checked { background: #30d158; }
"""

SECTIONS = [
    "General", "Anillo de estado", "Pantalla", "Apariencia", "Música y letras", "Avisos",
    "Tareas", "Calendario", "Pomodoro", "Agua", "Oración", "Estante", "HUD y popups", "Acerca de",
]


class SettingsWindow(QWidget):
    """`on_change(key)` se llama tras cada cambio ya guardado en `settings`.
    `on_action(name)` atiende botones sin valor (p. ej. reiniciar agua)."""

    def __init__(
        self,
        settings: Settings,
        on_change: Callable[[str], None],
        on_action: Callable[[str], None] = lambda _n: None,
        screens: Callable[[], list[str]] = lambda: [],
        notif_status: Callable[[], str] = lambda: "",
    ) -> None:
        super().__init__(None, Qt.Window)
        self._notif_status = notif_status
        self.setWindowTitle("Ajustes del notch")
        self.setStyleSheet(STYLE)
        self.resize(820, 640)
        self.s = settings
        self._on_change = on_change
        self._on_action = on_action
        self._screens = screens

        self.nav = QListWidget()
        self.nav.addItems(SECTIONS)
        self.nav.setFixedWidth(210)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack = QStackedWidget()
        for name in SECTIONS:
            self.stack.addWidget(self._scroll(getattr(self, "_p_" + _slug(name))()))
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.nav)
        lay.addWidget(self.stack, 1)

    def show_section(self, name: str) -> None:
        if name in SECTIONS:
            self.nav.setCurrentRow(SECTIONS.index(name))

    # ------------------------------------------------------------ piezas

    def _set(self, key: str, value) -> None:
        setattr(self.s, key, value)
        self.s.clamp()
        self._on_change(key)

    def _scroll(self, page: QWidget) -> QScrollArea:
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        sc.setWidget(page)
        return sc

    def _page(self, title: str) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 20, 24, 20)
        t = QLabel(title)
        t.setObjectName("title")
        lay.addWidget(t)
        return w, lay

    def _card(self, lay: QVBoxLayout, section: str, rows: list[QWidget]) -> None:
        s = QLabel(section)
        s.setObjectName("section")
        lay.addSpacing(10)
        lay.addWidget(s)
        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 8, 14, 8)
        for r in rows:
            cl.addWidget(r)
        lay.addWidget(card)

    def _row(self, title: str, sub: str, control: QWidget | None) -> QWidget:
        w = QWidget()
        w.setObjectName("row")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 6, 0, 6)
        text = QVBoxLayout()
        text.addWidget(QLabel(title))
        if sub:
            sl = QLabel(sub)
            sl.setObjectName("sub")
            sl.setWordWrap(True)
            text.addWidget(sl)
        h.addLayout(text, 1)
        if control is not None:
            h.addWidget(control)
        return w

    def toggle(self, key: str, title: str, sub: str = "", enabled: bool = True) -> QWidget:
        cb = QCheckBox()
        cb.setChecked(bool(getattr(self.s, key)))
        cb.setEnabled(enabled)
        cb.setObjectName("toggle_" + key)
        cb.toggled.connect(lambda v: self._set(key, v))
        return self._row(title, sub, cb)

    def segmented(self, key: str, title: str, options: list, labels: list[str], sub: str = "") -> QWidget:
        box = QWidget()
        box.setObjectName("row")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(2)
        group = QButtonGroup(box)
        for value, label in zip(options, labels):
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(getattr(self.s, key) == value)
            b.setObjectName(f"seg_{key}_{value}")
            b.clicked.connect(lambda _c=False, v=value: self._set(key, v))
            group.addButton(b)
            h.addWidget(b)
        return self._row(title, sub, box)

    def stepper(
        self, title: str, get: Callable[[], str], step: Callable[[int], None], sub: str = ""
    ) -> QWidget:
        box = QWidget()
        box.setObjectName("row")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        value = QLabel(get())
        value.setMinimumWidth(110)
        value.setAlignment(Qt.AlignCenter)
        for sign, text in ((-1, "−"), (1, "+")):
            b = QPushButton(text)
            b.setObjectName("round")

            def go(_c=False, d=sign):
                step(d)
                value.setText(get())

            b.clicked.connect(go)
            if sign < 0:
                h.addWidget(b)
                h.addWidget(value)
            else:
                h.addWidget(b)
        return self._row(title, sub, box)

    def int_stepper(self, key: str, title: str, delta: int, unit: str, sub: str = "") -> QWidget:
        return self.stepper(
            title,
            lambda: f"{getattr(self.s, key)} {unit}",
            lambda d: self._set(key, getattr(self.s, key) + d * delta),
            sub,
        )

    def list_stepper(self, key: str, title: str, values: list, sub: str = "") -> QWidget:
        def step(d: int) -> None:
            cur = getattr(self.s, key)
            i = values.index(cur) if cur in values else 0
            self._set(key, values[(i + d) % len(values)])

        return self.stepper(title, lambda: str(getattr(self.s, key)), step, sub)

    # ------------------------------------------------------------ páginas

    def _p_general(self) -> QWidget:
        w, lay = self._page("General")
        self._card(lay, "Inicio", [self.toggle("start_with_windows", "Iniciar con Windows")])
        self._card(lay, "Notch", [
            self.segmented("size", "Tamaño", SIZES, ["Auto", "100%", "115%", "130%", "150%"]),
            self.toggle("auto_hide", "Ocultar sobre ventanas",
                        "Con una ventana debajo se esconde; lleva el ratón al borde superior para que aparezca. "
                        "Sobre el escritorio se queda fijo"),
            self.toggle("minimal_notch", "Notch mínimo", "Píldora más pequeña cuando no pasa nada"),
            self.toggle("mascot", "Mascota", "Ojos en el notch cuando el PC está inactivo"),
        ])
        self._card(lay, "Sonidos", [
            self.toggle("sounds", "Sonidos de recordatorio", "Pomodoro, tareas y agua"),
        ])
        self._card(lay, "Pantalla completa", [
            self.toggle("hide_fullscreen", "Ocultar en pantalla completa", "Juegos, vídeos y presentaciones"),
        ])
        lay.addStretch()
        return w

    def _p_anillo_de_estado(self) -> QWidget:
        w, lay = self._page("Anillo de estado")
        self._card(lay, "Anillo junto al reloj", [
            self.segmented("ring_mode", "Mostrar", RING_MODES,
                           ["Auto", "Agua", "Tareas", "Nada"],
                           "Auto: batería en portátiles; nada en escritorio"),
        ])
        lay.addStretch()
        return w

    def _p_pantalla(self) -> QWidget:
        w, lay = self._page("Pantalla")
        box = QWidget()
        box.setObjectName("row")
        h = QHBoxLayout(box)
        group = QButtonGroup(box)
        names = self._screens() or ["Pantalla principal"]
        for i, name in enumerate(names):
            b = QPushButton(f"{i + 1}\n{name}")
            b.setCheckable(True)
            b.setMinimumHeight(90)
            b.setChecked(i == self.s.display_index)
            b.clicked.connect(lambda _c=False, idx=i: self._set("display_index", idx))
            group.addButton(b)
            h.addWidget(b)
        self._card(lay, "Pantalla del notch", [self._row("Elige en qué pantalla va el notch", "", None), box])
        lay.addStretch()
        return w

    def _p_apariencia(self) -> QWidget:
        w, lay = self._page("Apariencia")
        self._card(lay, "Estilo", [
            self.segmented("style", "Estilo del notch", STYLES, ["Clásico", "Flotante"],
                           "Clásico: unido al borde superior. Flotante: separado del borde"),
            self.toggle("glass", "Cristal", "Fondo translúcido en el panel abierto"),
            self.int_stepper("glass_tint", "Opacidad del cristal", 10, "%"),
        ])
        self._card(lay, "Notch", [
            self.segmented("open_on", "Abrir el notch", OPEN_ON, ["Al pasar", "Al hacer clic"]),
            self.toggle("page_icons", "Iconos en las páginas"),
        ])
        self._card(lay, "Movimiento", [
            self.segmented("animation", "Velocidad", ANIMATION, ["Normal", "Rápida"]),
        ])
        lay.addStretch()
        return w

    def _p_musica_y_letras(self) -> QWidget:
        w, lay = self._page("Música y letras")
        self._card(lay, "Letras", [
            self.toggle("show_lyrics", "Mostrar letras",
                        "De LRCLIB, base comunitaria. Envía artista, título, álbum y duración a lrclib.net"),
        ])
        self._card(lay, "Auriculares", [
            self.toggle("pause_on_headphones", "Pausar al quitar los auriculares",
                        "Si se desconectan unos auriculares Bluetooth, la música no sigue por los altavoces"),
        ])
        lay.addStretch()
        return w

    def _p_avisos(self) -> QWidget:
        w, lay = self._page("Avisos")
        self._card(lay, "En el notch", [
            self.toggle("notif_show", "Mostrar avisos", "Una píldora breve cuando llega algo"),
            self.toggle("notif_preview", "Vista previa del mensaje", "Apagado mantiene los mensajes privados"),
        ])
        self._card(lay, "Página Hoy", [
            self.toggle("today_page", "Mostrar página Hoy", "Avisos recientes y esta semana"),
        ])
        perm = QPushButton("Permiso de Windows")
        perm.clicked.connect(lambda: self._on_action("notif_permission"))
        self.notif_status_label = QLabel(self._notif_status())
        self.notif_status_label.setObjectName("sub")
        self.notif_status_label.setWordWrap(True)
        row = self._row("Avisos de Windows", "", perm)
        row.layout().itemAt(0).layout().addWidget(self.notif_status_label)
        self._card(lay, "Origen", [row])
        lay.addStretch()
        return w

    def _p_tareas(self) -> QWidget:
        w, lay = self._page("Tareas")
        self._card(lay, "Recordatorios", [
            self.toggle("todo_remind_start", "Cuando empieza una tarea"),
            self.toggle("todo_remind_end", "Cuando se acaba el tiempo", "Para tareas con hora de fin (HH:MM-HH:MM)"),
            self.segmented("snooze_min", "Posponer", SNOOZE, ["5 min", "10 min", "15 min"]),
        ])
        lay.addStretch()
        return w

    def _p_calendario(self) -> QWidget:
        w, lay = self._page("Calendario")
        self._card(lay, "Opciones", [
            self.segmented("week_start", "La semana empieza el", WEEK_START, ["Domingo", "Lunes"]),
            self.segmented("calendar_view", "Vista por defecto", CAL_VIEW, ["Mes", "Semana"]),
        ])
        lay.addStretch()
        return w

    def _p_pomodoro(self) -> QWidget:
        w, lay = self._page("Pomodoro")
        self._card(lay, "Duraciones", [
            self.int_stepper("pomo_focus", "Enfoque", 5, "min"),
            self.int_stepper("pomo_short", "Descanso corto", 1, "min"),
            self.int_stepper("pomo_long", "Descanso largo", 5, "min"),
        ])
        lay.addStretch()
        return w

    def _p_agua(self) -> QWidget:
        w, lay = self._page("Agua")
        reset = QPushButton("Reiniciar")
        reset.setStyleSheet("color: #ff453a;")
        reset.clicked.connect(lambda: self._on_action("water_reset"))
        self._card(lay, "Recordatorios", [
            self.toggle("water_on", "Recordatorios de agua", "Repartidos en tus horas activas"),
        ])
        self._card(lay, "Plan", [
            self.segmented("water_goal_ml", "Meta diaria", WATER_GOALS, ["1,5 L", "2 L", "2,5 L", "3 L"]),
            self.int_stepper("bottle_ml", "Tamaño de la botella", 50, "ml"),
            self.stepper("Activo desde", lambda: minutes_to_hhmm(self.s.active_from),
                         lambda d: self._set("active_from", self.s.active_from + 30 * d)),
            self.stepper("Activo hasta", lambda: minutes_to_hhmm(self.s.active_until),
                         lambda d: self._set("active_until", self.s.active_until + 30 * d)),
        ])
        self._card(lay, "Hoy", [self._row("Progreso de hoy", "", reset)])
        lay.addStretch()
        return w

    def _p_oracion(self) -> QWidget:
        w, lay = self._page("Oración")
        names = [c.name for c in prayer.CITIES]
        self._pick = {"prayer": PRAYERS[0]}

        def shift_get() -> str:
            return f"{self.s.prayer_shift[self._pick['prayer']]:+d} min"

        def shift_step(d: int) -> None:
            shifts = dict(self.s.prayer_shift)
            shifts[self._pick["prayer"]] += d
            self._set("prayer_shift", shifts)

        def pick_step(d: int) -> None:
            i = PRAYERS.index(self._pick["prayer"])
            self._pick["prayer"] = PRAYERS[(i + d) % len(PRAYERS)]

        self._card(lay, "Horarios · ángulos tipo Kemenag (20° / 18°)", [
            self.toggle("prayer_page", "Mostrar página de oración"),
            self.list_stepper("prayer_city", "Ciudad", names, "Calculado en tu PC, sin red"),
        ])
        self._card(lay, "Recordatorios", [
            self.toggle("prayer_at_time", "A la hora"),
            self.toggle("prayer_before10", "10 minutos antes"),
            self.toggle("prayer_sound", "Sonido"),
            self.toggle("prayer_pause_media", "Pausar la música a la hora de oración"),
        ])
        self._card(lay, "Ajuste fino", [
            self.stepper("Oración", lambda: self._pick["prayer"], pick_step),
            self.stepper("Desplazamiento", shift_get, shift_step),
        ])
        lay.addStretch()
        return w

    def _p_estante(self) -> QWidget:
        w, lay = self._page("Estante")
        self._card(lay, "Estante", [
            self.toggle("shelf_empty_on_start", "Empezar con el estante vacío",
                        "Los archivos de la sesión anterior se quitan al arrancar"),
        ])
        self._card(lay, "Historial del portapapeles", [
            self.toggle("clipboard_on", "Historial del portapapeles",
                        "Lo que copias, listo para volver a pegar. Ignora lo marcado como sensible"),
            self.int_stepper("clipboard_max", "Guardar hasta", 1, "elementos"),
            self.toggle("clipboard_remember", "Recordar tras reiniciar",
                        "Se guarda en texto plano solo en este PC"),
        ])
        lay.addStretch()
        return w

    def _p_hud_y_popups(self) -> QWidget:
        w, lay = self._page("HUD y popups")
        self._card(lay, "Indicadores", [
            self.toggle("hud_volume", "Volumen"),
            self.toggle("take_volume_keys", "Ocultar el aviso de volumen de Windows",
                        "Las teclas de volumen las atiende el notch (paso de 2 %)"),
            self.toggle("hide_windows_osd", "Ocultar el aviso de brillo de Windows (experimental)",
                        "Sus teclas las gestiona el portátil; el notch oculta la ventanita de Windows al aparecer"),
            self.toggle("hide_asus_osd", "Ocultar el aviso de ASUS",
                        "El cuadro de AsusOSD (Bloq Num, Bloq Mayús, brillo…); el notch muestra el suyo"),
            self.toggle("hud_brightness", "Brillo", "Solo pantallas internas que lo exponen por WMI"),
            self.toggle("hud_caps", "Bloq Mayús"),
            self.toggle("hud_numlock", "Bloq Num"),
            self.toggle("hud_language", "Idioma de entrada"),
        ])
        self._card(lay, "Popups", [
            self.toggle("pop_battery", "Batería", "Al enchufar, desenchufar y al bajar de 20 % y 10 %"),
            self.toggle("pop_wifi", "Wi-Fi", "Al conectar o perder la red"),
            self.toggle("pop_bluetooth", "Bluetooth", "Al conectar o desconectar auriculares y otros dispositivos"),
        ])
        lay.addStretch()
        return w

    def _p_acerca_de(self) -> QWidget:
        w, lay = self._page("Acerca de")
        info = QLabel(
            "mi-notch — notch propio para Windows.\n"
            "Escrito desde cero; reproduce comportamiento, no código ni recursos de otras apps.\n"
            "Todo se guarda en %LOCALAPPDATA%\\mi-notch."
        )
        info.setWordWrap(True)
        lay.addWidget(info)
        lay.addStretch()
        return w


def _slug(name: str) -> str:
    table = str.maketrans("áéíóúñ ", "aeioun_")
    return name.lower().translate(table)
