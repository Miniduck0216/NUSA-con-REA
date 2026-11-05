"""Páginas del panel abierto. Cada página pinta en el rectángulo de contenido `C` y registra
sus botones en `ui`. Las acciones se atienden en NotchWindow._on_action.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QRadialGradient

from . import prayer
from .anim import clamp01, lerp
from .settings import minutes_to_hhmm
from .timers import IDLE, LONG_BREAK, SHORT_BREAK, WORK
from .ui import Ui, color, font, text_width


@dataclass(frozen=True)
class Page:
    key: str
    title: str
    accent_word: str
    accent: str
    icon: str
    paint: Callable


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


# ---------------------------------------------------------------- música

def paint_music(ui: Ui, C: QRectF, w, now: float) -> None:
    """Música. Normal: carátula grande + título, barra de progreso ancha y controles centrados.
    Con letras: columna izquierda compacta (carátula, título, barra, controles) y letras grandes a la derecha."""
    s = ui.s
    m = w.media_state()
    split = clamp01(w.lyrics_split.value)  # 0 normal … 1 letras a la derecha
    enabled = m is not None
    pos = w.media_position(m, now) if m else 0.0
    dur = m.duration if m else 0.0
    title = m.title if m else "Nada sonando"
    sub = (m.artist or m.album) if m else "Pon música en Spotify, Apple Music o YouTube"

    # columna de la música: todo el ancho en normal, ~45 % con letras
    col_w = lerp(C.width(), C.width() * 0.45, split)
    col = QRectF(C.left(), C.top(), col_w, C.height())

    art_size = lerp(s(70), s(58), split)
    art = QRectF(col.left(), col.top() + s(2), art_size, art_size)
    _paint_art(ui, art, w)

    tx = art.right() + lerp(s(20), s(14), split)
    tw = col.right() - tx - s(4)
    ui.text(QRectF(tx, art.center().y() - s(24), tw, s(26)), title, lerp(19, 16, split), 700)
    ui.text(QRectF(tx, art.center().y() + s(2), tw, s(20)), sub, lerp(14, 12.5, split), 500, "white", 0.55)

    # barra de progreso: ancha, con los tiempos a los lados (clic para saltar)
    py = art.bottom() + lerp(s(14), s(13), split)
    time_px = lerp(13, 12, split)
    tf = ui.font(time_px, 600)
    left_w = text_width("00:00", tf) + s(10)
    right_w = text_width("-00:00", tf) + s(10)
    hv = ui.h("m-seek")
    thick = s(5) + s(3) * hv
    bar = QRectF(col.left() + left_w, py - thick / 2, col.width() - left_w - right_w, thick)
    ui.text(QRectF(col.left(), py - s(10), left_w, s(20)), fmt_time(pos), time_px, 600, "white", 0.8)
    ui.text(QRectF(bar.right() + s(8), py - s(10), right_w, s(20)), "-" + fmt_time(max(0, dur - pos)), time_px, 600,
            "white", 0.8, Qt.AlignRight | Qt.AlignVCenter)
    ui.bar(bar, pos / dur if dur else 0.0, w.art_accent if hv > 0.05 else "white", 0.22)
    if m and m.can_seek:
        ui.hit("m-seek", bar.adjusted(0, -s(9), 0, s(9)))

    # controles: anterior / reproducir / siguiente al centro; letras a la izquierda; volumen a la derecha
    cy = py + lerp(s(27), s(26), split)
    cx = col.center().x()
    big = s(44)
    ui.button("m-prev", QRectF(cx - s(78), cy - s(20), s(44), s(40)), "prev", bg_alpha=0, enabled=enabled, icon_max=24)
    ui.button("m-toggle", QRectF(cx - big / 2, cy - big / 2, big, big), "pause" if (m and m.playing) else "play",
              bg_alpha=0, enabled=enabled, icon_max=28)
    ui.button("m-next", QRectF(cx + s(34), cy - s(20), s(44), s(40)), "next", bg_alpha=0, enabled=enabled, icon_max=24)
    ui.button("m-lyrics", QRectF(col.left(), cy - s(18), s(36), s(36)), "lyrics",
              bg_alpha=0.16 if w.lyrics_open else 0, enabled=enabled and w.settings.show_lyrics, icon_max=22,
              icon_color=w.art_accent if w.lyrics_open else "white")
    if split < 0.6:  # con letras no hay sitio: el volumen se queda en la vista normal
        sub_ui = ui.derive(ui.alpha * (1 - split / 0.6))
        sub_ui.button("m-mute", QRectF(col.right() - s(36), cy - s(18), s(36), s(36)),
                      "mute" if w.audio_muted else "volume", bg_alpha=0, icon_max=22)
        ui.hits.extend(sub_ui.hits)

    if split > 0.02:
        x = col.right() + s(14)
        p = ui.p
        p.setPen(QPen(QColor(255, 255, 255, int(28 * ui.alpha * split)), 1))
        p.drawLine(QPointF(x, C.top() + s(4)), QPointF(x, C.bottom() - s(4)))
        _paint_lyrics(ui, QRectF(x + s(18), C.top() - s(6), C.right() - x - s(18), C.height() + s(12)), w, now, split)


def _paint_art(ui: Ui, r: QRectF, w) -> None:
    p = ui.p
    path = QPainterPath()
    rad = r.width() * 0.18
    path.addRoundedRect(r, rad, rad)
    p.save()
    p.setClipPath(path)
    img = w.art_image
    if img is not None and not img.isNull():
        side = min(img.width(), img.height())
        src = QRectF((img.width() - side) / 2, (img.height() - side) / 2, side, side)
        p.setOpacity(ui.alpha)
        p.drawImage(r, img, src)
        p.setOpacity(1.0)
    else:
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, color("#2c2c30", ui.alpha))
        g.setColorAt(1, color("#1a1a1d", ui.alpha))
        p.fillRect(r, g)
        isz = r.width() * 0.42
        ui.icon("music", QRectF(r.center().x() - isz / 2, r.center().y() - isz / 2, isz, isz), "white", 0.45)
    p.restore()


def _paint_lyrics(ui: Ui, R: QRectF, w, now: float, split: float) -> None:
    """Letras grandes. Cada línea se ajusta en varias filas (no se corta con "…"); la actual en blanco,
    las ya cantadas tenues y las que vienen algo más claras. Se desplazan con muelle; clic para saltar."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QFontMetricsF

    p = ui.p
    m = w.media_state()
    state = w.lyrics_for(m)
    a = clamp01(split * 1.6)
    if state in (None, "loading"):
        ui.text(R, "Buscando letra…", 15, 600, "white", 0.5 * a, Qt.AlignCenter)
        return
    if state == "none":
        ui.text(R, "Sin letra sincronizada para esta canción", 14, 600, "white", 0.5 * a,
                Qt.AlignCenter | Qt.TextWordWrap, elide_text=False)
        return
    lines = state
    current = w.current_lyric_index(lines, w.media_position(m, now))
    f = ui.font(15, 700)  # con el aumento de letra del panel sigue siendo la letra grande, y caben 2–3 líneas
    fm = QFontMetricsF(f)
    gap = ui.s(8)
    width = R.width()
    heights = []
    for _, text in lines:
        br = fm.boundingRect(QRectF(0, 0, width, 10000), Qt.TextWordWrap | Qt.AlignLeft, text or "♪")
        heights.append(br.height())
    tops = [0.0]
    for h in heights[:-1]:
        tops.append(tops[-1] + h + gap)

    def center_of(i: float) -> float:
        i = max(0.0, min(len(lines) - 1.0, i))
        lo = int(math.floor(i))
        hi = min(lo + 1, len(lines) - 1)
        c_lo = tops[lo] + heights[lo] / 2
        c_hi = tops[hi] + heights[hi] / 2
        return lerp(c_lo, c_hi, i - lo)

    focus = center_of(w.lyric_scroll.value if w.lyric_scroll.value >= 0 else 0.0)
    p.save()
    p.setClipRect(R)
    p.setFont(f)
    for i, (t, text) in enumerate(lines):
        y = R.center().y() + (tops[i] - focus)
        if y + heights[i] < R.top() or y > R.bottom():
            continue
        rect = QRectF(R.left(), y, width, heights[i])
        hv = ui.h(f"lyr-{i}")
        # Resaltado continuo: sigue al muelle del desplazamiento, así la línea se enciende y la anterior
        # se apaga a la vez (fundido), sin saltar de golpe al cambiar de verso.
        d = clamp01(abs(i - w.lyric_scroll.value))
        alpha = lerp(1.0, 0.32 if i < w.lyric_scroll.value else 0.52, d) + 0.25 * hv * d
        # cerca de los bordes la línea se desvanece (sin tapar el resplandor de fondo)
        mid = y + heights[i] / 2
        edge = clamp01(min(mid - R.top(), R.bottom() - mid) / ui.s(34))
        p.setPen(color("white", alpha * a * ui.alpha * edge))
        p.drawText(rect, Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignVCenter, text or "♪")
        ui.hit(f"lyr-{i}", rect.intersected(R))
    p.restore()


