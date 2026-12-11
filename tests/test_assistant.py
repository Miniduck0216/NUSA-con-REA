"""Pregunta (Gemini), Traducir, cálculo, OCR, calendario en las páginas, avisos que abren su app,
oración por ubicación y ajustes nuevos. Sistema simulado: sin red y sin la app abierta."""

import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from conftest import settle

from notch import ask as ask_mod
from notch import gemini, ics, prayer
from notch.settings import Settings
from notch.state import Mode

FIX = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------- oración: método por país


@pytest.mark.parametrize("country,key", [
    ("ID", "kemenag"), ("MY", "jakim"), ("SG", "singapore"), ("SA", "umm_al_qura"), ("EG", "egypt"),
    ("PK", "karachi"), ("TR", "turkey"), ("US", "isna"), ("CA", "isna"), ("AE", "dubai"), ("FR", "france"),
    ("EC", "mwl"), ("ES", "mwl"), (None, "mwl"), ("zz", "mwl"),
])
def test_method_for_country(country, key):
    assert prayer.method_for_country(country).key == key


@pytest.mark.parametrize("lat,lon,cc", [
    (-6.21, 106.85, "ID"), (1.29, 103.85, "SG"), (3.14, 101.69, "MY"), (21.42, 39.83, "SA"), (30.04, 31.24, "EG"),
    (24.86, 67.0, "PK"), (41.01, 28.98, "TR"), (40.71, -74.0, "US"), (25.2, 55.27, "AE"), (-0.18, -78.47, "EC"),
    (48.85, 2.35, "FR"), (40.42, -3.70, "ES"),
])
def test_country_from_coordinates(lat, lon, cc):
    assert prayer.country_at(lat, lon) == cc


def test_country_fallback_in_the_ocean():
    assert prayer.country_at(-40.0, -120.0, "US") == "US"
    assert prayer.country_at(-40.0, -120.0) is None


def test_methods_change_angles_and_isha_minutes():
    makkah = prayer.City("Makkah", 21.4225, 39.8262, 3)
    d = date(2026, 11, 19)
    uq = prayer.prayer_times(makkah, d, method=prayer.method_by_key("umm_al_qura"))
    assert uq["Isya"] - uq["Maghrib"] == timedelta(minutes=90)
    isna = prayer.prayer_times(makkah, d, method=prayer.method_by_key("isna"))
    mwl = prayer.prayer_times(makkah, d, method=prayer.method_by_key("mwl"))
    assert isna["Subuh"] > mwl["Subuh"]  # 15° amanece "más tarde" que 18°
    hanafi = prayer.prayer_times(makkah, d, method=prayer.method_by_key("karachi"))
    assert hanafi["Ashar"] > mwl["Ashar"]  # sombra × 2
    # Sin método: el de siempre (Kemenag), igual que antes
    jkt = prayer.city_by_name("Jakarta")
    assert prayer.prayer_times(jkt, d) == prayer.prayer_times(jkt, d, method=prayer.method_by_key("kemenag"))


def test_far_timezone_keeps_times_on_the_same_day():
    far = prayer.City("Lejos", -6.2, 106.8, -5)  # Yakarta con la hora de Ecuador
    t = prayer.prayer_times(far, date(2026, 11, 19))
    assert t["Subuh"] < t["Dzuhur"] < t["Ashar"] < t["Maghrib"] < t["Isya"]
    assert t["Dzuhur"].date() == date(2026, 11, 19)


def test_window_prayer_by_location(win):
    s = win.settings
    s.prayer_use_location = True
    s.weather_lat, s.weather_lon = 21.42, 39.83  # sin ubicación de Windows: las coordenadas propias
    win._prayer_cache.clear()
    city, method, label, country = win.prayer_setup()
    assert (label, country, method.key) == ("Tu ubicación", "SA", "umm_al_qura")
    assert "Umm al-Qura" in win.prayer_label() and "Arabia" in win.prayer_status_text()
    s.prayer_method = "mwl"
    win._prayer_cache.clear()
    assert win.prayer_setup()[1].key == "mwl"
    s.prayer_use_location = False
    s.prayer_city = "Jakarta"
    s.prayer_method = "auto"
    assert win.prayer_setup()[1].key == "kemenag" and win.prayer_setup()[2] == "Jakarta"


# ---------------------------------------------------------------- ajustes: migración y secretos


