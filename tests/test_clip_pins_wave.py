"""Copiados fijados en el Estante y mano del saludo de la mascota."""

import json
import time

from conftest import settle

from notch.data import ClipboardHistory


# ---------------------------------------------------------------- fijados: lógica

def test_pinned_go_first_and_stay_there():
    h = ClipboardHistory()
    for x in ("a", "b", "c"):
        h.push(x)
    assert h.items == ["c", "b", "a"]
    assert h.toggle_pin("a") is True
    assert h.items == ["a", "c", "b"]
    h.push("d")  # lo nuevo entra detrás de los fijados
    assert h.items == ["a", "d", "c", "b"]
    h.push("a", when=5.0)  # copiar otra vez un fijado no lo mueve, solo cambia su hora
    assert h.items[0] == "a" and h.times["a"] == 5.0
    h.toggle_pin("c")  # el último fijado pasa a ser el primero
    assert h.items == ["c", "a", "d", "b"]
    assert h.view(pinned_only=True) == ["c", "a"]
    assert h.toggle_pin("c") is False  # al desfijar, primero de los no fijados
    assert h.items == ["a", "c", "d", "b"]
    assert not h.toggle_pin("no existe")


def test_pinned_do_not_count_for_the_limit():
    h = ClipboardHistory(max_items=2)
    for x in ("a", "b"):
        h.push(x)
    h.toggle_pin("a")
    h.toggle_pin("b")
    for x in ("c", "d", "e"):
        h.push(x)
    assert h.items == ["b", "a", "e", "d"]  # 2 fijados + 2 sin fijar
    h.set_max(1)
    assert h.items == ["b", "a", "e"]
    h.toggle_pin("a")  # desfijar puede dejar fuera al más viejo de los no fijados
    assert h.items == ["b", "a"] and "e" not in h.times


def test_clear_keeps_pinned():
    h = ClipboardHistory()
    for x in ("a", "b", "c"):
        h.push(x, when=1.0)
    h.toggle_pin("b")
    h.clear()
    assert h.items == ["b"] and h.times == {"b": 1.0}


def test_pins_saved_apart_from_history(tmp_path):
    h = ClipboardHistory()
    for i, x in enumerate(("a", "b", "c")):
        h.push(x, when=float(i))
    h.toggle_pin("a")
    h.save(tmp_path / "hist.json")
    h.save_pins(tmp_path / "pins.json")
    assert [x["text"] for x in json.loads((tmp_path / "hist.json").read_text(encoding="utf-8"))] == ["c", "b"]
    assert json.loads((tmp_path / "pins.json").read_text(encoding="utf-8")) == [{"text": "a", "t": 0.0}]
    h2 = ClipboardHistory()
    h2.load_pins(tmp_path / "pins.json")
    h2.load(tmp_path / "hist.json")
    assert h2.items == ["a", "c", "b"] and h2.is_pinned("a") and h2.times["a"] == 0.0
    h3 = ClipboardHistory()  # sin historial guardado: solo los fijados
    h3.load_pins(tmp_path / "pins.json")
    assert h3.items == ["a"]
    (tmp_path / "bad.json").write_text("{roto", encoding="utf-8")
    h3.load_pins(tmp_path / "bad.json")
    assert h3.items == ["a"]


# ---------------------------------------------------------------- fijados: interfaz

def _clip_view(win, texts):
    from PySide6.QtWidgets import QApplication
    from test_ui import click, open_page

    win._set_setting("clipboard_on", True)
    for text in texts:
        QApplication.clipboard().setText(text)
        win._on_clipboard()
    open_page(win, "shelf")
    click(win, "sv-clip")


def _hover(win, id_):
    win._hover_amt = {id_: 1.0}
    win.grab()  # registra la zona de clic de la chincheta, que sale al pasar el ratón


def test_pin_button_pins_without_copying(win):
    from PySide6.QtWidgets import QApplication
    from test_ui import click, hit_ids

    _clip_view(win, ["uno", "dos", "tres"])
    assert not any(i.startswith("s-pin-") for i in hit_ids(win))  # sin ratón encima no hay chincheta
    _hover(win, "s-clip-2")
    assert "s-pin-2" in hit_ids(win)
    click(win, "s-pin-2")
    assert win.clips.items == ["uno", "tres", "dos"] and win.clips.is_pinned("uno")
    assert QApplication.clipboard().text() == "tres"  # fijar no copia
    assert win.copied_flash is None
    win.grab()
    assert "s-pin-0" in hit_ids(win)  # fijado: la chincheta se ve siempre
    click(win, "s-pin-0")
    assert not win.clips.pinned


