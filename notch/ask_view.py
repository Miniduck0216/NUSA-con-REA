"""Vista de Pregunta dentro del notch abierto: Pregunta (Gemini), Traducir y cálculo rápido.

Se pinta como el resto del panel (mismas tarjetas, radios, colores y botones). El campo de texto es un
QLineEdit de verdad colocado encima del hueco que se pinta aquí (seleccionar, copiar, pegar, deshacer…).
La respuesta se pinta con QTextDocument a partir de un HTML sencillo (ver ask.md_to_html): negritas,
listas y código en monoespaciada.
"""

from __future__ import annotations

import html
import math
import time
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QAbstractTextDocumentLayout, QColor, QLinearGradient, QPalette, QTextDocument

from .ask import md_to_html
from .gemini import LANGS
from .ui import Ui, color, text_width

ASK_W, ASK_MIN_H, ASK_MAX_H = 560, 118, 400  # unidades del panel (antes de PANEL_SCALE)
ACCENT = "#9d8cff"  # destello de Pregunta
TR_ACCENT = "#64d2ff"
CALC_ACCENT = "#ff9f0a"
CHIP = "#5e5ce6"
ERROR = "#ff6961"
TEXT_PX = 13.5
TARGETS = ["auto", "es", "en", "fr", "de", "it", "pt", "id", "ja", "ko", "zh", "ar", "ru"]


def target_label(code: str, detected: str = "") -> str:
    if code == "auto":
        return "inglés" if detected.strip().lower().startswith("espa") else "español"
    return LANGS.get(code, code)


# ---------------------------------------------------------------- geometría


def field_rect(R: QRectF, k: float) -> QRectF:
    return QRectF(R.left() + 22 * k, R.top() + 44 * k, R.width() - 44 * k, 36 * k)


def edit_rect(R: QRectF, k: float) -> QRectF:
    """Dónde va el QLineEdit: dentro del campo, dejando sitio al botón de enviar."""
    f = field_rect(R, k)
    return f.adjusted(14 * k, 4 * k, -44 * k, -4 * k)


def content_rect(R: QRectF, k: float) -> QRectF:
    f = field_rect(R, k)
    top = f.bottom() + 12 * k
    return QRectF(R.left() + 26 * k, top, R.width() - 52 * k, max(0.0, R.bottom() - 16 * k - top))


# ---------------------------------------------------------------- documentos de texto

_DOCS: OrderedDict = OrderedDict()


def text_doc(body_html: str, width: float, ui: Ui, px: float = TEXT_PX) -> QTextDocument:
    """Documento ya maquetado (en caché por texto, ancho y letra)."""
    f = ui.font(px, 500)
    key = (body_html, round(width, 1), f.pixelSize())
    doc = _DOCS.get(key)
    if doc is not None:
        _DOCS.move_to_end(key)
        return doc
    doc = QTextDocument()
    doc.setDocumentMargin(0)
    doc.setDefaultFont(f)
    doc.setIndentWidth(ui.s(16))
    gap = max(2, round(ui.s(6)))
    doc.setDefaultStyleSheet(
        f"p {{ margin-top: 0px; margin-bottom: {gap}px; }} ul, ol {{ margin-top: 0px; margin-bottom: {gap}px; }}"
        f" li {{ margin-bottom: {max(1, gap // 3)}px; }} pre {{ margin-top: 0px; margin-bottom: {gap}px; }}")
    doc.setHtml(body_html)
    doc.setTextWidth(max(10.0, width))
    _DOCS[key] = doc
    if len(_DOCS) > 12:
        _DOCS.popitem(last=False)
    return doc


def doc_height(doc: QTextDocument) -> float:
    return doc.documentLayout().documentSize().height()


def draw_doc(ui: Ui, doc: QTextDocument, at: QPointF, clip: QRectF, alpha: float = 1.0) -> None:
    p = ui.p
    p.save()
    p.setClipRect(clip, Qt.IntersectClip)
    p.translate(at)
    p.setOpacity(p.opacity() * ui.alpha * alpha)
    ctx = QAbstractTextDocumentLayout.PaintContext()
    pal = QPalette()
    pal.setColor(QPalette.Text, QColor("white"))
    ctx.palette = pal
    ctx.clip = QRectF(clip.translated(-at.x(), -at.y()))
    doc.documentLayout().draw(p, ctx)
    p.restore()


