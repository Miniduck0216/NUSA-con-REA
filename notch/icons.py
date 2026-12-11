"""Iconos vectoriales propios, dibujados con QPainterPath en una rejilla de 24×24.

Estilo: trazo redondeado de 1,9 px, esquinas suaves, rellenos solo donde ayuda a leer
(reproducir, gota, nota). Ningún icono viene de otra app ni de una fuente de emojis.
"""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QRadialGradient,
    QTransform,
)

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


def _capsule(cx: float, top: float, base: float, w: float, angle: float) -> QPainterPath:
    """Cápsula vertical (dedo) girada `angle` grados desde el centro de su base."""
    path = QPainterPath()
    path.addRoundedRect(QRectF(cx - w / 2, top, w, base - top), w / 2, w / 2)
    tr = QTransform()
    tr.translate(cx, base)
    tr.rotate(angle)
    tr.translate(-cx, -base)
    return tr.map(path)


# Dedos de la mano: x del centro, punta, ancho y giro (en abanico, para que se separen en las puntas).
_FINGERS = ((8.6, 4.4, 3.3, -9.0), (11.8, 2.8, 3.4, -3.0), (15.0, 3.6, 3.3, 3.0), (17.9, 6.2, 3.0, 10.0))
# Muñeca: centro de la base de la palma. La mascota gira la mano desde aquí.
HAND_WRIST = (12.8, 21.8)


def _hand(p, stroke, fill):
    """Mano abierta saludando: palma redondeada, cuatro dedos en abanico y pulgar hacia fuera.

    Todo es un único trazado con relleno de bobinado: las piezas se solapan sin dejar huecos ni
    costuras (antes salían agujeros negros) y con transparencia no se ven las uniones. Las curvas
    no pasan por operaciones booleanas, que las convierten en polígonos y se notan las facetas."""
    base = QColor(fill)
    palm = QPainterPath()
    palm.moveTo(7.0, 12.0)
    palm.lineTo(18.6, 12.0)
    palm.cubicTo(19.6, 13.0, 19.8, 18.0, 17.6, 20.2)
    palm.quadTo(15.8, 21.8, 12.8, 21.8)
    palm.cubicTo(8.8, 21.9, 6.5, 19.2, 6.7, 15.5)
    palm.closeSubpath()
    fingers = [_capsule(cx, top, 15.0, w, ang) for cx, top, w, ang in _FINGERS]
    shape = QPainterPath()
    shape.setFillRule(Qt.WindingFill)
    for part in (palm, _capsule(9.2, 10.8, 19.0, 3.7, -46), *fingers):
        shape.addPath(part)
    # relleno con un degradado suave: algo más claro arriba a la izquierda
    g = QLinearGradient(7, 3, 16, 22)
    g.setColorAt(0, base.lighter(108))
    g.setColorAt(1, base.darker(108))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(shape)
    # sombreado sutil hacia el borde inferior derecho, solo dentro de la mano
    p.save()
    p.setClipPath(shape, Qt.IntersectClip)
    shade = base.darker(140)
    shade.setAlphaF(base.alphaF() * 0.5)
    rg = QRadialGradient(QPointF(10.5, 10.5), 13.5)
    rg.setColorAt(0.7, QColor(0, 0, 0, 0))
    rg.setColorAt(1.0, shade)
    p.setBrush(rg)
    p.drawRect(QRectF(0, 0, 24, 24))
    p.restore()
    # líneas entre dedos donde se juntan, que se desvanecen hacia la palma
    line = base.darker(150)
    line.setAlphaF(base.alphaF() * 0.85)
    clear = QColor(line)
    clear.setAlpha(0)
    lg = QLinearGradient(0, 9.5, 0, 13.8)
    lg.setColorAt(0, line)
    lg.setColorAt(1, clear)
    pen = QPen(QBrush(lg), 0.75)
    pen.setCapStyle(Qt.RoundCap)
    p.setBrush(Qt.NoBrush)
    p.setPen(pen)
    band = QPainterPath()
    band.addRect(QRectF(0, 0, 24, 14))
    for prev, cur in zip(fingers, fingers[1:]):
        p.save()
        p.setClipPath(prev.intersected(band), Qt.IntersectClip)
        p.drawPath(cur)
        p.restore()