# ---------------------------------------------------------------- enfoque

PHASE_LABEL = {WORK: "Enfoque", SHORT_BREAK: "Descanso corto", LONG_BREAK: "Descanso largo", IDLE: "Listo para empezar"}


def paint_focus(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    pomo = w.pomo
    running = pomo.phase != IDLE and not pomo.paused
    accent = "#ff453a" if pomo.phase in (WORK, IDLE) else "#30d158"
    center = QPointF(C.left() + s(62), C.center().y() - s(2))
    radius = s(50)

    # halo que respira mientras corre
    if running:
        pulse = 0.5 + 0.5 * math.sin(now * 2.2)
        g = QRadialGradient(center, radius * 1.45)
        g.setColorAt(0.55, color(accent, (0.18 + 0.12 * pulse) * ui.alpha))
        g.setColorAt(1.0, QColor(0, 0, 0, 0))
        ui.p.setPen(Qt.NoPen)
        ui.p.setBrush(g)
        ui.p.drawEllipse(center, radius * 1.45, radius * 1.45)
    ui.p.setPen(Qt.NoPen)
    ui.p.setBrush(color(accent, 0.16 * ui.alpha))
    ui.p.drawEllipse(center, radius - s(10), radius - s(10))
    ui.ring(center, radius, max(0.0, w.focus_ring.value), accent, s(9))
    isz = s(44)
    ui.icon("timer", QRectF(center.x() - isz / 2, center.y() - isz / 2, isz, isz), "white", 1.0, 2.0)

    right = QRectF(C.left() + s(140), C.top(), C.width() - s(140), C.height())
    remaining = pomo.remaining(now) if pomo.phase != IDLE else pomo.work_s
    time_rect = QRectF(right.left(), right.top() + s(2), right.width() - s(46), s(52))
    ui.text(time_rect, fmt_time(remaining), 44, 700, "white", 1.0, Qt.AlignCenter)
    tw = text_width(fmt_time(remaining), ui.font(44, 700))
    ui.button("p-reset", QRectF(time_rect.center().x() + tw / 2 + s(12), time_rect.center().y() - s(17), s(34), s(34)),
              "reset", enabled=pomo.phase != IDLE)
    label = PHASE_LABEL[pomo.phase] + (" · en pausa" if pomo.paused else "")
    ui.text(QRectF(right.left(), right.top() + s(54), right.width() - s(46), s(18)), label, 12.5, 500,
            "white", 0.55, Qt.AlignCenter)

    by = right.top() + s(84)
    mid = time_rect.center().x()
    ui.button("p-short", QRectF(mid - s(176), by, s(120), s(38)), "cup", "Descanso")
    ui.button("p-toggle", QRectF(mid - s(42), by, s(84), s(38)), "pause" if running else "play", fill=accent)
    ui.button("p-focus", QRectF(mid + s(56), by, s(120), s(38)), "target", "Enfoque")


# ---------------------------------------------------------------- agua

def paint_water(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    water = w.water
    blue = "#0a84ff"
    left = QRectF(C.left(), C.top(), C.width() * 0.56, C.height())
    liters = water.drank_ml / 1000
    big = f"{liters:.1f}".rstrip("0").rstrip(".") if liters else "0"
    f_big = ui.font(36, 700)
    bw = text_width(big, f_big)
    ui.text(QRectF(left.left(), left.top(), bw + s(4), s(46)), big, 36, 700)
    ui.text(QRectF(left.left() + bw + s(8), left.top() + s(14), s(110), s(26)),
            f"/ {water.goal_ml / 1000:g} L", 16, 500, "white", 0.55)
    ui.button("w-bell", QRectF(left.right() - s(56), left.top() + s(8), s(48), s(28)),
              "bell", fill=blue if w.settings.water_on else None, bg_alpha=0.14)

    pct = round(water.fraction() * 100)
    nxt = next((t for t in water.schedule() if t > datetime.now().hour * 60 + datetime.now().minute), None)
    info = f"Hoy · {pct}%" + (f" · Próximo {minutes_to_hhmm(nxt)}" if nxt and water.enabled else "")
    ui.text(QRectF(left.left(), left.top() + s(44), left.width(), s(22)), info, 12, 500, "white", 0.6)
    ui.bar(QRectF(left.left(), left.top() + s(70), left.width() - s(8), s(6)), w.water_gauge.value, "#64d2ff")
    ui.button("w-drink", QRectF(left.left(), left.top() + s(86), s(104), s(36)), "drop", "Beber", fill=blue)
    ui.button("w-settings", QRectF(left.left() + s(114), left.top() + s(86), s(112), s(36)), "sliders", "Ajustes")

    ui.p.setPen(QPen(QColor(255, 255, 255, int(30 * ui.alpha)), 1))
    sep_x = left.right() + s(12)
    ui.p.drawLine(QPointF(sep_x, C.top() + s(6)), QPointF(sep_x, C.bottom() - s(6)))

    center = QPointF((sep_x + C.right()) / 2, C.center().y() + s(4))
    r = s(48)
    frac = w.water_gauge.value
    ui.ring(center, r, frac, "#64d2ff", s(10), 0.12, start_deg=225, span_deg=270)
    ang = math.radians(225 - 270 * min(1.0, frac))
    dot = QPointF(center.x() + r * math.cos(ang), center.y() - r * math.sin(ang))
    ui.p.setPen(Qt.NoPen)
    ui.p.setBrush(color("#64d2ff", ui.alpha))
    ui.p.drawEllipse(dot, s(7), s(7))
    ui.text(QRectF(center.x() - s(40), center.y() - s(22), s(80), s(32)), str(pct), 28, 700, "white", 1, Qt.AlignCenter)
    ui.icon("drop", QRectF(center.x() - s(14), center.y() + s(12), s(12), s(12)), "#64d2ff")
    ui.text(QRectF(center.x(), center.y() + s(9), s(20), s(18)), "%", 12, 600, "white", 0.8)


# ---------------------------------------------------------------- estante

SHELF_TILE_W = 100
SHELF_TILE_GAP = 10
CLIP_CARD_W = 118
CLIP_CARD_GAP = 12


def shelf_strip(C: QRectF, k: float) -> QRectF:
    """Zona por donde se desplazan los archivos (también la usa la rueda del ratón)."""
    return QRectF(C.left() + 6 * k, C.top(), C.width() - 12 * k, C.height())


def shelf_max_scroll(n: int, strip_w: float, k: float) -> float:
    total = n * SHELF_TILE_W * k + max(0, n - 1) * SHELF_TILE_GAP * k
    return max(0.0, total - strip_w)


def paint_shelf(ui: Ui, C: QRectF, w, now: float) -> None:
    """Estante con dos vistas (selector en la cabecera): archivos y, si está activo, el portapapeles."""
    if w.settings.clipboard_on and w.shelf_view == "clip":
        _paint_clipboard(ui, C, w)
        return
    s = ui.s
    p = ui.p
    files = w.shelf.paths
    drag = w.drag_glow.value
    zone = QRectF(C.left() + s(30), C.top() + s(2), C.width() - s(60), C.height() - s(4))
    if not files or drag > 0.02:  # el marco discontinuo solo vacío o mientras arrastras encima
        pen = QPen(color("#ffd60a" if drag > 0.05 else "white", ((0.28 if not files else 0) + 0.5 * drag) * ui.alpha),
                   s(1.6))
        pen.setDashPattern([4, 3])
        p.setPen(pen)
        p.setBrush(color("#ffd60a", 0.08 * drag * ui.alpha))
        p.drawRoundedRect(zone, s(18), s(18))
    if not files:
        isz = s(30)
        bob = s(3) * math.sin(time.monotonic() * 3.0) * drag  # el icono flota mientras arrastras encima
        ui.icon("tray", QRectF(zone.center().x() - isz / 2, zone.top() + zone.height() * 0.16 + bob, isz, isz),
                "#ffd60a" if drag > 0.05 else "white", 0.9)
        ui.text(QRectF(zone.left(), zone.center().y() - s(4), zone.width(), s(26)), "Suelta archivos aquí",
                15, 600, "white", 1, Qt.AlignCenter)
        ui.text(QRectF(zone.left() + s(10), zone.center().y() + s(24), zone.width() - s(20), s(20)),
                "Clic para abrir · arrástralos fuera para copiarlos",
                11, 400, "white", 0.5, Qt.AlignCenter)
        ui.hit("s-zone", zone)
        return

    # Tira desplazable con TODOS los archivos (rueda del ratón para moverla).
    strip = shelf_strip(C, ui.k)
    tile_w, gap = s(SHELF_TILE_W), s(SHELF_TILE_GAP)
    total = len(files) * tile_w + (len(files) - 1) * gap
    scroll = w.shelf_scroll.value
    x0 = strip.left() + max(0.0, (strip.width() - total) / 2) - scroll  # centrados si caben
    p.save()
    p.setClipRect(strip)
    from .data import describe_path

    for i, path in enumerate(files):
        x = x0 + i * (tile_w + gap)
        if x + tile_w < strip.left() - s(4) or x > strip.right() + s(4):
            continue
        hv = ui.h(f"s-file-{i}")
        r = QRectF(x, C.top() + s(4) - s(3) * hv, tile_w, C.height() - s(14))
        if hv > 0.01:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(22 * hv * ui.alpha)))
            p.drawRoundedRect(r, s(16), s(16))
        isz = s(60)
        icon_r = QRectF(r.center().x() - isz / 2, r.top() + s(10), isz, isz)
        pix = w.file_pixmap(path, round(isz * 2))
        if pix is not None and not pix.isNull():
            p.setOpacity(ui.alpha)
            if w.is_thumbnail(path):  # miniatura de imagen: esquinas redondeadas
                clip = QPainterPath()
                clip.addRoundedRect(icon_r, s(12), s(12))
                p.save()
                p.setClipPath(clip, Qt.IntersectClip)
                side = min(pix.width(), pix.height())
                src = QRectF((pix.width() - side) / 2, (pix.height() - side) / 2, side, side)
                p.drawPixmap(icon_r, pix, src)
                p.restore()
            else:
                p.drawPixmap(icon_r.toRect(), pix)
            p.setOpacity(1.0)
        else:
            ui.icon("file", icon_r, "#ffd60a")
        ui.text(QRectF(r.left() + s(4), icon_r.bottom() + s(8), r.width() - s(8), s(18)), path.name, 12.5, 650,
                "white", 1, Qt.AlignHCenter | Qt.AlignVCenter)
        ui.text(QRectF(r.left() + s(4), icon_r.bottom() + s(26), r.width() - s(8), s(16)), describe_path(path),
                10.5, 500, "white", 0.5, Qt.AlignHCenter | Qt.AlignVCenter)
        ui.hit(f"s-file-{i}", r.intersected(strip))
    p.restore()
    # bordes que se funden cuando hay más archivos fuera de la vista
    max_scroll = shelf_max_scroll(len(files), strip.width(), ui.k)
    for edge, visible in ((0, scroll > 1), (1, scroll < max_scroll - 1)):
        if not visible:
            continue
        fw = s(28)
        rect = QRectF(strip.left() if edge == 0 else strip.right() - fw, strip.top(), fw, strip.height())
        g = QLinearGradient(rect.left(), 0, rect.right(), 0)
        dark, clear = QColor(0, 0, 0, int(240 * ui.alpha)), QColor(0, 0, 0, 0)
        g.setColorAt(0, dark if edge == 0 else clear)
        g.setColorAt(1, clear if edge == 0 else dark)
        p.fillRect(rect, g)
    ui.hit("s-zone", strip)


