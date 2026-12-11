"""Pregunta y Traducir: estado de la conversación (solo en memoria) y markdown básico a HTML.

Lógica sin pintura: la ventana llama a `poll()` en cada frame para recoger lo que llegó del hilo de
Gemini, y `advance()` para que el texto aparezca poco a poco aunque llegue a trozos grandes.
"""

from __future__ import annotations

import html
import re
import time
from dataclasses import dataclass
from typing import Callable

from . import gemini

MAX_TURNS = 6  # turnos que se mandan como contexto (la conversación es corta y no se guarda)
FORGET_AFTER = 20 * 60  # sin usarla 20 min, la conversación empieza de cero
REVEAL_MIN = 70.0  # caracteres por segundo, como mínimo, al hacer aparecer la respuesta
REVEAL_CATCH = 4.0  # y más rápido cuanto más texto queda por mostrar (se pone al día en ~¼ s)


# ---------------------------------------------------------------- markdown básico


def _inline(text: str) -> str:
    """Negritas, cursivas y `código` de una línea, ya escapada para HTML."""
    parts = re.split(r"(`[^`]+`)", text)
    out = []
    for part in parts:
        if len(part) > 1 and part.startswith("`") and part.endswith("`"):
            out.append(f'<code style="font-family:Consolas,\'Cascadia Mono\',monospace;'
                       f'background-color:#2a2a30;">&nbsp;{html.escape(part[1:-1])}&nbsp;</code>')
            continue
        s = html.escape(part, quote=False)
        s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"<u>\1</u>", s)
        s = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", s)
        s = s.replace("**", "")  # negrita aún sin cerrar mientras llega el texto
        out.append(s)
    return "".join(out)


def md_to_html(md: str) -> str:
    """Markdown sencillo → HTML para QTextDocument: párrafos, títulos (en negrita), listas con viñetas
    o números, bloques de código en monoespaciada y lo de `_inline`. Tolera texto a medias."""
    out: list[str] = []
    para: list[str] = []
    lst: tuple[str, list[str]] | None = None
    code: list[str] | None = None

    def flush_para():
        if para:
            out.append("<p>" + "<br>".join(_inline(x) for x in para) + "</p>")
            para.clear()

    def flush_list():
        nonlocal lst
        if lst:
            tag, items = lst
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + f"</{tag}>")
            lst = None

    for line in md.replace("\r\n", "\n").split("\n"):
        if line.strip().startswith("```"):
            if code is None:
                flush_para()
                flush_list()
                code = []
            else:
                out.append(_pre(code))
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        m_ul = re.match(r"^\s*[-*+•]\s+(.*)$", line)
        m_ol = re.match(r"^\s*\d+[.)]\s+(.*)$", line)
        m_h = re.match(r"^\s*#{1,6}\s+(.*)$", line)
        if m_ul or m_ol:
            flush_para()
            tag = "ul" if m_ul else "ol"
            if lst is None or lst[0] != tag:
                flush_list()
                lst = (tag, [])
            lst[1].append((m_ul or m_ol).group(1))
        elif m_h:
            flush_para()
            flush_list()
            out.append(f"<p><b>{_inline(m_h.group(1))}</b></p>")
        elif not line.strip():
            flush_para()
            flush_list()
        else:
            if lst is not None and line.startswith(("  ", "\t")):
                lst[1][-1] += " " + line.strip()  # continuación de un punto de la lista
                continue
            flush_list()
            para.append(line.strip())
    if code is not None:
        out.append(_pre(code))
    flush_para()
    flush_list()
    return "".join(out)


def _pre(lines: list[str]) -> str:
    body = html.escape("\n".join(" " + line for line in lines))  # un espacio de margen dentro del bloque
    return ('<pre style="font-family:Consolas,\'Cascadia Mono\',monospace;background-color:#232328;">'
            f"{body}</pre>")


