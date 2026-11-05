"""Auto-ocultar, llenado desde 0, píldora con música y portapapeles en su propia vista."""

import time

from conftest import settle

from notch.data import ClipboardHistory, time_ago
from notch.media import MediaState
from notch.state import Mode


def song(playing=True):
    return MediaState("Paper Sky", "Lumen Coast", "Summer", "Spotify.exe", playing, 30.0, 200.0,
                      time.monotonic(), True, None)


def hidden_win(make_win):
    w = make_win()
    w._set_setting("auto_hide", True)
    w._stay_until = 0
    settle(w)
    return w


# ---------------------------------------------------------------- auto-ocultar

def test_hidden_by_default_and_out_of_screen(make_win):
    w = hidden_win(make_win)
    assert w.reveal.value == 0.0
    assert w.shape_rect().bottom() < 0  # escondido por encima del borde: no tapa nada


def test_emerges_at_top_edge_and_stays_a_few_seconds(make_win, monkeypatch):
    w = hidden_win(make_win)
    monkeypatch.setattr(w, "_in_hot_zone", lambda: True)
    settle(w)
    assert w.reveal.value == 1.0 and w.shape_rect().top() == w._top()
    monkeypatch.setattr(w, "_in_hot_zone", lambda: False)
    settle(w)
    assert w.reveal.value == 1.0  # sigue visible unos segundos
    w._stay_until = time.monotonic() - 0.01
    settle(w)
    assert w.reveal.value == 0.0  # y se vuelve a esconder


def test_hud_and_cards_emerge_by_themselves(make_win, probe):
    w = hidden_win(make_win)
    probe.caps_on = True
    settle(w)
    assert w.pill_kind()[0] == "hud" and w.reveal.value == 1.0


def test_emerging_has_a_spring_not_a_jump(make_win, monkeypatch):
    w = hidden_win(make_win)
    monkeypatch.setattr(w, "_in_hot_zone", lambda: True)
    w._last_frame = time.monotonic() - 1 / 60
    w._tick()
    assert 0 < w.reveal.value < 1


def test_auto_hide_off_keeps_it_visible(win):
    assert win.reveal.value == 1.0


# ---------------------------------------------------------------- llenado desde 0

def test_ring_fills_from_zero_when_it_appears(make_win, monkeypatch):
    w = hidden_win(make_win)
    monkeypatch.setattr(w, "_in_hot_zone", lambda: True)
    w._last_frame = time.monotonic() - 1 / 60
    w._tick()
    target = w._ring_now()[0]
    assert 0 <= w.ring_fill.value < target  # empieza abajo y sube
    settle(w)
    assert abs(w.ring_fill.value - target) < 1e-6


def test_opening_refills_gauges(win):
    win.water.drink(day=time.localtime().tm_yday)
    settle(win)
    win.force_inside = True
    win.hover.mode = Mode.EXPANDED
    win._apply_mode(Mode.EXPANDED)
    assert win.water_gauge.value == 0.0 and win.ring_fill.value == 0.0  # vuelven a subir desde 0


# ---------------------------------------------------------------- música cerrada

def test_closed_music_pill_is_ring_clock_equalizer(win, probe):
    probe.media_val = song()
    settle(win)
    kind, _ = win.pill_kind()
    assert kind == "music"
    assert win.shape_w.value < 230  # no la píldora ancha con título
    win.grab()


# ---------------------------------------------------------------- portapapeles

def test_clipboard_history_keeps_times_and_old_format(tmp_path):
    h = ClipboardHistory()
    h.push("a", when=100.0)
    h.push("b", when=200.0)
    h.save(tmp_path / "c.json")
    h2 = ClipboardHistory()
    h2.load(tmp_path / "c.json")
    assert h2.items == ["b", "a"] and h2.times == {"b": 200.0, "a": 100.0}
    (tmp_path / "old.json").write_text('["x", "y"]', encoding="utf-8")
    h3 = ClipboardHistory()
    h3.load(tmp_path / "old.json")
    assert h3.items == ["x", "y"] and h3.times == {}


def test_time_ago():
    assert time_ago(None, 0) == ""
    assert time_ago(100, 130) == "ahora"
    assert time_ago(0, 125) == "hace 2 min"
    assert time_ago(0, 3 * 3600 + 5) == "hace 3 h"
    assert time_ago(0, 2 * 86400) == "hace 2 d"


def test_clipboard_has_its_own_view_on_shelf(win):
    from PySide6.QtWidgets import QApplication
    from test_ui import click, hit_ids, open_page

    win._set_setting("clipboard_on", True)
    for text in ("nusa.app/download", "Pedido #48213 enviado"):
        QApplication.clipboard().setText(text)
        win._on_clipboard()
    open_page(win, "shelf")
    assert {"sv-files", "sv-clip"} <= hit_ids(win)
    assert "s-clip-0" not in hit_ids(win)  # en la vista de archivos no hay tarjetas de texto
    click(win, "sv-clip")
    assert win.shelf_view == "clip" and {"s-clip-0", "s-clip-1"} <= hit_ids(win)
    click(win, "s-clip-1")
    assert QApplication.clipboard().text() == "nusa.app/download"
    assert win.copied_flash is not None


# ---------------------------------------------------------------- fijo sobre el escritorio

def test_fixed_over_desktop_hidden_over_windows(make_win, probe):
    w = make_win()
    w._set_setting("auto_hide", True)
    w._stay_until = 0
    probe.under = "Progman"  # solo escritorio detrás
    w._last_poll.pop("covered", None)
    settle(w)
    assert w.reveal.value == 1.0  # fijo: no tapa nada
    probe.under = "Chrome_WidgetWin_1"  # se abre una ventana debajo
    w._last_poll.pop("covered", None)
    settle(w)
    assert w.reveal.value == 0.0  # se esconde para dejar pulsar lo de detrás


def test_area_covered_rules():
    from notch.system import area_covered

    assert area_covered(["Progman", "WorkerW", "Shell_TrayWnd"]) is False
    assert area_covered(["Progman", "Chrome_WidgetWin_1"]) is True
    assert area_covered(["__self__", "__self__"]) is None  # no se puede saber: se mantiene lo anterior
    assert area_covered([None, "WorkerW"]) is False
