"""Listas del notch: to-do con recordatorios, estante de archivos, historial del portapapeles,
feed de notificaciones y letras sincronizadas (formato LRC).

Lógica pura. La persistencia es JSON en una ruta que se pasa desde fuera.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path


# ---------------------------------------------------------------- To-do

@dataclass
class Task:
    title: str
    due: datetime | None = None  # inicio
    done: bool = False
    reminded: bool = False
    end: datetime | None = None  # fin opcional
    reminded_end: bool = False


def parse_time_range(text: str, today: datetime) -> tuple[datetime | None, datetime | None]:
    """'HH:MM' o 'HH:MM-HH:MM' → (inicio, fin) en el día `today`. '' → (None, None).

    Lanza ValueError si el formato o la hora no son válidos, o si el fin no es posterior al inicio.
    """
    text = text.strip()
    if not text:
        return None, None

    def at(hhmm: str) -> datetime:
        hh, mm = (int(x) for x in hhmm.strip().split(":"))
        return today.replace(hour=hh, minute=mm, second=0, microsecond=0)

    if "-" in text:
        a, b = text.split("-", 1)
        start, end = at(a), at(b)
        if end <= start:
            raise ValueError("el fin debe ser posterior al inicio")
        return start, end
    return at(text), None


_TRAILING_TIME = re.compile(r"\s+(\d{1,2}:\d{2}(?:\s*-\s*\d{1,2}:\d{2})?)\s*$")


def parse_task_input(text: str) -> tuple[str, str]:
    """'Llamar a Ana 10:00-10:30' → ('Llamar a Ana', '10:00-10:30'). Sin hora al final → (texto, '')."""
    text = text.strip()
    m = _TRAILING_TIME.search(text)
    if not m:
        return text, ""
    return text[: m.start()].strip(), m.group(1).replace(" ", "")


class TodoList:
    def __init__(self, tasks: list[Task] | None = None) -> None:
        self.tasks: list[Task] = tasks or []

    def add(self, title: str, due: datetime | None = None, end: datetime | None = None) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("el título no puede estar vacío")
        task = Task(title=title, due=due, end=end)
        self.tasks.append(task)
        return task

    def complete(self, index: int) -> None:
        self.tasks[index].done = True

    def toggle(self, index: int) -> None:
        self.tasks[index].done = not self.tasks[index].done

    def update(self, index: int, title: str, due: datetime | None, end: datetime | None) -> None:
        """Cambia una tarea y vuelve a armar sus avisos."""
        title = title.strip()
        if not title:
            raise ValueError("el título no puede estar vacío")
        t = self.tasks[index]
        t.title, t.due, t.end = title, due, end
        t.reminded = t.reminded_end = False

    def remove(self, index: int) -> None:
        del self.tasks[index]

    def snooze(self, index: int, minutes: int, now: datetime) -> None:
        """Pospone el aviso de inicio `minutes` minutos desde ahora."""
        t = self.tasks[index]
        t.due = now + timedelta(minutes=minutes)
        t.reminded = False

    def due_reminders(
        self, now: datetime, start: bool = True, end: bool = True
    ) -> list[tuple[Task, str]]:
        """Avisos pendientes: (tarea, "start" | "end"). Cada aviso sale una sola vez."""
        out: list[tuple[Task, str]] = []
        for t in self.tasks:
            if t.done:
                continue
            if t.due and not t.reminded and t.due <= now:
                t.reminded = True
                if start:
                    out.append((t, "start"))
            if t.end and not t.reminded_end and t.end <= now:
                t.reminded_end = True
                if end:
                    out.append((t, "end"))
        return out

    def progress(self) -> tuple[int, int]:
        return sum(1 for t in self.tasks if t.done), len(self.tasks)

    def save(self, path: Path) -> None:
        data = [
            {
                **asdict(t),
                "due": t.due.isoformat() if t.due else None,
                "end": t.end.isoformat() if t.end else None,
            }
            for t in self.tasks
        ]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "TodoList":
        if not path.exists():
            return cls()
        raw = json.loads(path.read_text(encoding="utf-8"))

        def dt(v):
            return datetime.fromisoformat(v) if v else None

        tasks = [
            Task(
                title=r["title"],
                due=dt(r.get("due")),
                done=r.get("done", False),
                reminded=r.get("reminded", False),
                end=dt(r.get("end")),
                reminded_end=r.get("reminded_end", False),
            )
            for r in raw
        ]
        return cls(tasks)


# ---------------------------------------------------------------- Estante de archivos

class Shelf:
    """Archivos que el usuario arrastra al notch.

    Decisión: el estante se vacía al arrancar (así no quedan rutas viejas
    visibles). Solo guarda rutas, no copia archivos.
    """

    def __init__(self) -> None:
        self.paths: list[Path] = []

    def add(self, paths: list[Path]) -> int:
        added = 0
        for p in paths:
            if p not in self.paths:
                self.paths.append(p)
                added += 1
        return added

    def remove(self, index: int) -> None:
        del self.paths[index]

    def clear(self) -> None:
        self.paths.clear()

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([str(p) for p in self.paths], ensure_ascii=False), encoding="utf-8")

    def load(self, path: Path) -> None:
        """Recupera rutas guardadas. Descarta las que ya no existen en disco."""
        if not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        self.add([Path(p) for p in raw if isinstance(p, str) and Path(p).exists()])


# ---------------------------------------------------------------- Portapapeles

class ClipboardHistory:
    """Historial del portapapeles. Los fijados van siempre al principio de `items`, no cuentan para
    `max_items`, no se recortan ni se vacían y se guardan aparte (`save_pins`)."""

    def __init__(self, max_items: int = 50) -> None:
        self.max_items = max_items
        self.items: list[str] = []  # fijados primero, luego el resto del más nuevo al más viejo
        self.times: dict[str, float] = {}  # texto → momento en que se copió (epoch)
        self.pinned: set[str] = set()

    @property
    def pinned_items(self) -> list[str]:
        return [t for t in self.items if t in self.pinned]

    def view(self, pinned_only: bool = False) -> list[str]:
        """Lo que se ve en el Estante: todo o solo los fijados."""
        return self.pinned_items if pinned_only else list(self.items)

    def is_pinned(self, text: str) -> bool:
        return text in self.pinned

    def push(self, text: str, when: float | None = None) -> bool:
        """Añade texto al frente (detrás de los fijados). Devuelve False si estaba vacío.
        Si ya estaba fijado se queda en su sitio y solo se actualiza la hora."""
        import time as _time

        if not text or not text.strip():
            return False
        if text not in self.pinned:
            if text in self.items:
                self.items.remove(text)
            self.items.insert(len(self.pinned), text)
        self.times[text] = _time.time() if when is None else when
        self._trim()
        return True

    def toggle_pin(self, text: str) -> bool:
        """Fija o desfija. Al fijar pasa a ser el primero; al desfijar, el primero de los no fijados.
        Devuelve si quedó fijado."""
        if text not in self.items:
            return False
        self.items.remove(text)
        if text in self.pinned:
            self.pinned.discard(text)
            self.items.insert(len(self.pinned), text)
            self._trim()
            return False
        self.pinned.add(text)
        self.items.insert(0, text)
        return True

    def _trim(self) -> None:
        loose = 0
        kept: list[str] = []
        for t in self.items:
            if t in self.pinned:
                kept.append(t)
            elif loose < self.max_items:
                kept.append(t)
                loose += 1
        self.items = kept
        self.times = {t: self.times[t] for t in self.items if t in self.times}

    def clear(self) -> None:
        """Vacía el historial. Los fijados se quedan."""
        self.items = self.pinned_items
        self.times = {t: self.times[t] for t in self.items if t in self.times}

    def set_max(self, n: int) -> None:
        self.max_items = n
        self._trim()

    @staticmethod
    def _write(path: Path, texts: list[str], times: dict[str, float]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = [{"text": t, "t": times.get(t)} for t in texts]
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    @staticmethod
    def _read(path: Path) -> list[tuple[str, float | None]]:
        """Lee el formato actual ([{text, t}]) y el antiguo (lista de textos)."""
        if not path.exists():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        out: list[tuple[str, float | None]] = []
        for x in raw if isinstance(raw, list) else []:
            if isinstance(x, str):
                out.append((x, None))
            elif isinstance(x, dict) and isinstance(x.get("text"), str):
                t = x.get("t")
                out.append((x["text"], float(t) if isinstance(t, (int, float)) else None))
        return out

    def save(self, path: Path) -> None:
        """Guarda el historial (sin los fijados: esos van en `save_pins`)."""
        self._write(path, [t for t in self.items if t not in self.pinned], self.times)

    def load(self, path: Path) -> None:
        """Carga el historial detrás de los fijados que ya hubiera."""
        pins = self.pinned_items
        self.items = list(pins)
        self.times = {t: self.times[t] for t in pins if t in self.times}
        for text, t in self._read(path):
            if text in self.items:
                continue
            self.items.append(text)
            if t is not None:
                self.times[text] = t
        self._trim()

    def save_pins(self, path: Path) -> None:
        """Los fijados se guardan siempre, aunque no se recuerde el historial."""
        self._write(path, self.pinned_items, self.times)

    def load_pins(self, path: Path) -> None:
        """Carga los fijados delante de lo que hubiera."""
        pins: list[str] = []
        for text, t in self._read(path):
            if not text.strip() or text in pins:
                continue
            pins.append(text)
            if t is not None:
                self.times[text] = t
        self.pinned |= set(pins)
        self.items = pins + [t for t in self.items if t not in pins]
        self._trim()


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff"}


def human_size(n: int) -> str:
    """1536 → '1,5 KB'; 2_516_582 → '2,4 MB'. Decisión: coma decimal (español)."""
    if n < 1024:
        return f"{n} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024
        if n < 1024 or unit == "TB":
            text = f"{n:.1f}".rstrip("0").rstrip(".") if n < 10 else f"{n:.0f}"
            return f"{text.replace('.', ',')} {unit}"
    return ""


def describe_path(path: Path) -> str:
    """Texto bajo el nombre en el Estante: tamaño, 'Carpeta · N elementos' o 'No encontrado'."""
    try:
        if path.is_dir():
            n = sum(1 for _ in path.iterdir())
            return f"Carpeta · {n} elemento{'s' if n != 1 else ''}"
        return human_size(path.stat().st_size)
    except OSError:
        return "No encontrado"


def time_ago(then: float | None, now: float) -> str:
    """'ahora', 'hace 2 min', 'hace 3 h', 'hace 2 d'."""
    if then is None:
        return ""
    s = max(0, int(now - then))
    if s < 60:
        return "ahora"
    if s < 3600:
        return f"hace {s // 60} min"
    if s < 86400:
        return f"hace {s // 3600} h"
    return f"hace {s // 86400} d"


# Formatos con los que gestores de contraseñas y apps marcan contenido que no debe guardarse.
_SENSITIVE_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")
_HISTORY_FORMAT = "CanIncludeInClipboardHistory"


def is_sensitive_clipboard(formats: list[str], data_for) -> bool:
    """True si el portapapeles viene marcado como sensible y no debe entrar al historial.

    `formats` son los nombres de formato (Qt los da como application/x-qt-windows-mime;value="...").
    `data_for(fmt)` devuelve los bytes de un formato. CanIncludeInClipboardHistory = 0 también excluye.
    """
    for f in formats:
        if any(s in f for s in _SENSITIVE_FORMATS):
            return True
        if _HISTORY_FORMAT in f:
            raw = bytes(data_for(f) or b"")
            if raw[:4] == b"\x00\x00\x00\x00":
                return True
    return False


# ---------------------------------------------------------------- Notificaciones

@dataclass
class Notification:
    app: str
    title: str
    body: str = ""
    logo: object = None  # logo de la app (ver winnotif.WinNotification.logo)
    aumid: str = ""


class NotificationFeed:
    """Notificaciones en memoria. Se pierden al cerrar la app.

    Decisión: la vista previa del cuerpo viene apagada por defecto
    (privacidad). Con preview=False solo se muestra app y título.
    """

    def __init__(self, max_items: int = 50, preview: bool = False) -> None:
        self.max_items = max_items
        self.preview = preview
        self.items: list[Notification] = []

    def post(self, n: Notification) -> None:
        self.items.insert(0, n)
        del self.items[self.max_items :]

    def visible_text(self, n: Notification) -> str:
        return f"{n.app}: {n.title}" + (f" — {n.body}" if self.preview and n.body else "")

    def pill_text(self) -> str | None:
        """Texto breve para la píldora cuando llega algo nuevo. None si no hay nada."""
        if not self.items:
            return None
        return self.visible_text(self.items[0])

    def clear(self) -> None:
        self.items.clear()


# ---------------------------------------------------------------- Letras LRC

def parse_lrc(text: str) -> list[tuple[float, str]]:
    """Parsea líneas [mm:ss.xx]texto. Ignora líneas sin marca de tiempo."""
    import re

    pattern = re.compile(r"\[(\d+):(\d{2}(?:\.\d+)?)\]")
    out: list[tuple[float, str]] = []
    for line in text.splitlines():
        stamps = pattern.findall(line)
        if not stamps:
            continue
        lyric = pattern.sub("", line).strip()
        for mm, ss in stamps:
            out.append((int(mm) * 60 + float(ss), lyric))
    out.sort(key=lambda x: x[0])
    return out


def current_lyric_index(lines: list[tuple[float, str]], position_s: float) -> int | None:
    """Índice de la línea activa para una posición en segundos. None antes de la primera."""
    idx = None
    for i, (t, _) in enumerate(lines):
        if t <= position_s:
            idx = i
        else:
            break
    return idx