def _paint_clipboard(ui: Ui, C: QRectF, w) -> None:
    """Portapapeles: tarjetas con el texto copiado y hace cuánto. Clic para volver a copiar."""
    import time as _time

    from .data import time_ago

    s = ui.s
    p = ui.p
    items = w.clips.items
    if not items:
        isz = s(30)
        ui.icon("copy", QRectF(C.center().x() - isz / 2, C.top() + s(22), isz, isz), "white", 0.45)
        ui.text(QRectF(C.left(), C.top() + s(62), C.width(), s(22)), "Nada copiado todavía", 14, 600, "white", 0.8,
                Qt.AlignCenter)
        ui.text(QRectF(C.left(), C.top() + s(84), C.width(), s(18)),
                "Lo que copies aparecerá aquí (no se guarda lo marcado como sensible)", 11, 500, "white", 0.5,
                Qt.AlignCenter)
        return
    card_w, card_h, gap = s(CLIP_CARD_W), s(102), s(CLIP_CARD_GAP)  # deja sitio al pie de página
    t = _time.monotonic()
    strip = QRectF(C.left(), C.top() - s(4), C.width(), card_h + s(10))
    p.save()
    p.setClipRect(strip)
    for i, text in enumerate(items):  # todos, en una tira que se desplaza con la rueda
        r = QRectF(C.left() + i * (card_w + gap) - w.clip_scroll.value, C.top() + s(2), card_w, card_h)
        if r.right() < strip.left() or r.left() > strip.right():
            continue
        hv = ui.h(f"s-clip-{i}")
        lift = s(3) * hv  # la tarjeta se eleva un poco al pasar el ratón
        r = r.translated(0, -lift)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, int((20 + 18 * hv) * ui.alpha)))
        p.drawRoundedRect(r, s(16), s(16))
        f = ui.font(11.5, 600)
        p.setFont(f)
        p.setPen(color("white", ui.alpha))
        body = QRectF(r.left() + s(10), r.top() + s(9), r.width() - s(20), r.height() - s(32))
        p.save()
        p.setClipRect(body)  # el texto largo se corta dentro de la tarjeta, sin pisar la hora
        p.drawText(body, Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, " ".join(text.split())[:90])
        p.restore()
        ui.text(QRectF(r.left() + s(10), r.bottom() - s(22), r.width() - s(20), s(16)),
                time_ago(w.clips.times.get(text), _time.time()), 10.5, 500, "white", 0.45)
        if w.copied_flash and w.copied_flash[0] == i and t - w.copied_flash[1] < 1.2:
            a = 1 - (t - w.copied_flash[1]) / 1.2  # "Copiado" se desvanece sobre la tarjeta
            p.setBrush(color("#30d158", 0.22 * a * ui.alpha))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, s(16), s(16))
            ui.icon("check", QRectF(r.right() - s(30), r.top() + s(10), s(20), s(20)), "#30d158", a)
        ui.hit(f"s-clip-{i}", r.intersected(strip))
    p.restore()
    max_scroll = max(0.0, len(items) * (card_w + gap) - gap - C.width())
    for edge, visible in ((0, w.clip_scroll.value > 1), (1, w.clip_scroll.value < max_scroll - 1)):
        if visible:  # bordes que se funden si hay más tarjetas fuera de la vista
            fw = s(28)
            rect = QRectF(strip.left() if edge == 0 else strip.right() - fw, strip.top(), fw, strip.height())
            g = QLinearGradient(rect.left(), 0, rect.right(), 0)
            dark, clear = QColor(0, 0, 0, int(240 * ui.alpha)), QColor(0, 0, 0, 0)
            g.setColorAt(0, dark if edge == 0 else clear)
            g.setColorAt(1, clear if edge == 0 else dark)
            p.fillRect(rect, g)
    ui.hit("s-zone", strip)
    n = len(items)
    more = " · rueda del ratón para ver más" if max_scroll > 1 else ""
    ui.text(QRectF(C.left(), C.bottom() - s(18), C.width(), s(18)),
            f"{n} elemento{'s' if n != 1 else ''} · clic para copiar{more}", 11.5, 500, "white", 0.5)


