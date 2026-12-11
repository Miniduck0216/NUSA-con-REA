"""Pruebas de la ventana (plataforma offscreen, sistema simulado con FakeProbe)."""

import json
import time
from datetime import datetime
from pathlib import Path

import pytest
from conftest import settle

from notch.app import PANEL_H, PANEL_SCALE, PANEL_W, PILL_SIZES
from notch.battery import Battery
from notch.media import MediaState
from notch.state import Mode
from notch.timers import IDLE, SHORT_BREAK, WORK


def open_page(w, key):
    w.force_inside = True
    w.hover.mode = Mode.EXPANDED
    w._apply_mode(Mode.EXPANDED)
    keys = [p.key for p in w.pages()]
    w.go_page(keys.index(key))
    settle(w)


def hit_ids(w):
    return {i for i, _ in w._hits}


def click(w, id_, button=None):
    from PySide6.QtCore import Qt

    r = w._hit_rect(id_)
    assert r is not None, f"{id_} no está en pantalla: {sorted(hit_ids(w))}"
    w._on_action(id_, r.center(), button or Qt.LeftButton)
    settle(w)


def song(playing=True, title="Yellow", artist="Coldplay", duration=200.0, position=10.0):
    return MediaState(title, artist, "Parachutes", "Spotify.exe", playing, position, duration,
                      time.monotonic(), True, None)


# ---------------------------------------------------------------- forma y modos

def test_starts_as_pill_sized_to_its_content(win):
    assert (win.shape_w.value, win.shape_h.value) == win._target_shape()
    assert win.shape_w.value < 150  # anillo + "HH:MM" + aire, no 240 fijos
    assert win._mode is Mode.PILL


def test_window_fits_shape_when_closed(win):
    # La ventana ya no ocupa el tamaño del panel abierto cuando está cerrada.
    assert win.width() < 220 and win.height() < 60


def test_open_grows_shape_to_panel(win):
    open_page(win, "music")
    assert (win.shape_w.value, win.shape_h.value) == pytest.approx((PANEL_W * PANEL_SCALE, PANEL_H * PANEL_SCALE))
    assert win.open.value == 1.0


def test_spring_moves_smoothly_not_instantly(win):
    win.force_inside = True
    win.hover.mode = Mode.EXPANDED
    win._last_frame = time.monotonic() - 0.016
    win._tick()
    w1 = win.shape_w.value
    assert win._fit_width("status", "00:00") < w1 < PANEL_W * PANEL_SCALE  # a medio camino tras un frame
    assert win.width() >= PANEL_W * PANEL_SCALE  # la ventana crece antes que la forma


@pytest.mark.parametrize("key,expected", [
    ("music", "m-mute"), ("focus", "p-toggle"), ("water", "w-drink"),
    ("shelf", "s-zone"), ("todo", "t-add"),
])
def test_each_page_paints_its_controls(win, key, expected):
    open_page(win, key)
    assert expected in hit_ids(win)
    assert {"nav-prev", "nav-next", "dots"} <= hit_ids(win)


def test_optional_pages_follow_settings(win):
    assert [p.key for p in win.pages()] == ["music", "focus", "water", "shelf", "todo", "widgets"]
    win._set_setting("today_page", True)
    win._set_setting("prayer_page", True)
    open_page(win, "prayer")
    open_page(win, "today")
    assert len(win.pages()) == 8


def test_navigation_wraps_and_slides(win):
    open_page(win, "music")
    click(win, "nav-prev")
    assert win.page_key() == "widgets"
    win.wg_scroll.snap(win.wg_max_scroll())  # carrusel al final: la flecha ya cambia de página
    click(win, "nav-next")
    assert win.page_key() == "music"


def test_page_icon_bar_appears_on_dots_hover(win):
    open_page(win, "music")
    win._hover_id = "dots"
    win.dots_bar.set(1.0)
    win.dots_bar.snap(1.0)
    win.grab()
    assert {"bar-0", "bar-settings"} <= hit_ids(win)


# ---------------------------------------------------------------- música

def test_music_controls_disabled_without_player(win):
    open_page(win, "music")
    assert not {"m-toggle", "m-next", "m-prev", "m-seek"} & hit_ids(win)