def _pin_body() -> QPainterPath:
    """Chincheta: cabeza redondeada, cuello y base ancha. Sin la aguja."""
    path = QPainterPath()
    path.moveTo(9.2, 3.8)
    path.lineTo(14.8, 3.8)
    path.quadTo(16.2, 3.8, 16.2, 5.2)
    path.quadTo(16.2, 6.4, 15.0, 6.6)
    path.lineTo(15.0, 10.2)
    path.lineTo(17.6, 13.2)
    path.quadTo(18.4, 14.5, 17.0, 14.5)
    path.lineTo(7.0, 14.5)
    path.quadTo(5.6, 14.5, 6.4, 13.2)
    path.lineTo(9.0, 10.2)
    path.lineTo(9.0, 6.6)
    path.quadTo(7.8, 6.4, 7.8, 5.2)
    path.quadTo(7.8, 3.8, 9.2, 3.8)
    path.closeSubpath()
    return path


def _pin(p, stroke, fill, filled: bool = False):
    """Chincheta inclinada. Rellena cuando el elemento está fijado."""
    p.translate(12, 12)
    p.rotate(35)
    p.translate(-12, -12)
    p.setPen(stroke)
    p.setBrush(fill if filled else Qt.NoBrush)
    p.drawPath(_pin_body())
    p.drawLine(QPointF(12, 14.5), QPointF(12, 20.5))


def _pin_fill(p, stroke, fill):
    _pin(p, stroke, fill, True)


def _close(p, stroke, fill):
    p.setPen(stroke)
    p.drawLine(QPointF(7, 7), QPointF(17, 17))
    p.drawLine(QPointF(17, 7), QPointF(7, 17))


def _check(p, stroke, fill):
    p.setPen(_pen(stroke.color(), 2.4))
    p.drawLine(QPointF(6, 12.5), QPointF(10.2, 16.5))
    p.drawLine(QPointF(10.2, 16.5), QPointF(18, 7.5))


# ---------------------------------------------------------------- clima
# Iconos del tiempo en color (sol amarillo, nube clara, lluvia celeste…). Con `mono` todo va de un
# color, como el resto de iconos. Misma rejilla de 24×24 y trazo redondeado.
#
# Calidad: las nubes son varios círculos y una base en el mismo trazado con relleno "winding" (sin
# operaciones booleanas, que convierten las curvas en polígonos y se veían facetadas). El hueco de
# aire entre una nube y lo que hay detrás se borra en una capa propia (weather_image), que además
# queda en caché ya al tamaño físico: no se redibuja cada frame.

WX_COLORS = {
    "sun": "#ffd60a", "ray": "#ffc233", "cloud": "#f2f2f7", "cloud-back": "#9aa3b5",
    "rain": "#64d2ff", "snow": "#ffffff", "bolt": "#ffd60a", "moon": "#f6e7b4", "star": "#f6e7b4",
    "fog": "#c7c7cc",
}
WEATHER_CONDITIONS = ["clear", "clear-night", "partly", "partly-night", "cloudy", "rain", "snow", "storm", "fog"]


def _cloud_path(x: float, y: float, s: float = 1.0) -> QPainterPath:
    """Nube: base redondeada y tres lóbulos. (x, y) = esquina inferior izquierda."""
    path = QPainterPath()
    path.setFillRule(Qt.WindingFill)
    path.addRoundedRect(QRectF(x, y - 6 * s, 15 * s, 6 * s), 3 * s, 3 * s)
    # Lóbulos alineados con los extremos de la base: el contorno sigue sin muescas.
    for cx, cy, r in ((3.6, -5.4, 3.6), (8.6, -7.4, 4.6), (12.2, -5.2, 2.8)):
        path.addEllipse(QPointF(x + cx * s, y + cy * s), r * s, r * s)
    return path


def _halo_path(path: QPainterPath, width: float) -> QPainterPath:
    """Contorno de `path` engordado `width`: el hueco de aire que separa una forma de lo de detrás."""
    st = QPainterPathStroker()
    st.setWidth(width)
    st.setJoinStyle(Qt.RoundJoin)
    st.setCapStyle(Qt.RoundCap)
    out = st.createStroke(path)
    out.setFillRule(Qt.WindingFill)
    out.addPath(path)
    return out