# ---------------------------------------------------------------- tareas

def paint_todo(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    done, total = w.todo.progress()
    big = f"{done}/{total}"
    ui.text(QRectF(C.left(), C.top(), s(170), s(50)), big, 40, 700)
    if w.settings.today_page:
        bw = text_width(big, ui.font(40, 700))
        ui.button("t-calendar", QRectF(C.left() + bw + s(14), C.top() + s(8), s(34), s(34)), "calendar")
    ui.text(QRectF(C.left(), C.top() + s(50), s(180), s(18)), "Tareas hechas hoy", 12.5, 500, "white", 0.55)
    ui.button("t-add", QRectF(C.left(), C.top() + s(86), s(104), s(36)), "plus", "Añadir")
    ui.button("t-edit", QRectF(C.left() + s(112), C.top() + s(86), s(96), s(36)), "pencil", "Editar",
              enabled=w.todo_sel is not None)

    card = QRectF(C.left() + s(218), C.top(), C.width() - s(218), C.height())
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, int(16 * ui.alpha)))
    p.drawRoundedRect(card, s(18), s(18))
    tasks = w.todo.tasks
    editing = w.editing_task is not None  # ojo: editar la tarea 0 da índice 0, que es "falso"
    top = card.top() + (s(42) if editing else s(8))
    if editing:  # guardar / cancelar junto al cuadro de texto
        ui.button("t-save", QRectF(card.right() - s(66), card.top() + s(7), s(28), s(28)), "check",
                  fill="#30d158", icon_color="black")
        ui.button("t-cancel", QRectF(card.right() - s(34), card.top() + s(7), s(28), s(28)), "close")
    if not tasks and not editing:
        isz = s(34)
        ui.icon("checklist", QRectF(card.center().x() - isz / 2, card.center().y() - s(30), isz, isz), "white", 0.45)
        ui.text(QRectF(card.left(), card.center().y() + s(8), card.width(), s(22)), "Sin tareas.", 14, 500,
                "white", 0.5, Qt.AlignCenter)
        return
    row_h = s(34)
    p.save()
    p.setClipRect(card.adjusted(0, s(4), 0, -s(4)))
    for i, t in enumerate(tasks):
        y = top + (i - w.todo_scroll) * row_h
        if y < card.top() - row_h or y > card.bottom():
            continue
        row = QRectF(card.left() + s(8), y, card.width() - s(16), row_h - s(4))
        hv = ui.h(f"t-row-{i}")
        if t.done:  # hecha: fila en verde suave
            p.setPen(Qt.NoPen)
            p.setBrush(color("#30d158", (0.17 + 0.06 * hv) * ui.alpha))
            p.drawRoundedRect(row, s(9), s(9))
        elif w.todo_sel == i or hv > 0.01:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, int(((18 if w.todo_sel == i else 0) + 14 * hv) * ui.alpha)))
            p.drawRoundedRect(row, s(9), s(9))
        circle = QRectF(row.left() + s(6), row.center().y() - s(9), s(18), s(18))
        chv = ui.h(f"t-check-{i}")
        p.setPen(QPen(color("#30d158" if t.done else "white", (0.9 if t.done else 0.5 + 0.4 * chv) * ui.alpha), s(1.6)))
        p.setBrush(color("#30d158", ui.alpha) if t.done else Qt.NoBrush)
        p.drawEllipse(circle)
        if t.done:
            ui.icon("check", circle.adjusted(s(2), s(2), -s(2), -s(2)), "black")
        when = ""
        if t.due:
            when = f"{t.due:%H:%M}"  # solo el inicio: con la letra del panel el rango no cabe
        ui.hit(f"t-row-{i}", row)
        # Al pasar el ratón (o con la fila elegida) la hora deja sitio a una papelera.
        show_del = max(hv, ui.h(f"t-del-{i}"), 1.0 if w.todo_sel == i else 0.0)
        # El título termina antes de la hora (medida real) para no montarse sobre ella.
        when_w = text_width(when, ui.font(11.5, 500)) + s(10) if when else 0
        title_w = max(s(40), row.right() - s(6) - s(26) * show_del - when_w - (circle.right() + s(10)))
        ui.text(QRectF(circle.right() + s(10), row.top(), title_w, row.height()), t.title, 13,
                500, "white", 0.45 if t.done else 1)
        ui.text(QRectF(row.right() - s(6) - s(26) * show_del - when_w, row.top(), when_w, row.height()), when, 11.5, 500,
                "white", 0.5, Qt.AlignRight | Qt.AlignVCenter)
        if show_del > 0.05:
            sub = ui.derive(ui.alpha * show_del)
            sub.button(f"t-del-{i}", QRectF(row.right() - s(28), row.center().y() - s(12), s(24), s(24)), "trash",
                       bg_alpha=0, icon_color="#ff453a")
            ui.hits.extend(sub.hits)
        if t.done:  # tachado que se dibuja sobre la tarea hecha
            tw = min(text_width(t.title, ui.font(13, 500)), title_w)
            p.setPen(QPen(QColor(255, 255, 255, int(110 * ui.alpha)), s(1.4)))
            y_mid = row.center().y() + s(0.5)
            p.drawLine(QPointF(circle.right() + s(10), y_mid), QPointF(circle.right() + s(10) + tw, y_mid))
        ui.hit(f"t-check-{i}", circle.adjusted(-s(4), -s(4), s(4), s(4)))
    p.restore()


