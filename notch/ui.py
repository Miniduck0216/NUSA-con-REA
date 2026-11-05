"""Piezas de dibujo del notch: tipografía, botones con hover animado, forma del notch.

Cada frame se pintan los controles y se registran sus zonas de clic (`Ui.hits`).
La ventana usa esas zonas para hover, clic y arrastre.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QRadialGradient

from .icons import draw_icon

FONT_FAMILIES = ["Segoe UI Variable Display", "Segoe UI Variable Text", "Segoe UI"]


# Cachés: se pintan los mismos textos con las mismas fuentes frame tras frame. Crear la fuente y sus
# métricas cada vez era una parte apreciable del gasto de CPU. Nadie modifica una fuente devuelta.
_FONTS: dict[tuple[int, int], QFont] = {}
_METRICS: dict[tuple[int, int], QFontMetricsF] = {}
_WIDTHS: dict[tuple[str, int, int], float] = {}


def font(px: float, weight: int = 400) -> QFont:
    key = (max(1, round(px)), int(weight))
    f = _FONTS.get(key)
    if f is None:
        f = QFont()
        f.setFamilies(FONT_FAMILIES)
        f.setPixelSize(key[0])
        f.setWeight(QFont.Weight(key[1]))
        _FONTS[key] = f
    return f


def _metrics(f: QFont) -> tuple[QFontMetricsF, tuple[int, int]]:
    key = (f.pixelSize(), f.weight().value if hasattr(f.weight(), "value") else int(f.weight()))
    m = _METRICS.get(key)
    if m is None:
        m = _METRICS[key] = QFontMetricsF(f)
    return m, key


def color(c: str | QColor, alpha: float = 1.0) -> QColor:
    q = QColor(c)
    q.setAlphaF(max(0.0, min(1.0, q.alphaF() * alpha)))
    return q


def elide(text: str, f: QFont, width: float) -> str:
    m, _ = _metrics(f)
    if text_width(text, f) <= width:  # lo normal: cabe entero, sin recortar
        return text
    return m.elidedText(text, Qt.ElideRight, max(0.0, width))


def text_width(text: str, f: QFont) -> float:
    m, key = _metrics(f)
    wkey = (text, key[0], key[1])
    w = _WIDTHS.get(wkey)
    if w is None:
        if len(_WIDTHS) > 4000:  # letras de canciones, avisos…: que no crezca sin fin
            _WIDTHS.clear()
        w = _WIDTHS[wkey] = m.horizontalAdvance(text)
    return w


def notch_path(r: QRectF, bottom_radius: float, top_radius: float, ear: float) -> QPainterPath:
    """Forma del notch. Con `ear` > 0, curvas cóncavas lo unen al borde superior de la pantalla
    (estilo clásico); con `ear` = 0 es una píldora flotante."""
    br = min(bottom_radius, r.height() / 2, r.width() / 2)
    tr = min(top_radius, r.height() / 2, r.width() / 2)
    x0, y0, x1, y1 = r.left(), r.top(), r.right(), r.bottom()
    path = QPainterPath()
    if ear > 0:
        path.moveTo(x0 - ear, y0)
        path.quadTo(x0, y0, x0, y0 + ear)
    else:
        path.moveTo(x0, y0 + tr)
        path.quadTo(x0, y0, x0 + tr, y0)
        path.lineTo(x1 - tr, y0)
        path.quadTo(x1, y0, x1, y0 + tr)
        path.lineTo(x1, y1 - br)
        path.quadTo(x1, y1, x1 - br, y1)
        path.lineTo(x0 + br, y1)
        path.quadTo(x0, y1, x0, y1 - br)
        path.closeSubpath()
        return path
    path.lineTo(x0, y1 - br)
    path.cubicTo(x0, y1 - br * 0.45, x0 + br * 0.45, y1, x0 + br, y1)
    path.lineTo(x1 - br, y1)
    path.cubicTo(x1 - br * 0.45, y1, x1, y1 - br * 0.45, x1, y1 - br)
    path.lineTo(x1, y0 + ear)
    path.quadTo(x1, y0, x1 + ear, y0)
    path.closeSubpath()
    return path


class Ui:
    """Contexto de un frame: pintor, escala, hover animado por id y registro de zonas de clic."""

    def __init__(self, p: QPainter, k: float, hover: dict[str, float], alpha: float = 1.0,
                 fs: float = 1.0, isc: float = 1.0) -> None:
        self.p = p
        self.k = k
        self.hover = hover
        self.alpha = alpha
        # Letra (fs) e iconos (isc) más grandes que el resto del dibujo: el panel abierto es pequeño,
        # pero su texto e iconos deben leerse bien.
        self.fs = fs
        self.isc = isc
        self.hits: list[tuple[str, QRectF]] = []

    def derive(self, alpha: float) -> "Ui":
        """Mismo contexto (escala, letra, iconos) con otra transparencia y sus propias zonas de clic."""
        return Ui(self.p, self.k, self.hover, alpha, self.fs, self.isc)

    def s(self, v: float) -> float:
        return v * self.k

    def font(self, px: float, weight: int = 400) -> QFont:
        """Fuente con la escala de letra de este contexto (úsala también para medir texto)."""
        return font(self.s(px) * self.font_boost(px), weight)

    def font_boost(self, px: float) -> float:
        """Aumento de letra según su tamaño: completo para texto pequeño (≤ 14 px), ninguno para los
        números grandes (≥ 34 px), que ya se leen bien y no caben si crecen."""
        if self.fs == 1.0:
            return 1.0
        t = min(1.0, max(0.0, (34 - px) / 20))
        return 1 + (self.fs - 1) * t

    def h(self, id_: str) -> float:
        return self.hover.get(id_, 0.0)

    def hit(self, id_: str, rect: QRectF) -> None:
        if self.alpha > 0.5:  # mientras se desvanece no se puede pulsar
            self.hits.append((id_, QRectF(rect)))

    def text(self, rect: QRectF, s: str, px: float, weight: int = 400, c="white", a: float = 1.0,
             align=Qt.AlignLeft | Qt.AlignVCenter, elide_text: bool = True) -> None:
        f = self.font(px, weight)
        self.p.setFont(f)
        self.p.setPen(color(c, a * self.alpha))
        if elide_text:
            s = elide(s, f, rect.width())
        self.p.drawText(rect, align, s)

    def icon(self, name: str, rect: QRectF, c="white", a: float = 1.0, width: float = 1.9) -> None:
        if self.isc != 1.0:  # crece desde su centro
            cx, cy = rect.center().x(), rect.center().y()
            w, h = rect.width() * self.isc, rect.height() * self.isc
            rect = QRectF(cx - w / 2, cy - h / 2, w, h)
        draw_icon(self.p, name, rect, color(c, a * self.alpha), width)

    def button(self, id_: str, rect: QRectF, icon: str | None = None, label: str | None = None,
               fill: str | None = None, icon_color: str = "white", round_: bool = True,
               bg_alpha: float = 0.13, enabled: bool = True, icon_max: float = 20) -> None:
        """Botón con fondo suave que se ilumina y crece un poco al pasar el ratón."""
        hv = self.h(id_) if enabled else 0.0
        grow = 1 + 0.045 * hv
        c = rect.center()
        r = QRectF(c.x() - rect.width() * grow / 2, c.y() - rect.height() * grow / 2,
                   rect.width() * grow, rect.height() * grow)
        p = self.p
        p.setPen(Qt.NoPen)
        a = self.alpha * (1.0 if enabled else 0.45)
        if fill:
            base = QColor(fill)
            p.setBrush(color(base.lighter(100 + int(18 * hv)), a))
        elif bg_alpha > 0:
            p.setBrush(QColor(255, 255, 255, int(255 * (bg_alpha + 0.09 * hv) * a)))
        else:
            p.setBrush(QColor(255, 255, 255, int(255 * 0.12 * hv * a)))
        radius = r.height() / 2 if round_ else self.s(10)
        p.drawRoundedRect(r, radius, radius)
        # El icono ya crece en self.icon (isc): aquí se calcula su tamaño base.
        isz = min(r.height() * 0.52, self.s(icon_max), r.height() * 0.68 / self.isc)
        if label:
            f = self.font(12.5, 500)
            tw = text_width(label, f)
            ie = isz * self.isc  # ancho real del icono dibujado
            total = (ie + self.s(6) if icon else 0) + tw
            x = r.center().x() - total / 2
            if icon:
                cx = x + ie / 2
                self.icon(icon, QRectF(cx - isz / 2, r.center().y() - isz / 2, isz, isz), icon_color,
                          a / max(self.alpha, 1e-6))
                x += ie + self.s(6)
            p.setFont(f)
            p.setPen(color("white", a))
            p.drawText(QRectF(x, r.top(), tw + 2, r.height()), Qt.AlignLeft | Qt.AlignVCenter, label)
        elif icon:
            self.icon(icon, QRectF(c.x() - isz / 2, c.y() - isz / 2, isz, isz), icon_color, a / max(self.alpha, 1e-6))
        if enabled:
            self.hit(id_, r)

    def bar(self, rect: QRectF, fraction: float, fill: str = "white", track_alpha: float = 0.18) -> None:
        p = self.p
        p.setPen(Qt.NoPen)
        rad = rect.height() / 2
        p.setBrush(QColor(255, 255, 255, int(255 * track_alpha * self.alpha)))
        p.drawRoundedRect(rect, rad, rad)
        if fraction > 0:
            w = max(rect.height(), rect.width() * min(1.0, fraction))
            p.setBrush(color(fill, self.alpha))
            p.drawRoundedRect(QRectF(rect.left(), rect.top(), w, rect.height()), rad, rad)

    def ring(self, center: QPointF, radius: float, fraction: float, c: str, width: float,
             track_alpha: float = 0.16, start_deg: float = 90, span_deg: float = 360) -> None:
        p = self.p
        box = QRectF(center.x() - radius, center.y() - radius, 2 * radius, 2 * radius)
        pen = QPen(QColor(255, 255, 255, int(255 * track_alpha * self.alpha)), width)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawArc(box, int(start_deg * 16), -int(span_deg * 16))
        if fraction > 0.001:
            pen.setColor(color(c, self.alpha))
            p.setPen(pen)
            p.drawArc(box, int(start_deg * 16), -int(span_deg * 16 * min(1.0, fraction)))

    def app_badge(self, rect: QRectF, img: QImage | None, accent: str, name: str, glow: float = 0.0) -> None:
        """Logo de una app. Con logo: la imagen tal cual (cada app trae su forma) con un halo de su color.
        Sin logo: cuadrado redondeado de su color con la inicial."""
        p = self.p
        if glow > 0.01:
            c = rect.center()
            rad = rect.width() * 0.95
            g = QRadialGradient(c, rad)
            g.setColorAt(0.35, color(accent, 0.38 * glow * self.alpha))
            g.setColorAt(1.0, QColor(0, 0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawEllipse(c, rad, rad)
        if img is not None and not img.isNull():
            p.save()
            p.setOpacity(p.opacity() * self.alpha)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect, img)
            p.restore()
            return
        p.setPen(Qt.NoPen)
        p.setBrush(color(accent, self.alpha))
        p.drawRoundedRect(rect, rect.width() * 0.26, rect.width() * 0.26)
        self.text(rect, (name.strip()[:1] or "?").upper(), rect.height() * 0.5, 700, "white", 1, Qt.AlignCenter)


def logo_image(logo) -> QImage | None:
    """Logo de un aviso a QImage: bytes de imagen o (ancho, alto, BGRA premultiplicado)."""
    if logo is None:
        return None
    if isinstance(logo, (bytes, bytearray)):
        img = QImage.fromData(bytes(logo))
        return None if img.isNull() else img
    try:
        w, h, data = logo
        img = QImage(data, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()  # copia: data es temporal
        return None if img.isNull() else img
    except (TypeError, ValueError):
        return None
