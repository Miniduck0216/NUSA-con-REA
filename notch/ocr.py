"""OCR de una zona de la pantalla con Windows.Media.Ocr (offline, el motor de Windows).

1. Al pulsar el atajo se congela una imagen de cada monitor, a su resolución física (DPI por monitor).
2. Encima de cada monitor sale una capa oscura y se elige un rectángulo con el ratón (Esc cancela).
3. El recorte se reconoce en un hilo aparte (WinRT) y el texto vuelve a la interfaz por una cola.

Idioma: el del perfil del usuario si Windows tiene su paquete de OCR; si no, el primero instalado.
"""

from __future__ import annotations

import queue
import threading
from typing import Callable

from PySide6.QtCore import QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .ui import font, text_width

MIN_SIDE = 6  # px lógicos: menos que esto es un clic, no una selección


# ---------------------------------------------------------------- reconocimiento


def upscale_factor(w: int, h: int, max_dim: int = 10000) -> int:
    """Windows OCR lee mal letras muy pequeñas: los recortes pequeños se amplían ×2 o ×3."""
    side = min(w, h)
    f = 3 if side < 60 else 2 if side < 200 else 1
    while f > 1 and max(w, h) * f > max_dim:
        f -= 1
    return f


def join_lines(lines: list[str]) -> str:
    return "\n".join(t.strip() for t in lines if t and t.strip())


def ocr_languages() -> list[str]:
    try:
        from winrt.windows.media.ocr import OcrEngine

        return [lang.language_tag for lang in OcrEngine.available_recognizer_languages]
    except Exception:
        return []