# ---------------------------------------------------------------- hoy

def paint_today(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    left = QRectF(C.left(), C.top(), C.width() * 0.52, C.height())
    # Dos avisos (con la letra del panel no caben tres), centrados en vertical.
    items = w.feed.items[:2]
    row_h, gap = s(50), s(8)
    top = left.center().y() - (len(items) * (row_h + gap) - gap) / 2
    if not items:
        ui.icon("bell", QRectF(left.center().x() - s(15), left.top() + s(26), s(30), s(30)), "white", 0.45)
        ui.text(QRectF(left.left(), left.top() + s(64), left.width(), s(20)), "Sin avisos nuevos", 14, 600,
                "white", 0.8, Qt.AlignCenter)
        ui.text(QRectF(left.left(), left.top() + s(84), left.width(), s(18)), "Estás al día", 12, 500, "white",
                0.5, Qt.AlignCenter)
    for i, n in enumerate(items):
        r = QRectF(left.left(), top + i * (row_h + gap), left.width(), row_h)
        img, accent = w.app_brand(n)
        # Fila teñida con el color de la app: degradado suave desde el logo.
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, color(accent, 0.16 * ui.alpha))
        g.setColorAt(0.6, QColor(255, 255, 255, int(14 * ui.alpha)))
        g.setColorAt(1, QColor(255, 255, 255, int(14 * ui.alpha)))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(r, s(12), s(12))
        ui.app_badge(QRectF(r.left() + s(9), r.center().y() - s(15), s(30), s(30)), img, accent, n.app)
        tw = r.width() - s(48) - (s(30) if i == len(items) - 1 else 0)  # la última deja sitio a la papelera
        ui.text(QRectF(r.left() + s(46), r.top() + s(4), tw, s(22)), n.app, 12.5, 650, accent)
        sub = n.title + (f" — {n.body}" if w.feed.preview and n.body else "")
        ui.text(QRectF(r.left() + s(46), r.top() + s(25), tw, s(20)), sub, 11, 500, "white", 0.6)
    if items:
        last = top + (len(items) - 1) * (row_h + gap)
        ui.button("n-clear", QRectF(left.right() - s(32), last + row_h / 2 - s(13), s(26), s(26)), "trash",
                  bg_alpha=0)

    right = QRectF(left.right() + s(16), C.top(), C.right() - left.right() - s(16), C.height())
    if w.settings.calendar_view == "month":
        _paint_month(ui, right, w)
    else:
        _paint_week(ui, right, w)