def _bolt_parts() -> list[QPainterPath]:
    """Rayo en tres piezas (se rellenan por separado: unidas, sus sentidos opuestos dejaban un hueco)."""
    rect = QPainterPath()
    rect.addRect(QRectF(11.0, 16.6, 1.6, 1.8))
    return [_rounded_triangle([(13.2, 12.6), (8.6, 18.4), (12.2, 18.4)], 0.6),
            _rounded_triangle([(11.2, 23.0), (15.6, 16.6), (11.8, 16.6)], 0.6), rect]


def _moon_path(cx: float, cy: float, r: float) -> QPainterPath:
    """Luna creciente sin operaciones booleanas: el arco de fuera y el del mordisco."""
    cut = QPointF(cx + r * 0.55, cy - r * 0.42)
    cut_r = r * 0.86
    dx, dy = cut.x() - cx, cut.y() - cy
    d = math.hypot(dx, dy)
    a = (r * r - cut_r * cut_r + d * d) / (2 * d)
    h = math.sqrt(max(0.0, r * r - a * a))
    mx, my = cx + a * dx / d, cy + a * dy / d
    p1 = QPointF(mx + h * dy / d, my - h * dx / d)  # puntos donde se cruzan los dos círculos
    p2 = QPointF(mx - h * dy / d, my + h * dx / d)

    def ang(c: QPointF, pt: QPointF) -> float:  # grados de Qt (0 = derecha, sentido antihorario)
        return math.degrees(math.atan2(-(pt.y() - c.y()), pt.x() - c.x()))

    outer = QRectF(cx - r, cy - r, 2 * r, 2 * r)
    inner = QRectF(cut.x() - cut_r, cut.y() - cut_r, 2 * cut_r, 2 * cut_r)
    o1, o2 = ang(QPointF(cx, cy), p1), ang(QPointF(cx, cy), p2)
    i1, i2 = ang(cut, p2), ang(cut, p1)
    path = QPainterPath()
    path.arcMoveTo(outer, o1)
    path.arcTo(outer, o1, (o2 - o1) % 360)  # el borde de fuera, por el lado lejos del mordisco
    path.arcTo(inner, i1, -((i1 - i2) % 360))  # y vuelve por dentro del mordisco
    path.closeSubpath()
    return path


def _sun_shape(p, c, cx: float, cy: float, r: float) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(c("sun"))
    p.drawEllipse(QPointF(cx, cy), r, r)
    p.setPen(_pen(c("ray"), 1.7))
    for i in range(8):
        a = math.pi * i / 4
        p.drawLine(QPointF(cx + (r + 2.0) * math.cos(a), cy + (r + 2.0) * math.sin(a)),
                   QPointF(cx + (r + 3.6) * math.cos(a), cy + (r + 3.6) * math.sin(a)))


def _fill(p, brush, path: QPainterPath) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(brush)
    p.drawPath(path)


def _gap(p, layer: bool, front: QPainterPath, width: float, draw_back) -> None:
    """Pinta `draw_back` dejando un hueco alrededor de `front`. En capa propia se borra el hueco
    (curvas perfectas); dibujando directo se recorta (iconos de un color, pequeños)."""
    halo = _halo_path(front, width)
    if layer:
        draw_back()
        p.save()
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        _fill(p, QColor(0, 0, 0), halo)
        p.restore()
        return
    p.save()
    clip = QPainterPath()
    clip.addRect(QRectF(-2, -2, 28, 28))
    p.setClipPath(clip.subtracted(halo.simplified()), Qt.IntersectClip)
    draw_back()
    p.restore()


