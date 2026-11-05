"""Capturas con la plataforma real (fuentes reales) de cada estado del notch. No es un test automático.

Usa un sistema simulado y una carpeta temporal: no toca tus ajustes ni tu registro.
Abre una ventana unos segundos, guarda PNG en tests/out y se cierra sola.
Uso: .venv\\Scripts\\python.exe tests\\capture_real_screen.py
"""

import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeProbe  # noqa: E402  (no importar conftest: activa la plataforma offscreen)
from notch.app import NotchWindow  # noqa: E402
from notch.battery import Battery  # noqa: E402
from notch.lyrics import LyricsService  # noqa: E402
from notch.media import MediaState  # noqa: E402
from notch.state import Mode  # noqa: E402

OUT = Path(__file__).parent / "out"


def fake_art() -> bytes:
    img = QImage(300, 300, QImage.Format_ARGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, 300, 300)
    g.setColorAt(0, QColor("#ff5f6d"))
    g.setColorAt(1, QColor("#7b2ff7"))
    p.fillRect(img.rect(), g)
    r = QRadialGradient(QPointF(210, 90), 120)
    r.setColorAt(0, QColor(255, 220, 120, 200))
    r.setColorAt(1, QColor(255, 220, 120, 0))
    p.fillRect(img.rect(), r)
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