def test_old_settings_file_still_loads(tmp_path):
    old = {"size": "115", "prayer_city": "Quito", "notif_preview": True}
    (tmp_path / "settings.json").write_text(json.dumps(old), encoding="utf-8")
    s = Settings.load(tmp_path / "settings.json")
    assert (s.size, s.prayer_city, s.notif_preview) == ("115", "Quito", True)
    assert (s.gemini_key, s.gemini_model, s.ask_hotkey, s.ocr_hotkey) == ("", "gemini-2.5-flash", True, True)
    assert (s.calendar_url, s.calendar_remind_min, s.prayer_method, s.prayer_use_location) == ("", 10, "auto", False)


def test_new_settings_clamped(tmp_path):
    raw = {"prayer_method": "inventado", "calendar_remind_min": 7, "translate_target": "xx", "gemini_endpoint": "x",
           "gemini_model": "  "}
    (tmp_path / "settings.json").write_text(json.dumps(raw), encoding="utf-8")
    s = Settings.load(tmp_path / "settings.json")
    assert (s.prayer_method, s.calendar_remind_min, s.translate_target, s.gemini_endpoint) == ("auto", 10, "auto", "")
    assert s.gemini_model == "gemini-2.5-flash"


def test_secrets_round_trip_and_not_in_plain_text(tmp_path):
    s = Settings(gemini_key="AIzaSecreta123", calendar_url="https://calendar.google.com/x/private-zz/basic.ics")
    s.save(tmp_path / "settings.json")
    raw = (tmp_path / "settings.json").read_text(encoding="utf-8")
    if sys.platform == "win32":
        assert "AIzaSecreta123" not in raw and "private-zz" not in raw  # cifrados con DPAPI
    back = Settings.load(tmp_path / "settings.json")
    assert back.gemini_key == "AIzaSecreta123" and back.calendar_url.endswith("private-zz/basic.ics")


# ---------------------------------------------------------------- markdown y conversación


def test_markdown_to_html():
    h = ask_mod.md_to_html("**Hola** y *tú*\n\n- uno\n- dos `x<y`\n\n1. a\n2. b\n\n```\ncode <b>\n```\n# Título")
    assert "<b>Hola</b>" in h and "<i>tú</i>" in h
    assert "<ul><li>uno</li><li>dos <code" in h and "x&lt;y" in h and "<ol><li>a</li><li>b</li></ol>" in h
    assert "<pre" in h and "code &lt;b&gt;" in h and "<p><b>Título</b></p>" in h
    assert "<pre" in ask_mod.md_to_html("```\nsin cerrar")  # a medias, mientras llega
    assert ask_mod.md_to_html("**sin cerrar") == "<p>sin cerrar</p>"
    assert ask_mod.plain_text("**a**\n```\nb\n```") == "a\nb"


class Job:
    def __init__(self, chunks, final=("done", "STOP")):
        import queue

        self.events = queue.Queue()
        for c in chunks:
            self.events.put(("text", c))
        if final:
            self.events.put(final)
        self.cancelled = False

    def cancel(self):
        self.cancelled = True


def test_session_keeps_short_history_and_reveals_gradually():
    bodies = []
    session = ask_mod.AskSession(lambda key, ep, model, body: bodies.append(body) or Job(["Hola ", "mundo"]))
    assert session.ask("¿Hola?", "k", "aistudio", "m")
    assert session.poll() and session.turns[-1].answer == "Hola mundo" and session.turns[-1].done
    assert not session.busy
    assert session.advance(0.01) and 0 < session.reveal < len("Hola mundo")
    for _ in range(50):
        session.advance(0.05)
    assert session.reveal == len("Hola mundo")
    session.ask("¿Y tú?", "k", "aistudio", "m")
    roles = [c["role"] for c in bodies[-1]["contents"]]
    assert roles == ["user", "model", "user"]
    assert not session.ask("hola", "", "aistudio", "m") and session.notice == "nokey"


def test_session_error_and_translation():
    err = gemini.error_for(429)
    s = ask_mod.AskSession(lambda *a: Job([], ("error", err)))
    s.ask("x", "k", "aistudio", "m")
    s.poll()
    assert s.turns[-1].error.startswith("Cuota") and s.turns[-1].error_kind == "quota"
    js = '{"detected": "inglés", "translation": "Hola"}'
    t = ask_mod.AskSession(lambda *a: Job([js[:20], js[20:]]))
    t.translate("Hello", "auto", "k", "aistudio", "m")
    t.poll()
    assert (t.translation.detected, t.translation.text, t.copy_text()) == ("inglés", "Hola", "Hola")


# ---------------------------------------------------------------- ventana: Pregunta


