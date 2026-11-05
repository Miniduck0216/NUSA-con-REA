"""Comprobaciones con la plataforma real de Windows (no es un test automático de pytest).

- Clic a través: con el notch cerrado, WindowFromPoint en el centro de la píldora NO debe dar
  nuestra ventana; abierto, sí.
- Tamaño de la ventana cerrada.
- Fotogramas de las animaciones de HUD y tarjetas en tests/out/anim_*.png.
Uso: .venv\\Scripts\\python.exe tests\\check_real_window.py
"""

import ctypes
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from fakes import FakeProbe  # noqa: E402
from notch.app import NotchWindow  # noqa: E402
from notch.battery import Battery  # noqa: E402
from notch.hud import battery_popup, bluetooth_popup, caps_hud, volume_hud, wifi_popup  # noqa: E402
from notch.state import Mode  # noqa: E402

OUT = Path(__file__).parent / "out"


def hits_our_window(win, local_pt) -> bool:
    u = ctypes.windll.user32
    u.WindowFromPoint.restype = wintypes.HWND
    g = win.mapToGlobal(local_pt.toPoint())
    dpr = win.devicePixelRatio()
    pt = wintypes.POINT(round(g.x() * dpr), round(g.y() * dpr))
    return u.GetAncestor(u.WindowFromPoint(pt), 2) == int(win.winId())


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("anim_*.png"):
        old.unlink()
    app = QApplication(sys.argv)
    probe = FakeProbe()
    win = NotchWindow(data_dir=Path(tempfile.mkdtemp()), idle_fn=lambda: 0.0, probe=probe, tray=False)
    win.show()

    def frames(name, hud, times=(0.05, 0.12, 0.22, 0.4, 0.9)):
        win.show_hud(hud)
        win._tick()
        for sp in win._springs:
            if sp is not win.hud_level:
                sp.snap(sp.target)
        win._fit_window()
        t0 = time.monotonic()
        for i, t in enumerate(times):
            win._overlay_t0 = time.monotonic() - t
            # el muelle de la barra avanza el tiempo equivalente
            win.hud_level.snap(0.0)
            if hud.level is not None:
                win.hud_level.set(hud.level)
                for _ in range(int(t * 120)):
                    win.hud_level.step(1 / 120)
            win._xfade = None
            win.repaint()
            r = win.shape_rect().adjusted(-14, 0, 14, 8)
            win.grab(r.toRect()).save(str(OUT / f"anim_{name}_{i}.png"))
        win._overlay = None

    def run():
        win._timer.stop()
        for _ in range(30):
            win._last_frame = time.monotonic() - 1 / 60
            win._tick()
        print("ventana cerrada (px lógicos):", win.width(), "x", win.height())
        c = win.shape_rect().center()
        print("cerrada, el clic en la píldora pasa a lo de debajo:", not hits_our_window(win, c))
        win.force_inside = True
        win.hover.mode = Mode.EXPANDED
        win._apply_mode(Mode.EXPANDED)
        for _ in range(60):
            win._last_frame = time.monotonic() - 1 / 60
            win._tick()
        app.processEvents()
        c = win.shape_rect().center()
        print("abierta (px lógicos):", win.width(), "x", win.height(),
              "| el panel recibe clics:", hits_our_window(win, c))
        win.force_inside = False
        win.hover.mode = Mode.PILL
        win._apply_mode(Mode.PILL)
        for _ in range(80):
            win._last_frame = time.monotonic() - 1 / 60
            win._tick()
        print("tras cerrar, ventana:", win.width(), "x", win.height(), "| refresco:", win._refresh_hz(), "Hz",
              "| intervalo animando:", max(4, int(1000 / win._refresh_hz())), "ms")
        frames("caps", caps_hud(True))
        frames("volume", volume_hud(72, False))
        frames("wifi", wifi_popup(True, "SOLCA-WIFI", 92))
        frames("bt", bluetooth_popup("Minipods", True))
        frames("battery", battery_popup(Battery(50, False), Battery(58, True)))
        print("frames:", len(list(OUT.glob("anim_*.png"))))
        app.quit()

    QTimer.singleShot(400, run)
    app.exec()


if __name__ == "__main__":
    main()