def end_point(doc: QTextDocument) -> QPointF:
    """Final del texto (para el cursor que late mientras llega la respuesta)."""
    block = doc.lastBlock()
    while block.isValid() and not block.text().strip() and block.previous().isValid():
        block = block.previous()
    lay = block.layout()
    if lay is None or lay.lineCount() == 0:
        return QPointF(0, 0)
    line = lay.lineAt(lay.lineCount() - 1)
    r = doc.documentLayout().blockBoundingRect(block)
    return QPointF(r.left() + line.x() + line.naturalTextWidth(), r.top() + line.y() + line.height() / 2)


_CONV: dict = {}


def conversation_html(w, k: float = 1.0) -> str:
    """HTML de la conversación. Se rehace solo si cambia algo (se pide en cada frame para medir y pintar)."""
    turns = w.ask.turns
    key = (tuple((t.question, len(t.answer), t.error) for t in turns), int(w.ask.reveal), round(k, 3))
    hit = _CONV.get("key")
    if hit == key:
        return _CONV["html"]
    _CONV["key"], _CONV["html"] = key, _conversation_html(w, k)
    return _CONV["html"]


def _conversation_html(w, k: float) -> str:
    turns = w.ask.turns
    parts = []
    for i, t in enumerate(turns):
        last = i == len(turns) - 1
        top = 0 if i == 0 else round(k * 10)
        parts.append(f'<p style="color:#8e8e93; margin-top:{top}px;"><b>Tú</b>&nbsp;·&nbsp;'
                     f"{html.escape(t.question)}</p>")
        answer = t.answer[:int(w.ask.reveal)] if last else t.answer
        parts.append(md_to_html(answer))
        if t.error and (not last or w.ask.reveal >= len(t.answer)):
            parts.append(f'<p style="color:{ERROR};">{html.escape(t.error)}</p>')
    return "".join(parts)


def plain_html(text: str, col: str = "#ffffff") -> str:
    return f'<p style="color:{col};">' + html.escape(text).replace("\n", "<br>") + "</p>"


# ---------------------------------------------------------------- medida (para la altura del panel)


def _status_h(w, ui: Ui) -> float:
    return ui.s(24) if w.ask.busy and (w.ask.waiting() or w.ask.reveal < len(w.ask.target_text())) else 0.0


def content_need(w, ui: Ui, width: float) -> float:
    """Alto que pide el contenido bajo el campo de texto (sin límite)."""
    s = ui.s
    if w.ask_calc is not None:
        return s(58)
    if not w.settings.gemini_key:
        return s(56)
    if w.ask.mode == "translate":
        tr = w.ask.translation
        col_w = (width - s(25)) / 2
        if tr is None:
            return s(48)
        h1 = doc_height(text_doc(plain_html(tr.source), col_w, ui))
        shown = tr.error or tr.text[:int(w.ask.reveal)] or "…"
        h2 = doc_height(text_doc(plain_html(shown), col_w, ui))
        return s(24) + max(h1, h2, s(20)) + _status_h(w, ui)
    if not w.ask.turns:
        return s(24)
    return doc_height(text_doc(conversation_html(w, ui.k), width, ui)) + _status_h(w, ui)


def panel_height(w, ui: Ui) -> float:
    """Alto total del panel de Pregunta (px lógicos con la escala de `ui`), entre el mínimo y el máximo."""
    k = ui.k
    R = QRectF(0, 0, ASK_W * k, 1000 * k)
    width = content_rect(R, k).width()
    top = content_rect(R, k).top()
    need = top + content_need(w, ui, width) + 16 * k
    return max(ASK_MIN_H * k, min(ASK_MAX_H * k, need))


# ---------------------------------------------------------------- pintura