def fake_gemini(probe, fixture="gemini_stream.txt"):
    lines = FIX.joinpath(fixture).read_bytes().splitlines(keepends=True)
    seen = []

    def stream(url, hdrs, body):
        seen.append((url, hdrs, json.loads(body)))
        yield from lines

    probe.gemini_stream = stream
    probe.gemini_sync = True
    return seen


def test_ask_opens_and_paints(win):
    win.settings.gemini_key = "AIzaX"
    win.open_ask()
    settle(win)
    assert win.ask_open and win._mode is Mode.EXPANDED
    ids = {i for i, _ in win._hits}
    assert {"ask-mode-ask", "ask-mode-tr", "ask-close"} <= ids
    assert win.ask_edit.isVisible()
    tw, th = win._target_shape()
    assert th < 130 * win.base_k()  # vacío: panel bajo, crece con la respuesta


def test_ask_streams_answer_from_fixture(win, probe):
    seen = fake_gemini(probe)
    win.settings.gemini_key = "AIzaX"
    win.open_ask()
    h0 = win._target_shape()[1]
    win.ask_edit.setText("hola")
    win._ask_submit()
    settle(win)
    assert win.ask.turns[-1].answer == "Hola, soy **Gemini**. ¿En qué te ayudo?"
    assert win.ask_edit.text() == ""  # el campo se vacía; ↑ recupera la pregunta
    win.ask_edit.recall.emit()
    assert win.ask_edit.text() == "hola"
    for _ in range(40):
        win._last_frame -= 0.05
        win._tick()
    settle(win)
    assert win._target_shape()[1] > h0  # el panel creció con la respuesta
    assert "ask-copy" in {i for i, _ in win._hits}
    url, hdrs, body = seen[0]
    assert "AIzaX" not in url and hdrs["x-goog-api-key"] == "AIzaX"
    win._on_action("ask-copy", win._hit_rect("ask-copy").center())
    from PySide6.QtWidgets import QApplication

    assert QApplication.clipboard().text() == "Hola, soy Gemini. ¿En qué te ayudo?"


def test_ask_safety_message_paints(win, probe):
    fake_gemini(probe, "gemini_safety.txt")
    win.settings.gemini_key = "AIzaX"
    win.open_ask()
    win.ask_edit.setText("algo")
    win._ask_submit()
    settle(win)
    assert "seguridad" in win.ask.turns[-1].error
    win.ask.reveal = 999
    win.grab()


def test_ask_without_network_or_key(win):
    win.open_ask()
    settle(win)
    assert "ask-settings" in {i for i, _ in win._hits}  # sin clave: botón para ir a Ajustes
    win.settings.gemini_key = "AIzaX"
    win.ask_edit.setText("hola")
    win._ask_submit()  # el sistema falso no tiene red
    for _ in range(50):
        if not win.ask.busy:
            break
        time.sleep(0.01)
        win.ask.poll()
    assert "Sin conexión" in win.ask.turns[-1].error
    settle(win)


def test_tab_toggles_translate_and_translates(win, probe):
    win.settings.gemini_key = "AIzaX"
    js = '{"detected": "inglés", "translation": "El zorro"}'
    probe.gemini_stream = lambda url, hdrs, body: iter([f"data: {json.dumps({'candidates': [{'content': {'parts': [{'text': js}]}, 'finishReason': 'STOP'}]})}\n\n".encode()])
    probe.gemini_sync = True
    win.open_ask()
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent

    win.ask_edit.event(QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier))
    assert win.ask.mode == "translate"
    win.ask_edit.setText("The fox")
    win._ask_submit()
    settle(win)
    tr = win.ask.translation
    assert (tr.detected, tr.text, tr.source) == ("inglés", "El zorro", "The fox")
    ids = {i for i, _ in win._hits}
    assert {"ask-tgt-prev", "ask-tgt-next"} <= ids
    win._on_action("ask-tgt-next", win._hit_rect("ask-tgt-next").center())
    assert win.settings.translate_target == "es"
    win.ask_edit.event(QKeyEvent(QEvent.KeyPress, Qt.Key_Backtab, Qt.ShiftModifier))
    assert win.ask.mode == "ask"


def test_calc_is_instant_and_enter_copies(win):
    from PySide6.QtWidgets import QApplication

    win.open_ask()
    win.ask_edit.setText("(2+3)*4 =")
    assert win.ask_calc is not None and win.ask_calc.shown == "20"
    settle(win)
    assert "ask-calc-copy" in {i for i, _ in win._hits}
    win._ask_submit()
    assert QApplication.clipboard().text() == "20" and not win.ask.turns  # no se envió a Gemini
    win.ask_edit.setText("100usd to idr=")
    win.rates._cache = {"rates": calc_rates(), "fetched": time.time(), "requested": time.time()}
    win._ask_text_changed(win.ask_edit.text())
    assert win.ask_calc.value == "1585000"
    settle(win)


