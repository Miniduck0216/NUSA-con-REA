"""Ventana de ajustes: barra lateral con secciones y filas (interruptor, selector, contador)."""

from __future__ import annotations

import threading
from typing import Callable

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import prayer
from .gemini import LANGS
from .pages import PAGE_NAMES
from .settings import (
    ANIMATION,
    CAL_VIEW,
    OPEN_ON,
    PAGE_TOGGLES,
    PRAYER_METHODS,
    PRAYERS,
    REMIND_MIN,
    RING_MODES,
    SIZES,
    SNOOZE,
    STYLES,
    TRANSLATE_TARGETS,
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
QPushButton#move { border-radius: 13px; min-width: 26px; max-width: 26px; padding: 4px; }
QPushButton:disabled { color: #48484a; }
QDoubleSpinBox { background: #2c2c2e; border: 0; border-radius: 7px; padding: 4px 8px; min-width: 80px; }
QLineEdit { background: #2c2c2e; border: 0; border-radius: 7px; padding: 5px 8px; selection-background-color: #5e5ce6; }
QComboBox { background: #2c2c2e; border: 0; border-radius: 7px; padding: 4px 8px; min-width: 190px; }
QComboBox QAbstractItemView { background: #2c2c2e; selection-background-color: #5e5ce6; }
QLabel#ok { color: #30d158; font-size: 11px; }
QLabel#err { color: #ff6961; font-size: 11px; }
QCheckBox::indicator { width: 40px; height: 22px; border-radius: 11px; background: #3a3a3c; }
QCheckBox::indicator:checked { background: #30d158; }
"""

SECTIONS = [
    "General", "Anillo de estado", "Pantalla", "Apariencia", "Páginas", "Música y letras", "Avisos",
    "Pregunta", "OCR", "Tareas", "Calendario", "Pomodoro", "Agua", "Oración", "Widgets", "Estante", "HUD y popups", "Acerca de",
]
CITY_AUTO, CITY_CUSTOM = "auto", "custom"
REMIND_LABELS = {0: "No avisar", 5: "5 min antes", 10: "10 min antes", 15: "15 min antes", 30: "30 min antes",
                 60: "1 hora antes"}


def target_name(code: str) -> str:
    return "Automático" if code == "auto" else LANGS.get(code, code).capitalize()


def method_name(key: str) -> str:
    return "Automático (según el país)" if key == "auto" else prayer.method_by_key(key).name


class _Bridge(QObject):
    """Lleva el resultado de un hilo (comprobar la clave) al hilo de la interfaz."""

    checked = Signal(int, object)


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
        weather_status: Callable[[], str] = lambda: "",
        gemini_check: Callable | None = None,
        calendar_status: Callable[[], str] = lambda: "",
        prayer_status: Callable[[], str] = lambda: "",
    ) -> None:
        super().__init__(None, Qt.Window)
        self._notif_status = notif_status
        self._weather_status = weather_status
        self._gemini_check = gemini_check
        self._calendar_status = calendar_status
        self._prayer_status = prayer_status
        self._bridge = _Bridge()
        self._bridge.checked.connect(self._check_done)
        self._check_seq = 0
        self.check_sync = False  # tests: comprobar la clave sin hilo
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
        if key in PAGE_TOGGLES.values():  # Hoy, Oración y Widgets también están en la lista de páginas
            self._sync_page_checks()
        if key.startswith("weather_") and hasattr(self, "weather_status_label"):
            self.weather_status_label.setText(self._weather_status())
        if key.startswith(("prayer_", "weather_")) and hasattr(self, "prayer_status_label"):
            self.prayer_status_label.setText(self._prayer_status())
        if key.startswith("calendar_") and hasattr(self, "calendar_status_label"):
            self.calendar_status_label.setText(self._calendar_status())
        if key == "gemini_vertex" and hasattr(self, "key_status"):
            self.s.gemini_endpoint = ""
            self._key_changed(self.s.gemini_key, save=False)

    def choice_stepper(self, key: str, title: str, values: list, label: Callable[[object], str],
                       sub: str = "") -> QWidget:
        """Como list_stepper, pero con un nombre legible para cada valor."""
        def step(d: int) -> None:
            cur = getattr(self.s, key)
            i = values.index(cur) if cur in values else 0
            self._set(key, values[(i + d) % len(values)])

        row = self.stepper(title, lambda: label(getattr(self.s, key)), step, sub)
        lbl = row.findChildren(QLabel)[-1]
        lbl.setMinimumWidth(200)
        return row

    def secret_field(self, key: str, placeholder: str, name: str, on_commit: Callable[[str], None]) -> QWidget:
        """Campo oculto (tipo contraseña) con botón Mostrar/Ocultar."""
        box = QWidget()
        box.setObjectName("row")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        edit = QLineEdit(getattr(self.s, key))
        edit.setObjectName(name)
        edit.setEchoMode(QLineEdit.Password)
        edit.setPlaceholderText(placeholder)
        edit.setMinimumWidth(300)
        show = QPushButton("Mostrar")
        show.setObjectName(name + "_show")
        show.setCheckable(True)

        def toggle(on: bool) -> None:
            edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
            show.setText("Ocultar" if on else "Mostrar")

        show.toggled.connect(toggle)
        edit.editingFinished.connect(lambda: on_commit(edit.text()))
        h.addWidget(edit, 1)
        h.addWidget(show)
        return box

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
        self._card(lay, "Cabecera del panel", [
            self.toggle("show_date", "Fecha", "Día y mes junto al anillo"),
            self.toggle("show_clock", "Hora"),
        ])
        lay.addStretch()
        return w

    # ---- páginas: orden y visibilidad

    def _p_paginas(self) -> QWidget:
        w, lay = self._page("Páginas")
        self._pages_box = QWidget()
        self._pages_box.setObjectName("row")
        self._pages_lay = QVBoxLayout(self._pages_box)
        self._pages_lay.setContentsMargins(0, 0, 0, 0)
        self._pages_lay.setSpacing(0)
        self._card(lay, "Orden y visibilidad", [
            self._row("Páginas del notch", "Sube o baja para cambiar el orden; la casilla las muestra u oculta", None),
            self._pages_box,
        ])
        self._fill_pages()
        lay.addStretch()
        return w

    def _fill_pages(self) -> None:
        while self._pages_lay.count():
            item = self._pages_lay.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        order = self.s.page_order
        for i, key in enumerate(order):
            row = QWidget()
            row.setObjectName("row")
            h = QHBoxLayout(row)
            h.setContentsMargins(0, 4, 0, 4)
            cb = QCheckBox()
            cb.setObjectName(f"page_show_{key}")
            cb.setChecked(self.s.page_visible(key))
            cb.toggled.connect(lambda v, k=key: self._page_visible(k, v))
            h.addWidget(cb)
            h.addSpacing(8)
            h.addWidget(QLabel(PAGE_NAMES.get(key, key)), 1)
            for d, text, name in ((-1, "↑", "up"), (1, "↓", "down")):
                b = QPushButton(text)
                b.setObjectName(f"page_{name}_{key}")
                b.setFixedWidth(30)
                b.setEnabled(0 <= i + d < len(order))
                b.clicked.connect(lambda _c=False, k=key, dd=d: self._page_move(k, dd))
                h.addWidget(b)
            self._pages_lay.addWidget(row)

    def _page_visible(self, key: str, visible: bool) -> None:
        self.s.set_page_visible(key, visible)
        self.s.clamp()
        self._on_change("hidden_pages")
        self._sync_page_checks()

    def _page_move(self, key: str, d: int) -> None:
        order = list(self.s.page_order)
        i = order.index(key)
        j = i + d
        if not 0 <= j < len(order):
            return
        order[i], order[j] = order[j], order[i]
        self._set("page_order", order)
        QTimer.singleShot(0, self._fill_pages)  # el botón pulsado aún está en uso: se rehace después

    def _sync_page_checks(self) -> None:
        """Las casillas de la lista y los interruptores de Hoy, Oración y Widgets dicen lo mismo."""
        for key in self.s.page_order:
            cb = self.findChild(QCheckBox, f"page_show_{key}")
            if cb is not None and cb.isChecked() != self.s.page_visible(key):
                cb.blockSignals(True)
                cb.setChecked(self.s.page_visible(key))
                cb.blockSignals(False)
        for attr in PAGE_TOGGLES.values():
            cb = self.findChild(QCheckBox, "toggle_" + attr)
            if cb is not None and cb.isChecked() != bool(getattr(self.s, attr)):
                cb.blockSignals(True)
                cb.setChecked(bool(getattr(self.s, attr)))
                cb.blockSignals(False)

    # ---- widgets y clima

    def _p_widgets(self) -> QWidget:
        w, lay = self._page("Widgets")
        self._card(lay, "Página Widgets", [
            self.toggle("widgets_page", "Mostrar página Widgets", "Esta semana, batería y clima en tarjetas"),
        ])
        cities = [CITY_AUTO] + [c.name for c in prayer.CITIES] + [CITY_CUSTOM]
        labels = {CITY_AUTO: "Automática (Windows)", CITY_CUSTOM: "Coordenadas"}

        def city_step(d: int) -> None:
            cur = self.s.weather_city
            i = cities.index(cur) if cur in cities else 0
            self._set("weather_city", cities[(i + d) % len(cities)])

        coords = QWidget()
        coords.setObjectName("row")
        ch = QHBoxLayout(coords)
        ch.setContentsMargins(0, 0, 0, 0)
        self.lat_box, self.lon_box = QDoubleSpinBox(), QDoubleSpinBox()
        for box, key, lim, name in ((self.lat_box, "weather_lat", 90, "Lat."),
                                    (self.lon_box, "weather_lon", 180, "Lon.")):
            box.setRange(-lim, lim)
            box.setDecimals(2)  # la API solo recibe 2 decimales
            box.setSingleStep(0.01)
            box.setButtonSymbols(QDoubleSpinBox.NoButtons)  # se escribe o se usa la rueda
            box.setValue(getattr(self.s, key))
            box.setObjectName("spin_" + key)
            box.editingFinished.connect(lambda b=box, k=key: self._set_coord(k, b.value()))
            ch.addWidget(QLabel(name))
            ch.addWidget(box)
        loc = QPushButton("Permiso de ubicación")
        loc.clicked.connect(lambda: self._on_action("location_permission"))
        self.weather_status_label = QLabel(self._weather_status())
        self.weather_status_label.setObjectName("sub")
        self.weather_status_label.setWordWrap(True)
        status = self._row("Estado", "", loc)
        status.layout().itemAt(0).layout().addWidget(self.weather_status_label)
        self._card(lay, "Clima · MET Norway (api.met.no)", [
            self.toggle("weather_on", "Clima", "Envía solo coordenadas redondeadas (≈ 1 km). Como mucho una "
                        "petición cada 30 min; sin red se ve lo último guardado"),
            self.stepper("Ubicación", lambda: labels.get(self.s.weather_city, self.s.weather_city), city_step,
                         "Automática usa la ubicación de Windows si está permitida"),
            self._row("Coordenadas propias", "Para «Coordenadas», o si Windows no da la ubicación", coords),
            status,
        ])
        lay.addStretch()
        return w

    def _set_coord(self, key: str, value: float) -> None:
        if round(getattr(self.s, key), 2) == round(value, 2):
            return
        if self.s.weather_city != CITY_AUTO:
            self.s.weather_city = CITY_CUSTOM  # escribir coordenadas es elegirlas
        self._set(key, value)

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

    def _p_pregunta(self) -> QWidget:
        w, lay = self._page("Pregunta")
        self.key_box = self.secret_field("gemini_key", "Pega aquí tu clave", "gemini_key",
                                         lambda t: self._key_changed(t, now=True))
        self.key_edit = self.key_box.findChild(QLineEdit, "gemini_key")
        self._key_timer = QTimer(self)
        self._key_timer.setSingleShot(True)
        self._key_timer.setInterval(700)
        self._key_timer.timeout.connect(lambda: self._key_changed(self.key_edit.text(), now=True))
        self.key_edit.textChanged.connect(lambda _t: self._key_timer.start())  # al pegarla se comprueba sola
        self.key_status = QLabel("Sin clave" if not self.s.gemini_key else "Clave guardada")
        self.key_status.setObjectName("sub")
        self.key_status.setWordWrap(True)
        key_row = self._row("Clave de Gemini",
                            "Gratis en aistudio.google.com → Get API key. Solo se envía a Google (en una cabecera, "
                            "nunca en la URL) y se guarda cifrada en este PC", None)
        key_row.layout().itemAt(0).layout().addWidget(self.key_status)
        self.model_box = QComboBox()
        self.model_box.setObjectName("gemini_model")
        self.model_box.setEditable(True)
        self.model_box.addItem(self.s.gemini_model)
        self.model_box.setCurrentText(self.s.gemini_model)
        self.model_box.lineEdit().editingFinished.connect(self._model_changed)
        self.model_box.activated.connect(lambda _i: self._model_changed())
        self._card(lay, "Gemini", [
            key_row, self.key_box,
            self.toggle("gemini_vertex", "Clave de Google Cloud (Vertex AI)",
                        "Marca esto si tu clave es de un proyecto de Google Cloud; si no, se detecta al comprobarla"),
            self._row("Modelo", "Si el elegido no existe para tu clave, se usa el flash estable más nuevo",
                      self.model_box),
        ])
        self._card(lay, "Atajo", [
            self.toggle("ask_hotkey", "Ctrl+Alt+Q abre Pregunta",
                        "Enter envía · Esc cierra · Tab cambia a Traducir · termina en = para calcular sin Gemini"),
        ])
        self._card(lay, "Traducir", [
            self.choice_stepper("translate_target", "Idioma de destino", TRANSLATE_TARGETS, target_name,
                                "Automático: español, o inglés si el texto ya está en español"),
        ])
        lay.addStretch()
        if self.s.gemini_key:
            QTimer.singleShot(0, lambda: self._key_changed(self.s.gemini_key, now=True, save=False))
        return w

    def _model_changed(self) -> None:
        name = self.model_box.currentText().strip()
        if name and name != self.s.gemini_model:
            self._set("gemini_model", name)

    def _key_changed(self, text: str, now: bool = False, save: bool = True) -> None:
        text = text.strip()
        if save and text != self.s.gemini_key:
            if text != self.s.gemini_key:
                self.s.gemini_endpoint = ""  # otra clave: hay que volver a detectar dónde funciona
            self._set("gemini_key", text)
        self._check_seq += 1
        seq = self._check_seq
        if not text:
            self._status(self.key_status, "Sin clave", None)
            return
        if self._gemini_check is None:
            return
        self._status(self.key_status, "Comprobando…", None)
        args = (text, self.s.gemini_model, self.s.gemini_vertex)

        def work():
            try:
                res = self._gemini_check(*args)
            except Exception as e:  # noqa: BLE001
                res = e
            self._bridge.checked.emit(seq, res)

        if self.check_sync:
            work()
        else:
            threading.Thread(target=work, name="mi-notch-clave", daemon=True).start()

    def _check_done(self, seq: int, res) -> None:
        if seq != self._check_seq:
            return  # llegó tarde: ya se escribió otra clave
        ok = bool(getattr(res, "ok", False))
        msg = getattr(res, "message", "No pude comprobar la clave")
        self._status(self.key_status, ("✓ " if ok else "") + msg, ok)
        if not ok:
            return
        if res.endpoint and res.endpoint != self.s.gemini_endpoint:
            self._set("gemini_endpoint", res.endpoint)
        if res.model and res.model != self.s.gemini_model:
            self._set("gemini_model", res.model)
        names = list(dict.fromkeys([self.s.gemini_model] + list(res.models)))
        self.model_box.blockSignals(True)
        self.model_box.clear()
        self.model_box.addItems(names)
        self.model_box.setCurrentText(self.s.gemini_model)
        self.model_box.blockSignals(False)

    @staticmethod
    def _status(label: QLabel, text: str, ok: bool | None) -> None:
        label.setText(text)
        label.setObjectName("sub" if ok is None else "ok" if ok else "err")
        label.style().unpolish(label)
        label.style().polish(label)

    def _p_ocr(self) -> QWidget:
        w, lay = self._page("OCR")
        from .ocr import ocr_languages

        langs = ocr_languages()
        more = QPushButton("Idiomas de Windows")
        more.clicked.connect(lambda: self._on_action("ocr_languages"))
        self._card(lay, "Copiar texto de la pantalla", [
            self.toggle("ocr_hotkey", "Ctrl+Alt+T",
                        "Elige una zona con el ratón (Esc cancela). El texto se lee en tu PC con el OCR de Windows, "
                        "sin red, y queda en el portapapeles"),
            self._row("Idiomas de OCR instalados", ", ".join(langs) if langs else
                      "Ninguno: añade un idioma con «Reconocimiento óptico de caracteres» en Windows", more),
        ])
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
        url_box = self.secret_field("calendar_url", "https://calendar.google.com/calendar/ical/…/basic.ics",
                                    "calendar_url", self._calendar_url_changed)
        refresh = QPushButton("Actualizar")
        refresh.clicked.connect(self._calendar_refresh)
        self.calendar_status_label = QLabel(self._calendar_status())
        self.calendar_status_label.setObjectName("sub")
        self.calendar_status_label.setWordWrap(True)
        status = self._row("Estado", "", refresh)
        status.layout().itemAt(0).layout().addWidget(self.calendar_status_label)
        self._card(lay, "Google Calendar u otro calendario (iCal)", [
            self._row("Dirección secreta en formato iCal",
                      "Google Calendar → Configuración → tu calendario → Integrar el calendario. Es privada: "
                      "se guarda cifrada y no se escribe en ningún registro. Vale cualquier URL .ics", None),
            url_box,
            self.choice_stepper("calendar_remind_min", "Aviso en el notch", REMIND_MIN,
                                lambda v: REMIND_LABELS.get(v, f"{v} min antes")),
            status,
        ])
        lay.addStretch()
        return w

    def _calendar_url_changed(self, text: str) -> None:
        if text.strip() != self.s.calendar_url:
            self._set("calendar_url", text.strip())
            QTimer.singleShot(1500, lambda: self.calendar_status_label.setText(self._calendar_status()))

    def _calendar_refresh(self) -> None:
        self._on_action("calendar_refresh")
        self.calendar_status_label.setText(self._calendar_status())
        QTimer.singleShot(2000, lambda: self.calendar_status_label.setText(self._calendar_status()))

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

        loc = QPushButton("Permiso de ubicación")
        loc.clicked.connect(lambda: self._on_action("location_permission"))
        self.prayer_status_label = QLabel(self._prayer_status())
        self.prayer_status_label.setObjectName("sub")
        self.prayer_status_label.setWordWrap(True)
        status = self._row("Ahora se calcula para", "", loc)
        status.layout().itemAt(0).layout().addWidget(self.prayer_status_label)
        self._card(lay, "Horarios · calculados en tu PC, sin red", [
            self.toggle("prayer_page", "Mostrar página de oración"),
            self.toggle("prayer_use_location", "Usar mi ubicación",
                        "Ubicación de Windows (o las coordenadas de Widgets) y la hora del PC. Si no hay, la ciudad"),
            self.list_stepper("prayer_city", "Ciudad", names, "Alternativa si no usas tu ubicación"),
            self.choice_stepper("prayer_method", "Método de cálculo", PRAYER_METHODS, method_name,
                                "Automático elige el habitual del país (Kemenag, MWL, ISNA, Umm al-Qura…)"),
            status,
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