def paint_ask(ui: Ui, R: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    k = ui.k
    a = w.ask
    # cabecera: selector Pregunta / Traducir
    f = ui.font(12.5, 600)
    x = R.left() + 22 * k
    box_h = s(28)
    widths = [text_width(lbl, f) + s(44) for lbl in ("Pregunta", "Traducir")]
    box = QRectF(x, R.top() + s(9), sum(widths) + s(4), box_h)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, int(22 * ui.alpha)))
    p.drawRoundedRect(box, box_h / 2, box_h / 2)
    cx = box.left() + s(2)
    for (id_, icon, label, mode), bw in zip((("ask-mode-ask", "sparkle", "Pregunta", "ask"),
                                            ("ask-mode-tr", "translate", "Traducir", "translate")), widths):
        active = a.mode == mode
        r = QRectF(cx, box.top() + s(2), bw, box_h - s(4))
        ui.button(id_, r, icon, label, fill=CHIP if active else None, bg_alpha=0,
                  icon_color=("white" if active else (ACCENT if mode == "ask" else TR_ACCENT)), icon_max=14)
        cx += bw
    # derecha: copiar, nueva conversación, cerrar
    bx = R.right() - s(22) - s(28)
    ui.button("ask-close", QRectF(bx, R.top() + s(9), s(28), s(28)), "close", bg_alpha=0.12, icon_max=15)
    copy_text = w.ask_copy_text()
    if copy_text:
        bx -= s(34)
        flash = w.ask_copied_at is not None and now - w.ask_copied_at < 1.4
        ui.button("ask-copy", QRectF(bx, R.top() + s(9), s(28), s(28)), "check" if flash else "copy",
                  bg_alpha=0.12, icon_color="#30d158" if flash else "white", icon_max=15)
    if a.turns or a.translation is not None:
        bx -= s(34)
        ui.button("ask-clear", QRectF(bx, R.top() + s(9), s(28), s(28)), "reset", bg_alpha=0.12, icon_max=15)
    hint = "Tab cambia · Esc cierra"
    hw = text_width(hint, ui.font(10.5, 500))
    if bx - s(10) - hw > box.right() + s(10):
        ui.text(QRectF(bx - s(10) - hw, R.top() + s(9), hw + 2, s(28)), hint, 10.5, 500, "white", 0.38)

    # campo de texto (el QLineEdit va encima)
    fr = field_rect(R, k)
    focus = w.ask_edit.hasFocus()
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, int((24 if focus else 16) * ui.alpha)))
    p.drawRoundedRect(fr, fr.height() / 2, fr.height() / 2)
    if focus:  # borde del color del modo, muy tenue
        accent = TR_ACCENT if a.mode == "translate" else ACCENT
        pen = color(accent, 0.35 * ui.alpha)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        rr = fr.adjusted(0.5, 0.5, -0.5, -0.5)
        p.drawRoundedRect(rr, rr.height() / 2, rr.height() / 2)
    has_text = bool(w.ask_edit.text().strip())
    calc_mode = w.ask_calc is not None
    if not calc_mode:  # con un cálculo, el botón de copiar está en su tarjeta (y Enter también copia)
        send = QRectF(fr.right() - s(33), fr.center().y() - s(14), s(28), s(28))
        ui.button("ask-send", send, "send", fill=(TR_ACCENT if a.mode == "translate" else CHIP) if has_text else None,
                  bg_alpha=0.1, enabled=has_text, icon_max=15, icon_color="black" if has_text and a.mode == "translate" else "white")

    C = content_rect(R, k)
    if C.height() < s(8):
        return
    if calc_mode:
        _paint_calc(ui, C, w, now)
    elif not w.settings.gemini_key:
        _paint_nokey(ui, C, w)
    elif a.mode == "translate":
        _paint_translate(ui, C, w, now)
    else:
        _paint_conversation(ui, C, w, now)


def _paint_nokey(ui: Ui, C: QRectF, w) -> None:
    s = ui.s
    isz = s(22)
    ui.icon("sparkle", QRectF(C.left(), C.top() + s(4), isz, isz), ACCENT, 0.9)
    ui.text(QRectF(C.left() + s(32), C.top(), C.width() - s(150), s(18)), "Falta tu clave de Gemini", 13, 650)
    ui.text(QRectF(C.left() + s(32), C.top() + s(18), C.width() - s(150), s(16)),
            "Ajustes → Pregunta. El cálculo con = no la necesita", 11, 500, "white", 0.5)
    ui.button("ask-settings", QRectF(C.right() - s(112), C.top() + s(2), s(112), s(30)), "gear", "Abrir ajustes",
              bg_alpha=0.14, icon_max=14)