def test_filter_chips_and_clear_keeps_pins(win):
    from PySide6.QtWidgets import QApplication
    from test_ui import click, hit_ids

    _clip_view(win, ["uno", "dos", "tres"])
    win.clips.toggle_pin("dos")
    settle(win)
    assert {"cf-all", "cf-pinned", "s-clear"} <= hit_ids(win)
    click(win, "cf-pinned")
    assert win.clip_filter == "pinned"
    assert "s-clip-0" in hit_ids(win) and "s-clip-1" not in hit_ids(win)
    assert "s-clear" not in hit_ids(win)  # en la vista de fijados no hay nada que vaciar
    click(win, "s-clip-0")
    assert QApplication.clipboard().text() == "dos"
    click(win, "cf-all")
    click(win, "s-clear")
    assert win.clips.items == ["dos"]
    assert "s-clear" not in hit_ids(win)  # solo quedan fijados


def test_pins_persist_even_without_remember(make_win, tmp_path):
    from test_ui import click

    w = make_win()
    assert not w.settings.clipboard_remember
    _clip_view(w, ["efímero", "importante"])
    _hover(w, "s-clip-0")  # lo último copiado va primero
    click(w, "s-pin-0")
    assert (tmp_path / "clipboard_pins.json").exists()
    assert not (tmp_path / "clipboard.json").exists()
    w2 = make_win()
    assert w2.clips.items == ["importante"] and w2.clips.is_pinned("importante")
    w2._set_setting("clipboard_on", False)  # apagar el historial tampoco borra los fijados
    assert make_win().clips.items == ["importante"]


# ---------------------------------------------------------------- saludo

def test_wave_pose_is_smooth_and_ends_invisible():
    from notch.app import WAVE_S, wave_hand

    assert wave_hand(0.0)[1] == 0.0  # empieza invisible
    scale, alpha, angle, drop = wave_hand(WAVE_S)
    assert alpha == 0.0 and scale > 0.5 and drop == 0.0  # acaba desvanecida, sin encogerse a un punto
    dt = 1 / 165
    prev = wave_hand(0.0)
    peak = 0.0
    for i in range(1, int(WAVE_S / dt) + 2):
        cur = wave_hand(i * dt)
        assert abs(cur[0] - prev[0]) < 0.08  # escala sin saltos
        assert abs(cur[1] - prev[1]) < 0.08  # opacidad sin saltos
        assert abs(cur[2] - prev[2]) < 2.0  # giro sin saltos (grados por fotograma)
        assert 0.0 <= cur[1] <= 1.0
        peak = max(peak, abs(cur[2] - 6))
        prev = cur
    assert peak > 12  # pero sí se agita
    # el vaivén se amortigua: al final se mueve mucho menos que al principio
    early = max(abs(wave_hand(0.4 + j * 0.01)[2] - 6) for j in range(50))
    late = max(abs(wave_hand(1.5 + j * 0.01)[2] - 6) for j in range(50))
    assert late < early * 0.5


def test_hand_icon_has_no_holes(app):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QImage, QPainter

    from notch.icons import HAND_WRIST, draw_icon

    img = QImage(96, 96, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    draw_icon(p, "hand", QRectF(0, 0, 96, 96), "#ffcc4d")
    p.end()
    # dentro de la palma, en las bases de los dedos y del pulgar todo es amarillo (antes salían huecos negros)
    for x, y in ((12.5, 17), (10, 14), (15, 14), (8.6, 9), (11.8, 7), (15, 8), (17.9, 10), (7.5, 16.5),
                 (HAND_WRIST[0], HAND_WRIST[1] - 0.8)):
        c = img.pixelColor(round(x * 4), round(y * 4))
        assert c.red() > 200 and c.green() > 150, (x, y, c.name())
    assert img.pixelColor(2, 2).name() == "#000000"


def test_painting_every_wave_frame(make_win):
    from notch.app import WAVE_S

    idle = {"s": 300.0}
    w = make_win()
    w._idle_fn = lambda: idle["s"]
    settle(w)
    idle["s"] = 0.0
    w._tick()
    assert w.pill_kind()[0] == "wave"
    # el saludo va a la frecuencia del monitor (el plazo es lo que queda hasta el siguiente refresco)
    assert 0 < w._timer.interval() <= 1000 / w._refresh_hz() + 1
    for i in range(0, 41):
        w._wave_until = time.monotonic() + WAVE_S * (1 - i / 40)
        img = w.grab().toImage()
        assert not img.isNull()
    # al acabar, la píldora se funde a la hora con ojos felices y el resplandor desvaneciéndose
    w._wave_until = time.monotonic() - 0.01
    w._tick()
    assert w._xfade is not None and w._xfade[0] == "wave"
    w.grab()
