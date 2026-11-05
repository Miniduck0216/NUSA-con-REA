"""Iconos vectoriales propios, dibujados con QPainterPath en una rejilla de 24×24.

Estilo: trazo redondeado de 1,9 px, esquinas suaves, rellenos solo donde ayuda a leer
(reproducir, gota, nota). Ningún icono viene de otra app ni de una fuente de emojis.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen

STROKE = 1.9


def _pen(color: QColor, width: float = STROKE) -> QPen:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _rounded_triangle(points: list[tuple[float, float]], r: float = 1.6) -> QPainterPath:
    """Triángulo con vértices redondeados (para reproducir/avanzar)."""
    path = QPainterPath()
    n = len(points)
    for i in range(n):
        p0 = QPointF(*points[i - 1])
        p1 = QPointF(*points[i])
        p2 = QPointF(*points[(i + 1) % n])

        def toward(a: QPointF, b: QPointF, d: float) -> QPointF:
            v = b - a
            length = math.hypot(v.x(), v.y()) or 1
            return a + v * (d / length)

        a = toward(p1, p0, r)
        b = toward(p1, p2, r)
        if i == 0:
            path.moveTo(a)
        else:
            path.lineTo(a)
        path.quadTo(p1, b)
    path.closeSubpath()
    return path


def draw_icon(p: QPainter, name: str, rect: QRectF, color: QColor | str = "white", width: float = STROKE) -> None:
    color = QColor(color)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    side = min(rect.width(), rect.height())
    p.translate(rect.center().x() - side / 2, rect.center().y() - side / 2)
    p.scale(side / 24, side / 24)
    stroke = _pen(color, width)
    fill = QColor(color)
    fn = _ICONS.get(name)
    if fn:
        fn(p, stroke, fill)
    p.restore()


# ---------------------------------------------------------------- dibujos

def _play(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawPath(_rounded_triangle([(7.5, 4.5), (19.5, 12), (7.5, 19.5)], 2.2))


def _pause(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(6, 4.5, 4.2, 15), 1.6, 1.6)
    p.drawRoundedRect(QRectF(13.8, 4.5, 4.2, 15), 1.6, 1.6)


def _next(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawPath(_rounded_triangle([(3.5, 6), (12, 12), (3.5, 18)], 1.5))
    p.drawPath(_rounded_triangle([(11.5, 6), (20, 12), (11.5, 18)], 1.5))


def _prev(p, stroke, fill):
    p.translate(24, 0)
    p.scale(-1, 1)
    _next(p, stroke, fill)


def _music(p, stroke, fill):
    p.setPen(stroke)
    p.drawLine(QPointF(9, 17), QPointF(9, 5.5))
    p.drawLine(QPointF(19, 15), QPointF(19, 3.5))
    p.drawLine(QPointF(9, 5.5), QPointF(19, 3.5))
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(6.5, 17.5), 3, 2.6)
    p.drawEllipse(QPointF(16.5, 15.5), 3, 2.6)


def _lyrics(p, stroke, fill):
    p.setPen(stroke)
    path = QPainterPath()
    path.addRoundedRect(QRectF(3.5, 4.5, 17, 12.5), 4, 4)
    p.drawPath(path)
    p.drawLine(QPointF(8, 17), QPointF(6.5, 20.5))
    p.drawLine(QPointF(6.5, 20.5), QPointF(11.5, 17))
    p.drawLine(QPointF(8, 9), QPointF(16, 9))
    p.drawLine(QPointF(8, 12.5), QPointF(13, 12.5))


def _speaker(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    path = QPainterPath()
    path.moveTo(3.5, 9.5)
    path.lineTo(7, 9.5)
    path.lineTo(11.5, 5.5)
    path.lineTo(11.5, 18.5)
    path.lineTo(7, 14.5)
    path.lineTo(3.5, 14.5)
    path.closeSubpath()
    p.drawPath(path)


def _volume(p, stroke, fill):
    _speaker(p, stroke, fill)
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(10, 8, 6, 8), -60 * 16, 120 * 16)
    p.drawArc(QRectF(10, 4.5, 10, 15), -60 * 16, 120 * 16)


def _mute(p, stroke, fill):
    _speaker(p, stroke, fill)
    p.setPen(stroke)
    p.drawLine(QPointF(15, 9.5), QPointF(20, 14.5))
    p.drawLine(QPointF(20, 9.5), QPointF(15, 14.5))


def _timer(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(12, 13.5), 7.5, 7.5)
    p.drawLine(QPointF(10, 3), QPointF(14, 3))
    p.drawLine(QPointF(12, 3), QPointF(12, 6))
    p.drawLine(QPointF(12, 13.5), QPointF(15, 10.5))
    p.drawLine(QPointF(18.5, 6), QPointF(19.8, 4.7))


def _cup(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    body = QPainterPath()
    body.moveTo(4.5, 10)
    body.lineTo(16, 10)
    body.lineTo(16, 15)
    body.quadTo(16, 19.5, 11.5, 19.5)
    body.lineTo(9, 19.5)
    body.quadTo(4.5, 19.5, 4.5, 15)
    body.closeSubpath()
    p.drawPath(body)
    p.drawArc(QRectF(14, 11, 6, 5.5), -90 * 16, 180 * 16)
    for x in (8, 12):
        steam = QPainterPath()
        steam.moveTo(x, 7.5)
        steam.cubicTo(x - 1.5, 6, x + 1.5, 5, x, 3.5)
        p.drawPath(steam)


def _target(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(12, 12), 8, 8)
    p.drawEllipse(QPointF(12, 12), 4, 4)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(12, 12), 1.4, 1.4)


def _reset(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(4.5, 4.5, 15, 15), 100 * 16, 300 * 16)
    p.drawLine(QPointF(10.6, 4.6), QPointF(13.6, 2.2))
    p.drawLine(QPointF(10.6, 4.6), QPointF(13.4, 7.3))


def _drop(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    path = QPainterPath()
    path.moveTo(12, 3)
    path.cubicTo(12, 3, 5, 10.5, 5, 14.5)
    path.cubicTo(5, 18.5, 8.2, 21, 12, 21)
    path.cubicTo(15.8, 21, 19, 18.5, 19, 14.5)
    path.cubicTo(19, 10.5, 12, 3, 12, 3)
    p.drawPath(path)


def _sliders(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    for y, x in ((8, 15), (16, 9)):
        p.drawLine(QPointF(4, y), QPointF(20, y))
        p.setBrush(QColor(0, 0, 0))
        p.drawEllipse(QPointF(x, y), 2.4, 2.4)
        p.setBrush(Qt.NoBrush)


def _tray(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(3.5, 13)
    path.lineTo(8, 13)
    path.lineTo(9.5, 15.5)
    path.lineTo(14.5, 15.5)
    path.lineTo(16, 13)
    path.lineTo(20.5, 13)
    path.lineTo(20.5, 18)
    path.quadTo(20.5, 20, 18.5, 20)
    path.lineTo(5.5, 20)
    path.quadTo(3.5, 20, 3.5, 18)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(12, 3.5), QPointF(12, 10.5))
    p.drawLine(QPointF(9, 7.8), QPointF(12, 10.8))
    p.drawLine(QPointF(15, 7.8), QPointF(12, 10.8))


def _checklist(p, stroke, fill):
    p.setPen(stroke)
    for y in (6.5, 12, 17.5):
        p.drawLine(QPointF(3.8, y), QPointF(5.3, y + 1.4))
        p.drawLine(QPointF(5.3, y + 1.4), QPointF(7.8, y - 1.3))
        p.drawLine(QPointF(11, y), QPointF(20, y))


def _calendar(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(4, 5.5, 16, 14.5), 3.5, 3.5)
    p.drawLine(QPointF(4, 10), QPointF(20, 10))
    p.drawLine(QPointF(8.5, 3.5), QPointF(8.5, 6.5))
    p.drawLine(QPointF(15.5, 3.5), QPointF(15.5, 6.5))
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    for x in (8.5, 12, 15.5):
        p.drawEllipse(QPointF(x, 14.5), 1.1, 1.1)


def _plus(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(12, 12), 9, 9)
    p.setPen(_pen(QColor(0, 0, 0), 2.2))
    p.drawLine(QPointF(12, 8), QPointF(12, 16))
    p.drawLine(QPointF(8, 12), QPointF(16, 12))


def _pencil(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(5, 19)
    path.lineTo(5.8, 15.2)
    path.lineTo(15.5, 5.5)
    path.lineTo(18.5, 8.5)
    path.lineTo(8.8, 18.2)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(13.5, 7.5), QPointF(16.5, 10.5))


def _trash(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(4.5, 7), QPointF(19.5, 7))
    p.drawLine(QPointF(9.5, 7), QPointF(10, 4.5))
    p.drawLine(QPointF(10, 4.5), QPointF(14, 4.5))
    p.drawLine(QPointF(14, 4.5), QPointF(14.5, 7))
    path = QPainterPath()
    path.moveTo(6.5, 7)
    path.lineTo(7.5, 19)
    path.quadTo(7.6, 20, 8.6, 20)
    path.lineTo(15.4, 20)
    path.quadTo(16.4, 20, 16.5, 19)
    path.lineTo(17.5, 7)
    p.drawPath(path)


def _gear(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    teeth = 8
    for i in range(teeth * 2):
        ang = math.pi * 2 * i / (teeth * 2)
        r = 8.6 if i % 2 == 0 else 6.6
        for d in (-0.18, 0.18):
            x = 12 + r * math.cos(ang + d)
            y = 12 + r * math.sin(ang + d)
            if i == 0 and d < 0:
                path.moveTo(x, y)
            else:
                path.lineTo(x, y)
    path.closeSubpath()
    p.drawPath(path)
    p.drawEllipse(QPointF(12, 12), 2.8, 2.8)


def _chevron_left(p, stroke, fill):
    p.setPen(_pen(stroke.color(), 2.6))
    p.drawLine(QPointF(14.5, 6), QPointF(8.5, 12))
    p.drawLine(QPointF(8.5, 12), QPointF(14.5, 18))


def _chevron_right(p, stroke, fill):
    p.translate(24, 0)
    p.scale(-1, 1)
    _chevron_left(p, stroke, fill)


def _moon(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    outer = QPainterPath()
    outer.addEllipse(QPointF(12, 12), 8.5, 8.5)
    cut = QPainterPath()
    cut.addEllipse(QPointF(16, 9), 7.5, 7.5)
    p.drawPath(outer.subtracted(cut))


def _bell(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(5, 17)
    path.lineTo(19, 17)
    path.quadTo(17, 15, 17, 11.5)
    path.cubicTo(17, 7.5, 15, 5, 12, 5)
    path.cubicTo(9, 5, 7, 7.5, 7, 11.5)
    path.quadTo(7, 15, 5, 17)
    path.closeSubpath()
    p.drawPath(path)
    p.drawArc(QRectF(9.8, 17.5, 4.4, 3.6), 180 * 16, 180 * 16)
    p.drawLine(QPointF(12, 3), QPointF(12, 5))


def _file(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(6, 3.5)
    path.lineTo(13.5, 3.5)
    path.lineTo(18.5, 8.5)
    path.lineTo(18.5, 19)
    path.quadTo(18.5, 20.5, 17, 20.5)
    path.lineTo(7, 20.5)
    path.quadTo(5.5, 20.5, 5.5, 19)
    path.lineTo(5.5, 5)
    path.quadTo(5.5, 3.5, 6, 3.5)
    p.drawPath(path)
    p.drawLine(QPointF(13.5, 3.5), QPointF(13.5, 8.5))
    p.drawLine(QPointF(13.5, 8.5), QPointF(18.5, 8.5))


def _copy(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(8.5, 8.5, 11.5, 11.5), 3, 3)
    p.drawLine(QPointF(15.5, 5.5), QPointF(15.5, 5))
    path = QPainterPath()
    path.moveTo(15.5, 5.5)
    path.quadTo(15.5, 4, 14, 4)
    path.lineTo(5.5, 4)
    path.quadTo(4, 4, 4, 5.5)
    path.lineTo(4, 14)
    path.quadTo(4, 15.5, 5.5, 15.5)
    p.drawPath(path)


def _caps(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(12, 3.5)
    path.lineTo(20, 12)
    path.lineTo(15.5, 12)
    path.lineTo(15.5, 16)
    path.lineTo(8.5, 16)
    path.lineTo(8.5, 12)
    path.lineTo(4, 12)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(8.5, 20), QPointF(15.5, 20))


def _sun(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(12, 12), 4, 4)
    for i in range(8):
        a = math.pi * i / 4
        p.drawLine(QPointF(12 + 6.8 * math.cos(a), 12 + 6.8 * math.sin(a)),
                   QPointF(12 + 9 * math.cos(a), 12 + 9 * math.sin(a)))


def _keyboard(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(2.5, 6, 19, 12), 3, 3)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    for row, y in enumerate((9.5, 12.5)):
        for x in range(5, 20, 3):
            p.drawEllipse(QPointF(x + (row * 1.5 if row else 0), y), 0.9, 0.9)
    p.drawRoundedRect(QRectF(8, 14.6, 8, 1.6), 0.8, 0.8)


def _bolt(p, stroke, fill):
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawPath(_rounded_triangle([(13.5, 2.5), (5.5, 13.5), (11.5, 13.5)], 0.8))
    p.drawPath(_rounded_triangle([(10.5, 21.5), (18.5, 10.5), (12.5, 10.5)], 0.8))
    p.drawRect(QRectF(10.5, 10.5, 2.5, 3))


def _battery(p, stroke, fill, level: float = 0.7):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(2.5, 7, 17, 10), 3, 3)
    p.drawLine(QPointF(21.5, 10.5), QPointF(21.5, 13.5))
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(4.5, 9, 13 * level, 6), 1.5, 1.5)


def _battery_low(p, stroke, fill):
    _battery(p, stroke, fill, 0.18)


def _wifi(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    for r in (4.5, 8.5, 12.5):
        p.drawArc(QRectF(12 - r, 19 - r, 2 * r, 2 * r), 45 * 16, 90 * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(12, 18.5), 1.5, 1.5)


def _wifi_off(p, stroke, fill):
    _wifi(p, stroke, fill)
    p.setPen(_pen(stroke.color(), 2.2))
    p.drawLine(QPointF(4, 4), QPointF(20, 20))


def _headphones(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawArc(QRectF(4, 4.5, 16, 16), 0, 180 * 16)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawRoundedRect(QRectF(3, 12, 5, 8), 2, 2)
    p.drawRoundedRect(QRectF(16, 12, 5, 8), 2, 2)


def _bluetooth(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath()
    path.moveTo(7, 7.5)
    path.lineTo(16.5, 16)
    path.lineTo(12, 20)
    path.lineTo(12, 4)
    path.lineTo(16.5, 8)
    path.lineTo(7, 16.5)
    p.drawPath(path)


def _numpad(p, stroke, fill):
    """Teclado numérico: marco redondeado con una rejilla de 3×3 teclas."""
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(3.5, 3.5, 17, 17), 4, 4)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    for row in range(3):
        for col in range(3):
            p.drawRoundedRect(QRectF(6.6 + col * 4, 6.6 + row * 4, 2.8, 2.8), 0.8, 0.8)


def _hand(p, stroke, fill):
    """Mano abierta saludando: palma redondeada, cuatro dedos y pulgar."""
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(6.2, 10.5, 11.6, 10.5), 4.6, 4.6)
    for x, top in ((6.4, 4.2), (9.2, 2.6), (12.0, 3.0), (14.8, 4.8)):
        shape.addRoundedRect(QRectF(x, top, 2.6, 11.0), 1.3, 1.3)
    thumb = QPainterPath()
    thumb.addRoundedRect(QRectF(-1.3, -1.3, 2.6, 8.0), 1.3, 1.3)
    from PySide6.QtGui import QTransform

    tr = QTransform()
    tr.translate(17.6, 12.4)
    tr.rotate(-38)
    shape.addPath(tr.map(thumb))
    p.drawPath(shape.simplified())


def _close(p, stroke, fill):
    p.setPen(stroke)
    p.drawLine(QPointF(7, 7), QPointF(17, 17))
    p.drawLine(QPointF(17, 7), QPointF(7, 17))


def _check(p, stroke, fill):
    p.setPen(_pen(stroke.color(), 2.4))
    p.drawLine(QPointF(6, 12.5), QPointF(10.2, 16.5))
    p.drawLine(QPointF(10.2, 16.5), QPointF(18, 7.5))


_ICONS = {
    "play": _play, "pause": _pause, "next": _next, "prev": _prev, "music": _music,
    "lyrics": _lyrics, "volume": _volume, "mute": _mute, "timer": _timer, "cup": _cup,
    "target": _target, "reset": _reset, "drop": _drop, "sliders": _sliders, "tray": _tray,
    "checklist": _checklist, "calendar": _calendar, "plus": _plus, "pencil": _pencil,
    "trash": _trash, "gear": _gear, "chevron-left": _chevron_left,
    "chevron-right": _chevron_right, "moon": _moon, "bell": _bell, "file": _file,
    "copy": _copy, "caps": _caps, "sun": _sun, "keyboard": _keyboard, "bolt": _bolt,
    "battery": _battery, "battery-low": _battery_low, "wifi": _wifi, "wifi-off": _wifi_off,
    "headphones": _headphones, "close": _close, "check": _check, "bluetooth": _bluetooth, "hand": _hand, "numpad": _numpad,
}

ICON_NAMES = sorted(_ICONS)