def calc_rates():
    from notch import calc

    return calc.parse_rates(FIX.joinpath("rates_usd.json").read_bytes())


def test_escape_closes_ask(win):
    win.open_ask()
    win.ask_edit.escaped.emit()
    assert not win.ask_open and not win.ask_edit.isVisible()
    settle(win)
    assert win._mode is Mode.PILL


# ---------------------------------------------------------------- OCR


def test_ocr_result_goes_to_clipboard(win, probe):
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication

    probe.ocr_recognize = lambda img: "Total: 42,50 €\nGracias"
    img = QImage(40, 20, QImage.Format_ARGB32)
    img.fill(0xffffffff)
    win._ocr_picked(img)
    for _ in range(200):
        win._ocr_poll()
        if win._ocr_job is None:
            break
        time.sleep(0.01)
    assert QApplication.clipboard().text() == "Total: 42,50 €\nGracias"
    kind, hud = win.pill_kind()
    assert kind == "card" and hud.label == "Texto copiado" and "42,50" in hud.sub
    settle(win)


def test_ocr_cancel_and_helpers():
    from PySide6.QtCore import QPointF

    from notch import ocr

    r = ocr.selection_rect(QPointF(50, 40), QPointF(10, 5))
    assert (r.left(), r.top(), r.width(), r.height()) == (10, 5, 40, 35)
    assert ocr.upscale_factor(300, 40) == 3 and ocr.upscale_factor(800, 150) == 2 and ocr.upscale_factor(900, 400) == 1
    assert ocr.upscale_factor(9000, 50, 10000) == 1
    assert ocr.join_lines([" hola ", "", "mundo"]) == "hola\nmundo"


def test_ocr_overlay_paints(app):
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QGuiApplication, QPixmap

    from notch.ocr import ScreenOverlay

    sc = QGuiApplication.primaryScreen()
    shot = QPixmap(200, 120)
    shot.fill()
    ov = ScreenOverlay(sc, shot)
    ov.start, ov.cur = QPointF(10, 10), QPointF(80, 60)
    ov.grab()
    ov.close()


# ---------------------------------------------------------------- calendario en Tareas y Widgets


def add_events(win):
    now = datetime.now().replace(second=0, microsecond=0)
    win.settings.calendar_url = "https://example.com/c.ics"
    win.calendar.events = [
        ics.CalEvent("Reunión", now + timedelta(minutes=10), now + timedelta(minutes=70), uid="r"),
        ics.CalEvent("Feriado", now.replace(hour=0, minute=0), now.replace(hour=0, minute=0) + timedelta(days=1), True),
    ]
    return now


def test_calendar_events_in_todo_widgets_and_reminder(win, probe):
    from test_ui import open_page

    add_events(win)
    win.settings.hidden_pages = []
    open_page(win, "todo")
    assert [e.title for e in win.todo_events()] == ["Feriado", "Reunión"]
    open_page(win, "widgets")
    from notch.pages import week_summary

    assert week_summary(win, datetime.now())[1][0] == "Reunión"
    win.settings.calendar_view = "week"
    open_page(win, "today")
    win.settings.calendar_view = "month"
    open_page(win, "today")
    win._overlay = None
    win._calendar_tick(datetime.now())
    kind, hud = win.pill_kind()
    assert kind == "card" and hud.label == "Reunión" and hud.sub.startswith("En 10 min")
    win._overlay = None
    win._calendar_tick(datetime.now())
    assert win.pill_kind()[0] != "card"  # una sola vez


def test_calendar_status_text(win):
    assert "Sin calendario" in win.calendar_status_text()
    win.settings.calendar_url = "nada"
    assert "URL" in win.calendar_status_text()


# ---------------------------------------------------------------- avisos: clic abre la app


def test_notification_pill_click_opens_app(win, probe):
    opened = []
    probe.activate_app = lambda aumid, app: opened.append((aumid, app))
    win.settings.notif_preview = True
    win.feed.preview = True
    win.post_notification("WhatsApp", "Andrea", "¿Vienes?", aumid="5319275A.WhatsAppDesktop_x!App")
    settle(win)
    win._xfade = None  # fundido de entrada ya terminado: el aviso se puede pulsar
    win.grab()
    assert "notif-open" in {i for i, _ in win._hits}
    win._on_action("notif-open", win._hit_rect("notif-open").center())
    assert opened == [("5319275A.WhatsAppDesktop_x!App", "WhatsApp")]
    assert win.pill_kind()[0] != "notif"