def recognize(img: QImage) -> str:
    """Texto de la imagen (bloquea: llamar desde un hilo aparte). Lanza RuntimeError si no hay OCR."""
    import asyncio

    try:
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import Buffer
    except Exception as e:  # paquetes winrt sin instalar
        raise RuntimeError("Falta el OCR de Windows (paquetes winrt)") from e

    img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
    f = upscale_factor(img.width(), img.height(), int(OcrEngine.max_image_dimension or 10000))
    if f > 1:
        img = img.scaled(img.width() * f, img.height() * f, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    w, h = img.width(), img.height()
    stride = img.bytesPerLine()
    raw = bytes(img.constBits())
    data = raw if stride == w * 4 else b"".join(raw[y * stride:y * stride + w * 4] for y in range(h))

    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        langs = list(OcrEngine.available_recognizer_languages)
        if not langs:
            raise RuntimeError("Windows no tiene ningún idioma de OCR instalado")
        engine = OcrEngine.try_create_from_language(langs[0])

    async def go():
        buf = Buffer(len(data))
        buf.length = len(data)
        memoryview(buf)[:] = data
        bmp = SoftwareBitmap.create_copy_from_buffer(buf, BitmapPixelFormat.BGRA8, w, h,
                                                     BitmapAlphaMode.PREMULTIPLIED)
        res = await engine.recognize_async(bmp)
        return join_lines([line.text for line in res.lines])

    return asyncio.run(go())


class OcrJob:
    """Reconocimiento en un hilo. `result` (cola): ("ok", texto) o ("error", mensaje)."""

    def __init__(self, img: QImage, recognizer: Callable[[QImage], str] = recognize) -> None:
        self.result: queue.Queue = queue.Queue()
        self._img = img.copy()  # copia propia: la original es de la interfaz
        self._rec = recognizer
        threading.Thread(target=self._run, name="mi-notch-ocr", daemon=True).start()

    def _run(self) -> None:
        try:
            self.result.put(("ok", self._rec(self._img)))
        except RuntimeError as e:
            self.result.put(("error", str(e)))
        except Exception:  # noqa: BLE001
            self.result.put(("error", "No pude leer el texto de esa zona"))


# ---------------------------------------------------------------- capa de selección


def selection_rect(a: QPointF, b: QPointF) -> QRectF:
    return QRectF(QPointF(min(a.x(), b.x()), min(a.y(), b.y())), QPointF(max(a.x(), b.x()), max(a.y(), b.y())))


def crop_physical(shot: QPixmap, rect: QRectF) -> QImage:
    """Recorte de la captura de un monitor: `rect` en píxeles lógicos del monitor → píxeles físicos."""
    dpr = shot.devicePixelRatio() or 1.0
    r = QRect(round(rect.left() * dpr), round(rect.top() * dpr), round(rect.width() * dpr),
              round(rect.height() * dpr)).intersected(QRect(0, 0, shot.width(), shot.height()))
    return shot.copy(r).toImage()


class ScreenOverlay(QWidget):
    """Capa sobre un monitor: su captura congelada, oscurecida, con la zona elegida en claro."""

    picked = Signal(object)  # QImage del recorte
    cancelled = Signal()

    def __init__(self, screen, shot: QPixmap) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.shot = shot
        self.start: QPointF | None = None
        self.cur: QPointF | None = None
        self.setScreen(screen)
        self.setGeometry(screen.geometry())

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        full = QRectF(self.rect())
        p.drawPixmap(full, self.shot, QRectF(self.shot.rect()))
        dim = QPainterPath()
        dim.addRect(full)
        sel = selection_rect(self.start, self.cur) if self.start is not None and self.cur is not None else None
        if sel is not None and sel.width() >= 1 and sel.height() >= 1:
            hole = QPainterPath()
            hole.addRoundedRect(sel, 6, 6)
            dim = dim.subtracted(hole)
        p.fillPath(dim, QColor(0, 0, 0, 120))
        if sel is not None and sel.width() >= 1:
            pen = QPen(QColor(255, 255, 255, 230), 1.6)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(sel, 6, 6)
            label = f"{round(sel.width() * self.shot.devicePixelRatio())} × {round(sel.height() * self.shot.devicePixelRatio())}"
            self._pill(p, QPointF(sel.left(), sel.bottom() + 8), label)
        else:
            self._pill(p, QPointF(full.center().x(), full.top() + 56), "Arrastra para elegir el texto · Esc cancela",
                       center=True)
        p.end()

    def _pill(self, p: QPainter, at: QPointF, text: str, center: bool = False) -> None:
        f = font(13, 600)
        w = text_width(text, f) + 28
        x = at.x() - w / 2 if center else at.x()
        r = QRectF(min(max(4.0, x), self.width() - w - 4), min(at.y(), self.height() - 36), w, 30)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 225))
        p.drawRoundedRect(r, 15, 15)
        p.setFont(f)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, text)

    def mousePressEvent(self, e) -> None:  # noqa: N802
        if e.button() == Qt.RightButton:
            self.cancelled.emit()
            return
        self.start = self.cur = e.position()
        self.update()

    def mouseMoveEvent(self, e) -> None:  # noqa: N802
        if self.start is not None:
            self.cur = e.position()
            self.update()

    def mouseReleaseEvent(self, e) -> None:  # noqa: N802
        if self.start is None or e.button() != Qt.LeftButton:
            return
        sel = selection_rect(self.start, e.position())
        self.start = self.cur = None
        if sel.width() < MIN_SIDE or sel.height() < MIN_SIDE:
            self.update()
            return
        self.picked.emit(crop_physical(self.shot, sel))

    def keyPressEvent(self, e) -> None:  # noqa: N802
        if e.key() == Qt.Key_Escape:
            self.cancelled.emit()
            return
        super().keyPressEvent(e)


class OcrPicker:
    """Una capa por monitor. `on_done(QImage | None)`: el recorte, o None si se canceló."""

    def __init__(self, on_done: Callable[[QImage | None], None]) -> None:
        self._on_done = on_done
        self.overlays: list[ScreenOverlay] = []
        self._finished = False

    def start(self) -> None:
        cursor_screen = QGuiApplication.screenAt(QCursor.pos())
        for sc in QGuiApplication.screens():
            shot = sc.grabWindow(0)  # imagen física del monitor, con su escala
            ov = ScreenOverlay(sc, shot)
            ov.picked.connect(self._picked)
            ov.cancelled.connect(lambda: self._finish(None))
            self.overlays.append(ov)
            ov.show()
        main = next((o for o in self.overlays if o.screen() is cursor_screen), None) or (
            self.overlays[0] if self.overlays else None)
        if main is None:
            self._finish(None)
            return
        main.raise_()
        main.activateWindow()
        main.setFocus()
        _force_foreground(main)

    def _picked(self, img: QImage) -> None:
        self._finish(img)

    def _finish(self, img: QImage | None) -> None:
        if self._finished:
            return
        self._finished = True
        for ov in self.overlays:
            ov.close()
        self.overlays = []
        self._on_done(img)


def _force_foreground(widget: QWidget) -> None:
    """Lleva la capa al frente para que reciba Esc."""
    if QGuiApplication.platformName() != "windows":
        return
    from .system import force_foreground

    force_foreground(int(widget.winId()))