def _paint_calc(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    res = w.ask_calc
    card = QRectF(C.left() - s(4), C.top(), C.width() + s(8), s(52))
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, int(16 * ui.alpha)))
    p.drawRoundedRect(card, s(14), s(14))
    isz = s(20)
    ui.icon("equals", QRectF(card.left() + s(12), card.center().y() - isz / 2, isz, isz), CALC_ACCENT)
    tx = card.left() + s(44)
    tw = card.right() - tx - s(52)
    if res.error:
        ui.text(QRectF(tx, card.top(), tw, card.height()), res.error, 13, 600, ERROR)
        return
    if res.pending or not res.shown:
        dots = "." * (1 + int(now * 3) % 3)
        ui.text(QRectF(tx, card.top(), tw, card.height()), "Cargando tasas de cambio" + dots, 13, 600, "white", 0.7)
        return
    big = 21 if not res.detail else 19
    ui.text(QRectF(tx, card.top() + (s(4) if res.detail else 0), tw, s(30) if res.detail else card.height()),
            res.shown, big, 700)
    if res.detail:
        ui.text(QRectF(tx, card.top() + s(31), tw, s(16)), res.detail, 10.5, 500, "white", 0.5)
    flash = w.ask_copied_at is not None and now - w.ask_copied_at < 1.4
    ui.button("ask-calc-copy", QRectF(card.right() - s(42), card.center().y() - s(15), s(30), s(30)),
              "check" if flash else "copy", bg_alpha=0.12, icon_color="#30d158" if flash else "white", icon_max=15)


def _thinking(ui: Ui, x: float, y: float, w, now: float) -> None:
    """Tres puntos que laten y, a los ~8 s sin respuesta, el aviso de que Gemini va lento."""
    s = ui.s
    p = ui.p
    slow = w.ask.slow(now)
    accent = CALC_ACCENT if slow else ACCENT
    for i in range(3):
        ph = math.sin(now * 5.2 - i * 0.7)
        rr = s(2.6) * (0.75 + 0.25 * ph)
        p.setPen(Qt.NoPen)
        p.setBrush(color(accent, (0.45 + 0.45 * (ph + 1) / 2) * ui.alpha))
        p.drawEllipse(QPointF(x + s(4) + i * s(9), y), rr, rr)
    label = "Gemini va lento… sigo esperando" if slow else ("Traduciendo" if w.ask.mode == "translate" else "Pensando")
    ui.text(QRectF(x + s(32), y - s(9), s(300), s(18)), label, 11.5, 600, accent if slow else "white",
            1.0 if slow else 0.55)


def _scroll_area(ui: Ui, C: QRectF, w, total_h: float) -> float:
    """Ajusta el muelle del desplazamiento a lo que cabe. Devuelve el desplazamiento actual."""
    max_scroll = max(0.0, total_h - C.height())
    w.ask_max_scroll = max_scroll
    if w.ask_stick_bottom:
        w.ask_scroll.set(max_scroll)
    elif w.ask_scroll.target > max_scroll:
        w.ask_scroll.set(max_scroll)
    ui.hit("ask-zone", C)
    return min(max_scroll, max(0.0, w.ask_scroll.value))


def _fade_edges(ui: Ui, C: QRectF, scroll: float, max_scroll: float) -> None:
    p = ui.p
    for top, visible in ((True, scroll > 1), (False, scroll < max_scroll - 1)):
        if not visible:
            continue
        fh = ui.s(18)
        rect = QRectF(C.left() - ui.s(6), C.top() if top else C.bottom() - fh, C.width() + ui.s(12), fh)
        g = QLinearGradient(0, rect.top(), 0, rect.bottom())
        dark, clear = QColor(0, 0, 0, int(240 * ui.alpha)), QColor(0, 0, 0, 0)
        g.setColorAt(0, dark if top else clear)
        g.setColorAt(1, clear if top else dark)
        p.fillRect(rect, g)