def test_music_controls_send_commands(win, probe):
    probe.media_val = song()
    open_page(win, "music")
    click(win, "m-toggle")
    click(win, "m-next")
    click(win, "m-prev")
    assert [c[0] for c in probe.commands] == ["toggle", "next", "prev"]


def test_seek_by_clicking_progress_bar(win, probe):
    probe.media_val = song(duration=200)
    open_page(win, "music")
    r = win._hit_rect("m-seek")
    from PySide6.QtCore import QPointF

    win._on_action("m-seek", QPointF(r.left() + r.width() * 0.5, r.center().y()))
    name, arg = probe.commands[-1]
    assert name == "seek" and abs(arg - 100) < 1


def test_music_pill_when_playing(win, probe):
    probe.media_val = song()
    settle(win)
    kind, m = win.pill_kind()
    assert kind == "music" and m.title == "Yellow"
    probe.media_val = song(playing=False)
    settle(win)
    assert win.pill_kind()[0] == "status"


def test_lyrics_split_line_highlight_and_click_seek(win, probe, lyrics_payload):
    lyrics_payload["value"] = {"syncedLyrics": "[00:05.00]Look at the stars\n[00:09.00]Look how they shine"}
    probe.media_val = song(position=9.5)
    open_page(win, "music")
    click(win, "m-lyrics")
    assert win.lyrics_open and win.lyrics_split.value == 1.0
    assert "lyr-0" in hit_ids(win)
    click(win, "lyr-0")
    assert probe.commands[-1] == ("seek", 5.0)
    assert win.pill_kind()[0] == "music-lyric"
    assert win._pill_lyric(probe.media_val) == "Look how they shine"


def test_lyrics_off_never_requests(win, probe, lyrics_payload):
    win._set_setting("show_lyrics", False)
    probe.media_val = song(title="Otra")
    settle(win)
    assert win.lyrics.get(probe.media_val.key) is None


def test_mute_button(win, probe):
    open_page(win, "music")
    click(win, "m-mute")
    assert probe.muted_calls == [True]


def test_prayer_pauses_music(win, probe):
    from notch import prayer

    win._set_setting("prayer_pause_media", True)
    win._set_setting("prayer_at_time", False)
    probe.media_val = song()
    settle(win)
    times = prayer.prayer_times(prayer.city_by_name(win.settings.prayer_city), datetime.now().date(),
                                win.settings.prayer_shift)
    win._check_prayers(times["Ashar"])
    assert ("pause", None) in probe.commands
    assert win.pill_kind()[0] != "toast"  # sin aviso: el aviso a la hora está apagado


# ---------------------------------------------------------------- pomodoro y agua

def test_pomodoro_buttons(win):
    open_page(win, "focus")
    click(win, "p-toggle")
    assert win.pomo.phase == WORK and not win.pomo.paused
    click(win, "p-toggle")
    assert win.pomo.paused
    click(win, "p-short")
    assert win.pomo.phase == SHORT_BREAK
    click(win, "p-reset")
    assert win.pomo.phase == IDLE  # reiniciar = parar


def test_pomodoro_durations_follow_settings(win):
    win._set_setting("pomo_focus", 50)
    assert win.pomo.work_s == 50 * 60


def test_water_drink_and_bell(win):
    open_page(win, "water")
    click(win, "w-drink")
    assert win.water.drank_ml == win.settings.bottle_ml
    click(win, "w-bell")
    assert win.settings.water_on is True  # en los tests arranca apagado
    click(win, "w-bell")
    assert win.settings.water_on is False


# ---------------------------------------------------------------- tareas

def test_add_task_with_time_range(win, tmp_path):
    open_page(win, "todo")
    click(win, "t-add")
    assert win.task_edit.isVisible()
    win.task_edit.setText("Reunión con Ana 10:00-11:00")
    win._task_commit()
    t = win.todo.tasks[0]
    assert (t.title, t.due.hour, t.end.hour) == ("Reunión con Ana", 10, 11)
    assert not win.task_edit.isVisible()
    assert (tmp_path / "todo.json").exists()


def test_invalid_task_keeps_editor_open(win):
    open_page(win, "todo")
    click(win, "t-add")
    win.task_edit.setText("X 10:00-09:00")
    win._task_commit()
    assert win.todo.tasks == [] and win.editing_task == "add"