def draw_weather(p: QPainter, cond: str, c, layer: bool = False) -> None:
    """Dibuja el estado `cond` en la rejilla 24×24. `c(clave)` da el color de cada parte."""
    if cond == "clear":
        _sun_shape(p, c, 12, 12, 4.6)
    elif cond == "clear-night":
        _fill(p, c("moon"), _moon_path(11, 13, 7.2))
        p.setBrush(c("star"))
        for sx, sy, r in ((18.6, 5.2, 1.1), (20.2, 10.4, 0.75)):
            p.drawEllipse(QPointF(sx, sy), r, r)
    elif cond in ("partly", "partly-night"):
        front = _cloud_path(5.5, 20.5)
        if cond == "partly":
            _gap(p, layer, front, 2.4, lambda: _sun_shape(p, c, 9, 9.2, 3.8))
        else:
            _gap(p, layer, front, 2.4, lambda: _fill(p, c("moon"), _moon_path(9, 9.5, 5.4)))
        _fill(p, c("cloud"), front)
    elif cond == "cloudy":
        front = _cloud_path(3.0, 19.5, 1.05)
        _gap(p, layer, front, 2.4, lambda: _fill(p, c("cloud-back"), _cloud_path(9.0, 13.0, 0.8)))
        _fill(p, c("cloud"), front)
    elif cond == "rain":
        _fill(p, c("cloud"), _cloud_path(4.5, 14.5))
        p.setPen(_pen(c("rain"), 1.9))
        for x in (7.5, 11.5, 15.5):
            p.drawLine(QPointF(x + 0.9, 17.0), QPointF(x - 0.6, 21.0))
    elif cond == "snow":
        _fill(p, c("cloud"), _cloud_path(4.5, 14.5))
        p.setBrush(c("snow"))
        for x, y in ((7.6, 18.0), (12.0, 20.6), (16.4, 18.0)):
            p.drawEllipse(QPointF(x, y), 1.35, 1.35)
    elif cond == "storm":
        parts = _bolt_parts()
        bolt = QPainterPath()
        bolt.setFillRule(Qt.WindingFill)
        for part in parts:
            bolt.addPath(part)
        _gap(p, layer, bolt, 2.2, lambda: _fill(p, c("cloud"), _cloud_path(4.5, 14.0)))
        for part in parts:
            _fill(p, c("bolt"), part)
    elif cond == "fog":
        _fill(p, c("cloud"), _cloud_path(4.5, 13.0))
        p.setPen(_pen(c("fog"), 1.9))
        p.drawLine(QPointF(4.0, 16.8), QPointF(17.0, 16.8))
        p.drawLine(QPointF(7.0, 20.4), QPointF(20.0, 20.4))


_WX_CACHE: dict[tuple, QImage] = {}


def weather_image(cond: str, side_px: int, mono: str | None = None) -> QImage:
    """Icono del tiempo ya pintado a `side_px` píxeles físicos (en caché)."""
    key = (cond, side_px, mono)
    img = _WX_CACHE.get(key)
    if img is None:
        if len(_WX_CACHE) > 120:
            _WX_CACHE.clear()
        img = QImage(side_px, side_px, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        q = QPainter(img)
        q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        q.scale(side_px / 24, side_px / 24)
        draw_weather(q, cond, lambda k: QColor(mono or WX_COLORS[k]), layer=True)
        q.end()
        _WX_CACHE[key] = img
    return img


def draw_weather_icon(p: QPainter, cond: str, rect: QRectF, alpha: float = 1.0, mono: str | None = None) -> None:
    """Icono del tiempo en color (o de un color con `mono`) dentro de `rect`, nítido a cualquier escala:
    se pinta al tamaño físico (con la escala de Windows) y se coloca alineado al píxel."""
    if alpha <= 0.003:
        return
    side = min(rect.width(), rect.height())
    t = p.transform()
    dev = p.device()
    dpr = dev.devicePixelRatioF() if dev is not None else 1.0
    scale = max(abs(t.m11()), 1e-6)
    px = max(4, round(side * scale * dpr))
    img = weather_image(cond, px, mono)
    size = px / (scale * dpr)
    x = rect.center().x() - size / 2
    y = rect.center().y() - size / 2
    if t.m12() == 0 and t.m21() == 0:  # sin giro: alineado a píxeles físicos, sin remuestreo borroso
        pt = t.map(QPointF(x, y))
        x += (round(pt.x() * dpr) - pt.x() * dpr) / (scale * dpr)
        y += (round(pt.y() * dpr) - pt.y() * dpr) / (scale * dpr)
    p.save()
    p.setOpacity(p.opacity() * alpha)
    p.drawImage(QRectF(x, y, size, size), img)
    p.restore()


def _wx_icon(cond: str):
    def fn(p, stroke, fill):
        draw_weather(p, cond, lambda _k: fill)
    return fn



def _widgets(p, stroke, fill):
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(4, 4, 7, 7), 2.2, 2.2)
    p.drawRoundedRect(QRectF(4, 13, 7, 7), 2.2, 2.2)
    p.drawRoundedRect(QRectF(13, 13, 7, 7), 2.2, 2.2)
    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawEllipse(QPointF(16.5, 7.5), 3.6, 3.6)