def _week_start(today, week_start: str):
    shift = (today.weekday() + (1 if week_start == "sunday" else 0)) % 7
    return today - timedelta(days=shift)


def _task_days(w) -> set:
    return {t.due.date() for t in w.todo.tasks if t.due and not t.done}


def _paint_week(ui: Ui, R: QRectF, w) -> None:
    s = ui.s
    today = datetime.now().date()
    start = _week_start(today, w.settings.week_start)
    names = ["L", "M", "X", "J", "V", "S", "D"]
    busy = _task_days(w)
    ui.text(QRectF(R.left(), R.top(), R.width(), s(18)), "Esta semana", 12, 600, "white", 0.6)
    col = R.width() / 7
    for i in range(7):
        d = start + timedelta(days=i)
        cx = R.left() + col * (i + 0.5)
        ui.text(QRectF(cx - col / 2, R.top() + s(30), col, s(16)), names[d.weekday()], 11, 600, "white", 0.45, Qt.AlignCenter)
        if d == today:
            ui.p.setPen(Qt.NoPen)
            ui.p.setBrush(color("#0a84ff", ui.alpha))
            ui.p.drawEllipse(QPointF(cx, R.top() + s(64)), s(14), s(14))
        ui.text(QRectF(cx - col / 2, R.top() + s(54), col, s(20)), str(d.day), 14, 650, "white",
                1 if d >= today else 0.45, Qt.AlignCenter)
        if d in busy:
            ui.p.setPen(Qt.NoPen)
            ui.p.setBrush(color("#ff9f0a", ui.alpha))
            ui.p.drawEllipse(QPointF(cx, R.top() + s(88)), s(3), s(3))
    pending = [t for t in w.todo.tasks if not t.done and t.due and t.due.date() >= today]
    pending.sort(key=lambda t: t.due)
    if pending:
        t = pending[0]
        ui.text(QRectF(R.left(), R.bottom() - s(24), R.width(), s(20)),
                f"Siguiente: {t.title} · {t.due:%a %H:%M}", 12, 500, "white", 0.7)