LRC = "\n".join(f"[00:{s:02d}.00]{t}" for s, t in [
    (2, "Mira las estrellas"), (6, "mira cómo brillan por ti"), (10, "y todo lo que haces"),
    (14, "sí, todo era amarillo"), (18, "vine y escribí una canción"), (22, "una canción para ti"),
])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("real_*.png"):
        old.unlink()
    app = QApplication(sys.argv)
    idle = {"s": 0.0}
    probe = FakeProbe()
    tmp = Path(tempfile.mkdtemp())
    win = NotchWindow(data_dir=tmp, idle_fn=lambda: idle["s"], probe=probe, tray=False,
                      lyrics=LyricsService(fetch=lambda url: {"syncedLyrics": LRC}))
    win._timer.stop()
    win.show()
    art = fake_art()

    def settle(frames=40):
        # Avanza el bucle de verdad (muelles con dt real) para ver el estado final animado.
        for _ in range(frames):
            win._last_frame = time.monotonic() - 1 / 60
            win._tick()
        for sp in win._springs:
            sp.snap(sp.target)
        win._tick()
        win.repaint()

    def shot(name):
        settle()
        win._xfade = None  # sin fundido a medias con el contenido anterior
        win.repaint()
        r = win.shape_rect().adjusted(-14, 0, 14, 10)
        win.grab(r.toRect()).save(str(OUT / f"real_{name}.png"))

    def song(pos):
        return MediaState("Amarillo", "Banda de Prueba", "Disco", "Spotify.exe", True, pos, 210.0,
                          time.monotonic(), True, art)

    steps = []

    def step(fn):
        steps.append(fn)
        return fn

    @step
    def status():
        shot("status")

    @step
    def eyes():
        idle["s"] = 120
        win._idle_since = time.monotonic() - 0.5
        shot("eyes")

    @step
    def eyes_happy():
        win._idle_since = time.monotonic() - 13.5
        shot("eyes_happy")

    @step
    def eyes_sleepy():
        idle["s"] = 999  # más de 5 min sin tocar el PC
        shot("eyes_sleepy")
        idle["s"] = 0

    @step
    def caps():
        probe.caps_on = True
        shot("caps")
        win._overlay = None

    @step
    def battery_card():
        probe.bat = Battery(58, True)
        win._last_poll.clear()
        shot("card_battery")
        win._overlay = None

    @step
    def wifi_card():
        probe.wifi_val = (False, None, None)
        win._request_wifi()
        settle()
        probe.wifi_val = (True, "SOLCA-WIFI", 92)
        win._request_wifi()
        shot("card_wifi")
        win._overlay = None

    @step
    def bt_card():
        probe.bt = {"Minipods"}
        win._last_poll.clear()
        shot("card_bluetooth")
        win._overlay = None

    from notch.appicon import shell_icon_bgra

    def real_logo(aumid):
        return shell_icon_bgra(aumid, 64)

    @step
    def notif_card():
        win.post_notification("Autodesk Access", "Access 2.24.0.531 ya se puede instalar",
                              "Access se abrirá tras la instalación.", logo=real_logo("Autodesk.Access"),
                              aumid="Autodesk.Access")
        win._overlay_t0 -= 1.0
        shot("notif_autodesk")
        win._set_preview(True)
        win.post_notification("Microsoft Edge", "Descarga completada", "informe-final.pdf",
                              logo=real_logo("MSEdge"), aumid="MSEdge")
        win._overlay_t0 -= 1.0
        shot("notif_edge")
        win._set_preview(False)
        win.post_notification("Calculadora", "Resultado copiado",
                              logo=real_logo("Microsoft.WindowsCalculator_8wekyb3d8bbwe!App"),
                              aumid="Microsoft.WindowsCalculator_8wekyb3d8bbwe!App")
        win.post_notification("Correo", "Factura de octubre")  # sin logo: inicial y color propio
        win._overlay = None

    @step
    def music_pill():
        probe.media_val = song(30)
        shot("pill_music")

    @step
    def lyric_pill():
        win.lyrics_open = True
        probe.media_val = song(10.3)
        shot("pill_lyric")
        win.lyrics_open = False

    @step
    def music_page():
        win.force_inside = True
        win.hover.mode = Mode.EXPANDED
        win._apply_mode(Mode.EXPANDED)
        win.go_page(0)
        shot("page_music")

    @step
    def lyrics_page():
        probe.media_val = song(10.3)
        win.lyrics_open = True
        shot("page_lyrics")

    @step
    def focus_page():
        win.lyrics_open = False
        win.go_page(1)
        win.pomo.start(time.monotonic() - 340)
        shot("page_focus")

    @step
    def water_page():
        win.pomo.stop()
        win.water.drink(datetime.now().toordinal())
        win.go_page(2)
        shot("page_water")

    @step
    def shelf_empty():
        win.go_page(3)
        shot("page_shelf_empty")

    @step
    def shelf_page():
        f = tmp / "Informe trimestral.pdf"
        f.write_text("x")
        g = tmp / "foto-playa.jpg"
        g.write_text("x")
        win.shelf.add([f, g])
        win.go_page(3)
        shot("page_shelf")

    @step
    def clipboard_page():
        win._set_setting("clipboard_on", True)
        now = time.time()
        for text, ago in (("Kopi susu 2, roti bakar 1", 3600), ("Pedido #48213 enviado", 600),
                          ("nusa.app/download", 120)):
            win.clips.push(text, when=now - ago)
        win.shelf_view = "clip"
        shot("page_clipboard")

    @step
    def todo_page():
        now = datetime.now().replace(second=0, microsecond=0)
        win.todo.add("Revisar el informe")
        win.todo.add("Responder a Dina")
        win.todo.add("Reunión con Ana", now + timedelta(hours=1), now + timedelta(hours=2))
        win.todo.add("Comprar pan", now + timedelta(hours=3))
        win.todo.toggle(0)
        win.todo.toggle(1)
        win.todo_sel = 2
        win.go_page(4)
        shot("page_todo")

    @step
    def today_page():
        win._set_setting("today_page", True)
        keys = [pg.key for pg in win.pages()]
        win.go_page(keys.index("today"))
        shot("page_today")

    @step
    def icon_bar():
        win._hover_amt["dots"] = 1.0
        win.dots_bar.snap(1.0)
        win._hover_id = "dots"
        win.repaint()
        r = win.shape_rect().adjusted(-14, 0, 14, 10)
        win.grab(r.toRect()).save(str(OUT / "real_icon_bar.png"))
        print("saved", sorted(p.name for p in OUT.glob("real_*.png")))
        app.quit()

    def run(i=0):
        steps[i]()
        if i + 1 < len(steps):
            QTimer.singleShot(120, lambda: run(i + 1))

    QTimer.singleShot(300, run)
    app.exec()


if __name__ == "__main__":
    main()