def plain_text(md: str) -> str:
    """Texto para copiar: sin los asteriscos de las negritas ni las vallas de código."""
    t = re.sub(r"^\s*```.*$\n?", "", md, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    return t.strip()


# ---------------------------------------------------------------- conversación


@dataclass
class Turn:
    question: str
    answer: str = ""
    error: str = ""
    error_kind: str = ""
    done: bool = False


@dataclass
class Translation:
    source: str
    target: str  # código o "auto"
    raw: str = ""
    detected: str = ""
    text: str = ""
    error: str = ""
    done: bool = False


# job_factory(clave, endpoint, modelo, cuerpo) -> objeto con .events (cola), .cancel(), .started
JobFactory = Callable[[str, str, str, dict], object]


class AskSession:
    def __init__(self, job_factory: JobFactory | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self._factory = job_factory
        self._clock = clock
        self.mode = "ask"  # "ask" | "translate"
        self.turns: list[Turn] = []
        self.translation: Translation | None = None
        self.job = None
        self._job_kind = ""
        self.started = 0.0
        self.got_text = False
        self.reveal = 0.0  # caracteres visibles de la respuesta en curso
        self.last_used = clock()
        self.notice = ""  # aviso sin petición (p. ej. falta la clave)
        self.model_changed: str | None = None

    # ---- estado

    @property
    def busy(self) -> bool:
        return self.job is not None

    def waiting(self) -> bool:
        """Esperando el primer trozo de la respuesta."""
        return self.busy and not self.got_text

    def slow(self, now: float | None = None) -> bool:
        now = self._clock() if now is None else now
        return self.waiting() and now - self.started >= gemini.SLOW_AFTER

    def target_text(self) -> str:
        """Texto completo que se está mostrando (respuesta en curso o traducción)."""
        if self.mode == "translate":
            return self.translation.text if self.translation else ""
        return self.turns[-1].answer if self.turns else ""

    def copy_text(self) -> str:
        if self.mode == "translate":
            return self.translation.text.strip() if self.translation else ""
        for t in reversed(self.turns):
            if t.answer:
                return plain_text(t.answer)
        return ""

    def history(self, question: str) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for t in [t for t in self.turns if t.done and t.answer and not t.error][-MAX_TURNS:]:
            out += [("user", t.question), ("model", t.answer)]
        return out + [("user", question)]

    # ---- acciones

    def clear(self) -> None:
        self.cancel()
        self.turns = []
        self.translation = None
        self.reveal = 0.0
        self.notice = ""

    def cancel(self) -> None:
        if self.job is not None:
            self.job.cancel()
            self.job = None
        for t in self.turns:
            if not t.done:
                t.done = True
        if self.translation is not None and not self.translation.done:
            self.translation.done = True

    def forget_if_stale(self) -> None:
        if self._clock() - self.last_used > FORGET_AFTER and not self.busy:
            self.turns = []
            self.translation = None
            self.reveal = 0.0

    def _start(self, key: str, endpoint: str, model: str, body: dict, kind: str) -> bool:
        self.notice = ""
        self.last_used = self._clock()
        if not key:
            self.notice = "nokey"
            return False
        if self._factory is None:
            return False
        self.job = self._factory(key, endpoint, model, body)
        self._job_kind = kind
        self.started = self._clock()
        self.got_text = False
        self.reveal = 0.0
        return True

    def ask(self, question: str, key: str, endpoint: str, model: str) -> bool:
        q = question.strip()
        if not q:
            return False
        self.cancel()
        self.mode = "ask"
        body = gemini.build_body(self.history(q))
        if len(self.turns) >= 20:
            self.turns = self.turns[-10:]
        self.turns.append(Turn(q))
        ok = self._start(key, endpoint, model, body, "ask")
        if not ok:
            self.turns.pop()
        return ok

    def translate(self, text: str, target: str, key: str, endpoint: str, model: str) -> bool:
        t = text.strip()
        if not t:
            return False
        self.cancel()
        self.mode = "translate"
        system, user = gemini.translate_prompt(t, target)
        body = gemini.build_body([("user", user)], system=system, json_mode=True, temperature=0.2)
        self.translation = Translation(t, target)
        ok = self._start(key, endpoint, model, body, "translate")
        if not ok:
            self.translation = None
        return ok

    # ---- cada frame

    def poll(self) -> bool:
        """Recoge lo que llegó de Gemini. True si algo cambió."""
        job = self.job
        if job is None:
            return False
        changed = False
        while True:
            try:
                kind, value = job.events.get_nowait()
            except Exception:
                break
            changed = True
            if kind == "text":
                self.got_text = True
                if self._job_kind == "translate" and self.translation is not None:
                    tr = self.translation
                    tr.raw += value
                    tr.text = gemini.partial_field(tr.raw, "translation")
                    tr.detected = gemini.partial_field(tr.raw, "detected")
                elif self.turns:
                    self.turns[-1].answer += value
            elif kind == "model":
                self.model_changed = str(value)
            elif kind in ("done", "error"):
                self._finish(value if kind == "error" else None)
                break
        return changed

    def _finish(self, err) -> None:
        self.job = None
        self.last_used = self._clock()
        if self._job_kind == "translate" and self.translation is not None:
            tr = self.translation
            tr.done = True
            if err is not None:
                tr.error = str(err.args[0]) if err.args else "Error"
            else:
                parsed = gemini.parse_translation(tr.raw)
                if parsed is not None:
                    tr.detected, tr.text = parsed
                elif not tr.text:
                    tr.text = tr.raw.strip()
            return
        if self.turns:
            t = self.turns[-1]
            t.done = True
            if err is not None:
                t.error = str(err.args[0]) if err.args else "Error"
                t.error_kind = getattr(err, "kind", "error")

    def advance(self, dt: float) -> bool:
        """Acerca los caracteres visibles al texto recibido. True mientras queda texto por mostrar."""
        total = len(self.target_text())
        if self.reveal >= total:
            self.reveal = float(total)
            return False
        backlog = total - self.reveal
        self.reveal = min(float(total), self.reveal + max(REVEAL_MIN, backlog * REVEAL_CATCH) * max(0.0, dt))
        return True