def _paint_month(ui: Ui, R: QRectF, w) -> None:
    s = ui.s
    today = datetime.now().date()
    first = today.replace(day=1)
    start = _week_start(first, w.settings.week_start)
    busy = _task_days(w)
    months = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
              "octubre", "noviembre", "diciembre"]
    ui.text(QRectF(R.left(), R.top() - s(2), R.width(), s(18)), f"{months[today.month - 1]} {today.year}",
            12, 650, "white", 0.8, Qt.AlignCenter)
    col, row = R.width() / 7, (R.height() - s(18)) / 6
    for i in range(42):
        d = start + timedelta(days=i)
        cx = R.left() + col * (i % 7 + 0.5)
        cy = R.top() + s(18) + row * (i // 7 + 0.5)
        if d == today:
            ui.p.setPen(Qt.NoPen)
            ui.p.setBrush(color("#30d158", 0.85 * ui.alpha))
            ui.p.drawEllipse(QPointF(cx, cy), row * 0.46, row * 0.46)
        ui.text(QRectF(cx - col / 2, cy - row / 2, col, row), str(d.day), 10.5, 600, "white",
                (1 if d.month == today.month else 0.3), Qt.AlignCenter)
        if d in busy:
            ui.p.setPen(Qt.NoPen)
            ui.p.setBrush(color("#ff9f0a", ui.alpha))
            ui.p.drawEllipse(QPointF(cx, cy + row * 0.42), s(1.6), s(1.6))


# ---------------------------------------------------------------- oración

def paint_prayer(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    st = w.settings
    wall = datetime.now()
    times = prayer.prayer_times(prayer.city_by_name(st.prayer_city), wall.date(), st.prayer_shift)
    nxt = prayer.next_prayer(times, wall)
    left = QRectF(C.left(), C.top(), s(170), C.height())
    if nxt:
        name, t = nxt
        mins = int((t - wall).total_seconds() // 60)
        ui.text(QRectF(left.left(), left.top() + s(6), left.width(), s(18)), "Siguiente", 12, 500, "white", 0.55)
        ui.text(QRectF(left.left(), left.top() + s(24), left.width(), s(34)), name, 26, 700, "#64d2ff")
        ui.text(QRectF(left.left(), left.top() + s(60), left.width(), s(26)), f"{t:%H:%M}", 20, 650)
        ui.text(QRectF(left.left(), left.top() + s(88), left.width(), s(18)),
                f"en {mins // 60} h {mins % 60} min" if mins >= 60 else f"en {mins} min", 12, 500, "white", 0.6)
    else:
        ui.text(left, "Hasta mañana", 16, 600, "white", 0.7)
    ui.text(QRectF(left.left(), C.bottom() - s(18), left.width(), s(16)), st.prayer_city, 11, 500, "white", 0.45)

    arc = QRectF(left.right() + s(16), C.top() + s(20), C.right() - left.right() - s(28), C.height() * 1.5)
    order = list(times.items())
    t0, t1 = order[0][1], order[-1][1]

    def frac(t):
        return max(0.0, min(1.0, (t - t0).total_seconds() / max(1, (t1 - t0).total_seconds())))

    def point(f):
        ang = math.pi * (1 - f)
        return QPointF(arc.center().x() + arc.width() / 2 * math.cos(ang),
                       arc.top() + arc.height() / 2 - arc.height() / 2 * math.sin(ang) * 0.62)

    pen = QPen(QColor(255, 255, 255, int(40 * ui.alpha)), s(2))
    pen.setDashPattern([2, 3])
    p.setPen(pen)
    path = QPainterPath(point(0))
    for i in range(1, 41):
        path.lineTo(point(i / 40))
    p.setBrush(Qt.NoBrush)
    p.drawPath(path)
    for name, t in order:
        pt = point(frac(t))
        is_next = nxt and nxt[0] == name
        p.setPen(Qt.NoPen)
        p.setBrush(color("#64d2ff" if is_next else "white", (1 if is_next else 0.5) * ui.alpha))
        p.drawEllipse(pt, s(4.5 if is_next else 3.5), s(4.5 if is_next else 3.5))
        ui.text(QRectF(pt.x() - s(34), pt.y() + s(6), s(68), s(14)), name, 10.5, 600, "white",
                0.9 if is_next else 0.55, Qt.AlignCenter)
        ui.text(QRectF(pt.x() - s(34), pt.y() + s(19), s(68), s(14)), f"{t:%H:%M}", 10, 500, "white", 0.45,
                Qt.AlignCenter)
    if t0 <= wall <= t1:
        sun = point(frac(wall))
        g = QRadialGradient(sun, s(16))
        g.setColorAt(0, color("#ffd60a", ui.alpha))
        g.setColorAt(0.45, color("#ffd60a", 0.5 * ui.alpha))
        g.setColorAt(1, QColor(0, 0, 0, 0))
        p.setBrush(g)
        p.drawEllipse(sun, s(16), s(16))


PAGES = [
    Page("music", "", "", "#ff375f", "music", paint_music),
    Page("focus", "Pomodoro", "", "#ff453a", "timer", paint_focus),
    Page("water", "Agua", "diaria", "#64d2ff", "drop", paint_water),
    Page("shelf", "Estante", "", "#ffd60a", "tray", paint_shelf),
    Page("todo", "Tareas", "de hoy", "#30d158", "checklist", paint_todo),
    Page("today", "Hoy", "", "#0a84ff", "bell", paint_today),
    Page("prayer", "Oración", "", "#64d2ff", "moon", paint_prayer),
]