def test_select_edit_check_and_remove_task(win):
    from PySide6.QtCore import Qt

    win.todo.add("Comprar pan")
    open_page(win, "todo")
    click(win, "t-row-0")
    assert win.todo_sel == 0
    click(win, "t-edit")
    win.task_edit.setText("Comprar pan integral 18:30")
    win._task_commit()
    assert win.todo.tasks[0].title == "Comprar pan integral" and win.todo.tasks[0].due.hour == 18
    click(win, "t-check-0")
    assert win.todo.tasks[0].done and win.todo.progress() == (1, 1)
    click(win, "t-row-0", Qt.RightButton)
    assert win.todo.tasks == []


# ---------------------------------------------------------------- estante y portapapeles

def test_shelf_drop_shows_file_chip(win, tmp_path):
    from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
    from PySide6.QtGui import QDropEvent

    f = tmp_path / "informe.pdf"
    f.write_text("x")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f))])
    win.dropEvent(QDropEvent(QPointF(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    open_page(win, "shelf")
    assert win.shelf.paths == [f] and "s-file-0" in hit_ids(win)
    click(win, "s-file-0", Qt.RightButton)
    assert win.shelf.paths == []


def test_drag_enter_opens_shelf_page(win):
    from PySide6.QtCore import QMimeData, QPoint, Qt, QUrl
    from PySide6.QtGui import QDragEnterEvent

    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile("C:/tmp/a.txt")])
    win.dragEnterEvent(QDragEnterEvent(QPoint(1, 1), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier))
    assert win.page_key() == "shelf" and win._dragging_in


def test_shelf_kept_between_sessions_when_setting_off(make_win, tmp_path):
    keep = tmp_path / "keep.txt"
    keep.write_text("x")
    w = make_win()
    w._set_setting("shelf_empty_on_start", False)
    w.shelf.add([keep])
    w._shelf_changed()
    assert make_win().shelf.paths == [keep]


def test_clipboard_off_by_default(win):
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("secreto")
    win._on_clipboard()
    assert win.clips.items == []


def test_clipboard_chips_copy_back(win):
    from PySide6.QtWidgets import QApplication

    win._set_setting("clipboard_on", True)
    QApplication.clipboard().setText("hola mundo")
    win._on_clipboard()
    QApplication.clipboard().setText("otra cosa")
    win._on_clipboard()
    open_page(win, "shelf")
    click(win, "sv-clip")  # el portapapeles tiene su propia vista
    click(win, "s-clip-1")
    assert QApplication.clipboard().text() == "hola mundo"


def test_clipboard_remember_writes_and_forget_deletes(win, tmp_path):
    from PySide6.QtWidgets import QApplication

    win._set_setting("clipboard_on", True)
    win._set_setting("clipboard_remember", True)
    QApplication.clipboard().setText("guardado")
    win._on_clipboard()
    assert [x["text"] for x in json.loads((tmp_path / "clipboard.json").read_text(encoding="utf-8"))] == ["guardado"]
    win._set_setting("clipboard_remember", False)
    assert not (tmp_path / "clipboard.json").exists()


# ---------------------------------------------------------------- avisos

def test_notification_hides_body_by_default(win):
    win.post_notification("Mail", "Factura lista", "importe 42 €")
    kind, n = win.pill_kind()
    assert kind == "notif" and win.notif_lines(n) == ("Mail", "Factura lista", "")
    win._set_preview(True)
    assert win.notif_lines(n)[2] == "importe 42 €"


def test_notifications_off_does_not_toast(win):
    win._set_setting("notif_show", False)
    win.post_notification("Mail", "Hola")
    assert win.pill_kind()[0] == "status" and len(win.feed.items) == 1


def test_today_page_lists_notifications(win):
    win._set_setting("today_page", True)
    win.post_notification("Mail", "Hola")
    open_page(win, "today")
    assert "n-clear" in hit_ids(win)
    click(win, "n-clear")
    assert win.feed.items == []


# ---------------------------------------------------------------- HUD y tarjetas

def test_caps_lock_hud(win, probe):
    probe.caps_on = True
    settle(win)
    kind, hud = win.pill_kind()
    assert kind == "hud" and hud.label == "Bloq Mayús" and hud.value == "Activado"
    assert win.shape_w.value == PILL_SIZES["hud"][0]


def test_caps_lock_hud_respects_setting(win, probe):
    win._set_setting("hud_caps", False)
    probe.caps_on = True
    settle(win)
    assert win.pill_kind()[0] == "status"


def test_volume_hud_has_level(win, probe):
    probe.audio_val = (65, False, "Altavoces")
    win._last_poll.clear()
    settle(win)
    hud = win.pill_kind()[1]
    assert hud.label == "Volumen" and hud.level == 0.65


def test_battery_card_on_plug(win, probe):
    probe.bat = Battery(58, True)
    win._last_poll.clear()
    settle(win)
    kind, hud = win.pill_kind()
    assert kind == "card" and hud.label == "Cargando" and hud.value == "58%"
    assert (win.shape_w.value, win.shape_h.value) == PILL_SIZES["card"]


def test_wifi_card_with_ssid_and_signal(win, probe):
    probe.wifi_val = (False, None, None)
    win._request_wifi()
    settle(win)
    kind, hud = win.pill_kind()
    assert kind == "card" and hud.sub == "Desconectado" and hud.label == "SOLCA-WIFI"
    probe.wifi_val = (True, "SOLCA-WIFI", 92)
    win._request_wifi()
    settle(win)
    hud = win.pill_kind()[1]
    assert (hud.label, hud.sub, hud.right, hud.level) == ("SOLCA-WIFI", "Conectado", "bars", 0.92)


def test_bluetooth_cards(win, probe):
    probe.bt = {"Minipods"}
    win._last_poll.clear()
    settle(win)
    hud = win.pill_kind()[1]
    assert (hud.label, hud.sub, hud.right) == ("Minipods", "Conectado", "icon:headphones")
    probe.bt = set()
    win._last_poll.clear()
    settle(win)
    assert win.pill_kind()[1].sub == "Desconectado"


# ---------------------------------------------------------------- general

def test_hide_in_fullscreen(win, probe):
    probe.full = True
    win._last_poll.clear()
    win._tick()
    assert win.isHidden()
    probe.full = False
    win._last_poll.clear()
    win._tick()
    assert not win.isHidden()


def test_start_with_windows_toggle_and_failure(win, probe):
    win._set_setting("start_with_windows", True)
    assert probe.startup is True
    probe.startup_ok = False
    win._set_setting("start_with_windows", False)
    assert win.settings.start_with_windows is True
    assert win.pill_kind()[0] == "toast"


def test_minimal_notch_is_smaller(win):
    w0 = win.shape_w.value
    win._set_setting("minimal_notch", True)
    settle(win)
    assert win.shape_w.value < w0  # sin anillo y letra menor


def test_size_scales_window_and_shape(win):
    w0 = win.width()
    win._set_setting("size", "150")
    settle(win)
    assert win.width() > w0 and abs(win.shape_w.value - win._fit_width("status", win.pill_kind()[1])) < 1e-6


def test_floating_style_moves_shape_down(win):
    win._set_setting("style", "floating")
    assert win.shape_rect().top() == 8


def test_click_mode_needs_click(win):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QMouseEvent

    win._set_setting("open_on", "click")
    assert win._click_open is False
    win.mousePressEvent(QMouseEvent(QMouseEvent.MouseButtonPress, QPointF(5, 5), QPointF(5, 5),
                                    Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))
    assert win._click_open is True


def test_reminder_sound_setting(win, probe):
    win._remind("x")
    assert probe.chimes == 1
    win._set_setting("sounds", False)
    win._remind("y")
    assert probe.chimes == 1


def test_settings_persist(make_win):
    w = make_win()
    w._set_setting("ring_mode", "water")
    assert make_win().settings.ring_mode == "water"


def test_settings_window_builds_and_changes(win):
    from PySide6.QtWidgets import QCheckBox, QPushButton

    from PySide6.QtWidgets import QApplication

    win.open_settings("Agua")
    sw = win.settings_window
    QApplication.processEvents()
    # Regresión: la ventana salía en negro porque el layout no se montaba.
    assert sw.layout() is not None and sw.nav.isVisible() and sw.stack.isVisible()
    from notch.settings_window import SECTIONS

    assert sw.nav.count() == len(SECTIONS) and sw.nav.currentRow() == SECTIONS.index("Agua")
    sw.findChild(QCheckBox, "toggle_hud_caps").setChecked(False)
    assert win.settings.hud_caps is False
    sw.findChild(QPushButton, "seg_ring_mode_todo").click()
    assert win.settings.ring_mode == "todo"
    sw.close()


def test_timer_follows_monitor_refresh_and_rests_when_still(win):
    settle(win)
    win._tick()
    assert win._timer.interval() == 40  # en reposo: solo vigila el ratón
    win.show_hud(__import__("notch.hud", fromlist=["caps_hud"]).caps_hud(True))
    win._tick()
    assert 0 < win._timer.interval() <= 1000 / win._refresh_hz() + 1  # animando: un frame por refresco


def test_hud_level_animates_instead_of_jumping(win, probe):
    probe.audio_val = (80, False, "Altavoces")
    win._last_poll.clear()
    win._last_frame = time.monotonic() - 1 / 60
    win._tick()
    assert 0 < win.hud_level.value < 0.8  # la barra va subiendo, no aparece llena
    for sp in win._springs:
        sp.snap(sp.target)
    assert win.hud_level.value == 0.8


def test_pill_crossfades_between_contents(win, probe):
    probe.caps_on = True
    win._tick()
    assert win._xfade is not None and win._xfade[0] == "status"  # la hora se desvanece mientras entra el HUD
    win.grab()


def test_hud_and_cards_render_mid_animation(win, probe):
    from notch.hud import battery_popup, bluetooth_popup, wifi_popup

    for hud in (wifi_popup(True, "SOLCA-WIFI", 92), bluetooth_popup("Minipods", True),
                bluetooth_popup("Minipods", False), battery_popup(Battery(50, False), Battery(58, True))):
        win.show_hud(hud)
        for dt in (0.02, 0.15, 0.4, 1.0):
            win._overlay_t0 = time.monotonic() - dt
            win.grab()  # no debe fallar en ningún punto de la animación


def test_task_editor_has_save_cancel_and_rows_have_trash(win):
    win.todo.add("Uno")
    open_page(win, "todo")
    click(win, "t-add")
    assert {"t-save", "t-cancel"} <= hit_ids(win)
    click(win, "t-cancel")
    assert win.editing_task is None and not win.task_edit.isVisible()
    click(win, "t-row-0")
    assert "t-del-0" in hit_ids(win)
    click(win, "t-del-0")
    assert win.todo.tasks == []


def test_editing_first_task_does_not_hide_rows(win):
    win.todo.add("Primera")
    open_page(win, "todo")
    click(win, "t-row-0")
    click(win, "t-edit")
    assert win.editing_task == 0
    r_row = win._hit_rect("t-row-0")
    assert r_row.top() > win.task_edit.geometry().bottom()  # la fila queda debajo del cuadro, no tapada


def test_clicking_another_control_closes_editor(win):
    win.todo.add("Uno")
    open_page(win, "todo")
    click(win, "t-add")
    click(win, "t-check-0")
    assert win.editing_task is None and win.todo.tasks[0].done


def test_eyes_mode_renders(make_win):
    w = make_win(idle_s=300)
    assert w.pill_kind()[0] == "eyes"
    assert w.shape_h.value == PILL_SIZES["eyes"][1]
    w.grab()


def test_music_page_layout_is_large_and_has_no_title(win, probe):
    probe.media_val = song(duration=240)
    open_page(win, "music")
    k = win.k()
    bar = win._hit_rect("m-seek")
    toggle = win._hit_rect("m-toggle")
    assert bar.width() > 0.4 * win.shape_w.value  # barra ancha, no una tira junto al título
    assert toggle.height() >= 44 * k  # botón de reproducir grande
    assert toggle.center().y() > bar.center().y() + 20 * k  # controles debajo de la barra
    assert [p.title for p in win.pages()][0] == ""  # como en el diseño: sin título, solo fecha y hora


def test_lyrics_wrap_instead_of_ellipsis(win, probe, lyrics_payload):
    long = "Can we just lie here till it's all over, under the open sky tonight"
    lyrics_payload["value"] = {"syncedLyrics": f"[00:05.00]{long}\n[00:20.00]corta"}
    probe.media_val = song(position=6)
    open_page(win, "music")
    click(win, "m-lyrics")
    r0 = win._hit_rect("lyr-0")
    assert r0.height() > 36 * win.k()  # la línea larga ocupa varias filas (una fila mide ~24 px)
    assert "m-seek" in hit_ids(win)  # con letras sigue la barra de progreso