def test_today_rows_open_app(win, probe):
    from test_ui import open_page

    opened = []
    probe.activate_app = lambda aumid, app: opened.append(app)
    win.post_notification("Teams", "Hola", aumid="MSTeams_x!App")
    win.settings.hidden_pages = []
    open_page(win, "today")
    win._on_action("n-open-0", win._hit_rect("n-open-0").center())
    assert opened == ["Teams"]


def test_window_matching_for_activation():
    from notch.appactivate import WinInfo, best_window

    wins = [WinInfo(1, "chrome.exe", "Google - Chrome"), WinInfo(2, "", "WhatsApp", "5319275A.WhatsAppDesktop_x!App"),
            WinInfo(3, "discord.exe", "#general - Discord"), WinInfo(4, "olk.exe", "Bandeja de entrada - Outlook")]
    assert best_window("5319275A.WhatsAppDesktop_x!App", "WhatsApp", wins) == 2
    assert best_window("com.squirrel.Discord.Discord", "Discord", wins) == 3
    assert best_window("Microsoft.OutlookForWindows_x!Microsoft.OutlookforWindows", "Outlook", wins) == 4
    assert best_window("", "Spotify", wins) is None


# ---------------------------------------------------------------- ventana de ajustes


def test_settings_sections_and_key_check(win):
    calls = []

    def check(key, model, vertex):
        calls.append((key, model, vertex))
        return gemini.KeyCheck(True, "Clave válida · Vertex AI (Google Cloud)", "vertex", "gemini-2.5-flash",
                               ["gemini-2.5-flash"])

    win.open_settings("Pregunta")
    sw = win.settings_window
    sw._gemini_check = check
    sw.check_sync = True
    from PySide6.QtWidgets import QApplication

    sw.key_edit.setText("AIzaNueva")
    sw._key_changed("AIzaNueva", now=True)
    QApplication.processEvents()
    assert calls[-1][0] == "AIzaNueva" and win.settings.gemini_key == "AIzaNueva"
    assert sw.key_status.text().startswith("✓") and win.settings.gemini_endpoint == "vertex"
    for name in ("Pregunta", "OCR", "Calendario", "Oración"):
        sw.show_section(name)
        sw.grab()
    sw.close()


def test_key_field_is_password_with_show_toggle(win):
    from PySide6.QtWidgets import QLineEdit, QPushButton

    win.open_settings("Pregunta")
    sw = win.settings_window
    edit = sw.findChild(QLineEdit, "gemini_key")
    show = sw.findChild(QPushButton, "gemini_key_show")
    assert edit.echoMode() == QLineEdit.Password
    show.click()
    assert edit.echoMode() == QLineEdit.Normal and show.text() == "Ocultar"
    url = sw.findChild(QLineEdit, "calendar_url")
    assert url.echoMode() == QLineEdit.Password
    sw.close()


# ---------------------------------------------------------------- atajos de respaldo (gancho)


def test_combo_fallback_classification():
    from notch.keyhook import VK_Q, VK_T, classify_combo

    both = {"ask", "ocr"}
    assert classify_combo(VK_Q, True, False, True, True, False, both) == ("hotkey-ask", True)
    assert classify_combo(VK_Q, False, False, True, True, False, both) == (None, True)  # se traga al soltar
    assert classify_combo(VK_T, True, False, True, True, False, both) == ("hotkey-ocr", True)
    assert classify_combo(0x20, True, False, True, True, False, both) == (None, False)  # Ctrl+Alt+Espacio ya no
    assert classify_combo(VK_Q, True, False, True, False, False, both) == (None, False)  # falta Alt
    assert classify_combo(VK_Q, True, False, True, True, True, both) == (None, False)  # con Mayús: no
    assert classify_combo(VK_Q, True, False, True, True, False, {"ocr"}) == (None, False)  # no se pidió
    assert classify_combo(VK_Q, True, True, True, True, False, both) == (None, False)  # inyectada


def test_hook_event_opens_ask(win):
    win._on_key_event("hotkey-ask")
    win._drain_keys()
    assert win.ask_open
    focused = win.isActiveWindow() and win.ask_edit.hasFocus()
    win._on_hotkey("ask")  # el mismo atajo con el campo activo lo cierra; si no tenía el foco, lo enfoca
    assert win.ask_open is not focused