def _paint_conversation(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    a = w.ask
    if not a.turns:
        ui.text(QRectF(C.left(), C.top(), C.width(), s(20)),
                "Enter envía · termina en = para calcular (100 usd a eur =)", 11.5, 500, "white", 0.42)
        return
    doc = text_doc(conversation_html(w, ui.k), C.width(), ui)
    dh = doc_height(doc)
    status = _status_h(w, ui)
    scroll = _scroll_area(ui, C, w, dh + status)
    top = C.top() - scroll
    draw_doc(ui, doc, QPointF(C.left(), top), C.adjusted(-s(4), 0, s(4), 0))
    if a.busy and a.waiting():
        y = top + dh + s(12)
        if C.top() - s(10) < y < C.bottom() + s(10):
            _thinking(ui, C.left(), y, w, now)
    elif a.busy or a.reveal < len(a.target_text()):
        end = end_point(doc)
        c = QPointF(C.left() + end.x() + s(6), top + end.y())
        if C.contains(c):
            pulse = 0.55 + 0.45 * math.sin(now * 6.0)
            ui.p.setPen(Qt.NoPen)
            ui.p.setBrush(color(ACCENT, pulse * ui.alpha))
            ui.p.drawEllipse(c, s(3.2), s(3.2))
    _fade_edges(ui, C, scroll, w.ask_max_scroll)


def _paint_translate(ui: Ui, C: QRectF, w, now: float) -> None:
    s = ui.s
    p = ui.p
    a = w.ask
    tr = a.translation
    gap = s(25)
    col_w = (C.width() - gap) / 2
    left = QRectF(C.left(), C.top(), col_w, C.height())
    right = QRectF(C.left() + col_w + gap, C.top(), col_w, C.height())
    detected = (tr.detected if tr else "") or ""
    head_l = f"DETECTADO · {detected.upper()}" if detected else "ORIGEN"
    ui.text(QRectF(left.left(), left.top(), col_w, s(16)), head_l, 10, 700, "white", 0.45)
    # destino con flechas para cambiarlo
    tgt = w.settings.translate_target
    name = target_label(tgt, detected).upper()
    auto = " · AUTO" if tgt == "auto" else ""
    ui.button("ask-tgt-prev", QRectF(right.left() - s(2), right.top() - s(2), s(20), s(20)), "chevron-left",
              bg_alpha=0, icon_max=12)
    label = f"{name}{auto}"
    lw = text_width(label, ui.font(10, 700))
    ui.text(QRectF(right.left() + s(20), right.top(), lw + 4, s(16)), label, 10, 700, TR_ACCENT, 0.95)
    ui.button("ask-tgt-next", QRectF(right.left() + s(22) + lw, right.top() - s(2), s(20), s(20)), "chevron-right",
              bg_alpha=0, icon_max=12)
    ui.hairline(QPointF(C.left() + col_w + gap / 2, C.top() + s(2)), QPointF(C.left() + col_w + gap / 2, C.bottom() - s(2)),
                QColor(255, 255, 255, int(40 * ui.alpha)))
    body = QRectF(C.left(), C.top() + s(24), C.width(), max(0.0, C.height() - s(24)))
    if tr is None:
        ui.text(QRectF(left.left(), body.top(), col_w, s(18)), "Escribe y pulsa Enter", 12, 500, "white", 0.4)
        ui.text(QRectF(right.left(), body.top(), col_w, s(18)), "Aquí sale la traducción", 12, 500, "white", 0.4)
        return
    d1 = text_doc(plain_html(tr.source, "#d6d6db"), col_w, ui)
    shown = tr.text[:int(a.reveal)]
    if tr.error:
        d2 = text_doc(plain_html(tr.error, ERROR), col_w, ui)
    else:
        d2 = text_doc(plain_html(shown or " "), col_w, ui)
    total = max(doc_height(d1), doc_height(d2)) + _status_h(w, ui)
    scroll = _scroll_area(ui, body, w, total)
    draw_doc(ui, d1, QPointF(left.left(), body.top() - scroll), QRectF(left.left() - s(4), body.top(), col_w + s(8), body.height()))
    draw_doc(ui, d2, QPointF(right.left(), body.top() - scroll),
             QRectF(right.left() - s(4), body.top(), col_w + s(8), body.height()))
    if a.busy and not shown:
        _thinking(ui, right.left(), body.top() + s(10) - scroll, w, now)
    _fade_edges(ui, body, scroll, w.ask_max_scroll)