def _sparkle(p, stroke, fill):
    """Destello de cuatro puntas con uno pequeño al lado (Pregunta)."""
    def star(cx, cy, r, w):
        path = QPainterPath()
        path.moveTo(cx, cy - r)
        path.quadTo(cx + w, cy - w, cx + r, cy)
        path.quadTo(cx + w, cy + w, cx, cy + r)
        path.quadTo(cx - w, cy + w, cx - r, cy)
        path.quadTo(cx - w, cy - w, cx, cy - r)
        path.closeSubpath()
        return path

    p.setPen(Qt.NoPen)
    p.setBrush(fill)
    p.drawPath(star(10.5, 13, 8.2, 1.6))
    p.drawPath(star(18.4, 5.6, 3.6, 0.8))


def _translate(p, stroke, fill):
    """Dos bocadillos superpuestos: una "A" delante y líneas de texto detrás (Traducir)."""
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    front_r = QRectF(3.5, 3.5, 10, 9.5)
    gap = QPainterPath()
    gap.addRect(QRectF(-2, -2, 28, 28))
    hole = QPainterPath()
    hole.addRoundedRect(front_r.adjusted(-1.8, -1.8, 1.8, 1.8), 4.5, 4.5)
    p.save()
    p.setClipPath(gap.subtracted(hole))  # el de detrás no se ve a través del de delante
    p.drawRoundedRect(QRectF(9.5, 8.5, 11, 10), 3, 3)
    p.drawLine(QPointF(13.5, 18.5), QPointF(12.6, 20.8))
    p.drawLine(QPointF(14.6, 12.4), QPointF(17.6, 12.4))
    p.drawLine(QPointF(12.6, 15.4), QPointF(17.6, 15.4))
    p.restore()
    p.drawRoundedRect(front_r, 3, 3)
    p.setPen(_pen(stroke.color(), 1.6))
    p.drawLine(QPointF(6.5, 10.4), QPointF(8.5, 5.9))
    p.drawLine(QPointF(8.5, 5.9), QPointF(10.5, 10.4))
    p.drawLine(QPointF(7.3, 8.8), QPointF(9.7, 8.8))


def _scan(p, stroke, fill):
    """Esquinas de un visor con líneas de texto dentro (OCR)."""
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        cx, cy = 12 - 8 * sx, 12 - 8 * sy
        path = QPainterPath()
        path.moveTo(cx, cy + 4.5 * sy)
        path.lineTo(cx, cy + 1.8 * sy)
        path.quadTo(cx, cy, cx + 1.8 * sx, cy)
        path.lineTo(cx + 4.5 * sx, cy)
        p.drawPath(path)
    p.drawLine(QPointF(8, 9.5), QPointF(16, 9.5))
    p.drawLine(QPointF(8, 12.5), QPointF(16, 12.5))
    p.drawLine(QPointF(8, 15.5), QPointF(13, 15.5))


def _send(p, stroke, fill):
    """Flecha hacia arriba (enviar)."""
    p.setPen(_pen(stroke.color(), 2.3))
    p.setBrush(Qt.NoBrush)
    p.drawLine(QPointF(12, 18.5), QPointF(12, 6))
    p.drawLine(QPointF(6.8, 11), QPointF(12, 5.6))
    p.drawLine(QPointF(17.2, 11), QPointF(12, 5.6))


def _equals(p, stroke, fill):
    """Calculadora sencilla: marco con "=" (cálculo rápido)."""
    p.setPen(stroke)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(QRectF(4.5, 3.5, 15, 17), 3.5, 3.5)
    p.drawLine(QPointF(8.5, 10.5), QPointF(15.5, 10.5))
    p.drawLine(QPointF(8.5, 14.5), QPointF(15.5, 14.5))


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
    "pin": _pin, "pin-fill": _pin_fill,
}
_ICONS.update({f"wx-{c}": _wx_icon(c) for c in WEATHER_CONDITIONS})
_ICONS["widgets"] = _widgets
_ICONS.update({"sparkle": _sparkle, "translate": _translate, "scan": _scan, "send": _send, "equals": _equals})

ICON_NAMES = sorted(_ICONS)
