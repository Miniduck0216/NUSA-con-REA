"""Gemini por REST (Google AI Studio o Vertex AI en modo exprés), con urllib y en hilos aparte.

- La clave va solo en la cabecera `x-goog-api-key`, nunca en la URL ni en registros.
- Respuesta en streaming (SSE, `alt=sse`): cada línea `data: {...}` trae un trozo de texto.
- Al validar la clave se prueba primero AI Studio (lista de modelos, sin gastar cuota) y, si no vale,
  Vertex exprés (una petición mínima). Se recuerda cuál funcionó.
- Nada toca la interfaz: los hilos dejan eventos en una cola que la ventana vacía al pintar.
"""

from __future__ import annotations

import json
import queue
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator

AISTUDIO = "https://generativelanguage.googleapis.com/v1beta"
VERTEX = "https://aiplatform.googleapis.com/v1/publishers/google"
DEFAULT_MODEL = "gemini-2.5-flash"
# Vertex exprés no deja listar modelos con una clave: si el configurado no existe, se prueban estos.
VERTEX_FALLBACKS = ["gemini-2.5-flash", "gemini-2.0-flash-001"]
USER_AGENT = "mi-notch/1.0"
SLOW_AFTER = 8.0  # segundos sin primer trozo: aviso de que va lento
TIMEOUT = 45.0
SYSTEM_PROMPT = (
    "Eres un asistente dentro de un notch de escritorio. Responde breve y directo, en el mismo idioma "
    "en que te escriben. Usa markdown sencillo (negritas, listas, `código`) solo cuando ayude."
)
LANGS = {  # código → nombre en español (destinos de Traducir)
    "es": "español", "en": "inglés", "fr": "francés", "de": "alemán", "it": "italiano", "pt": "portugués",
    "id": "indonesio", "ja": "japonés", "ko": "coreano", "zh": "chino", "ar": "árabe", "ru": "ruso",
}


class GeminiError(Exception):
    def __init__(self, message: str, status: int = 0, kind: str = "error") -> None:
        super().__init__(message)
        self.status = status
        self.kind = kind  # "key" | "quota" | "offline" | "timeout" | "model" | "safety" | "server" | "error"


# ---------------------------------------------------------------- URLs y cuerpos


def stream_url(endpoint: str, model: str) -> str:
    base = VERTEX if endpoint == "vertex" else AISTUDIO
    return f"{base}/models/{model}:streamGenerateContent?alt=sse"


def generate_url(endpoint: str, model: str) -> str:
    base = VERTEX if endpoint == "vertex" else AISTUDIO
    return f"{base}/models/{model}:generateContent"


def headers(key: str) -> dict[str, str]:
    return {"x-goog-api-key": key, "Content-Type": "application/json", "User-Agent": USER_AGENT}


def build_body(history: list[tuple[str, str]], system: str = SYSTEM_PROMPT, json_mode: bool = False,
               temperature: float | None = None) -> dict:
    """history: [(rol, texto)] con rol "user" o "model"; el último es la pregunta."""
    body: dict = {
        "contents": [{"role": r, "parts": [{"text": t}]} for r, t in history if t],
        "systemInstruction": {"parts": [{"text": system}]},
    }
    cfg: dict = {}
    if json_mode:
        cfg["responseMimeType"] = "application/json"
    if temperature is not None:
        cfg["temperature"] = temperature
    if cfg:
        body["generationConfig"] = cfg
    return body


def translate_prompt(text: str, target: str) -> tuple[str, str]:
    """(instrucción de sistema, texto) para traducir. `target` = código o "auto"."""
    if target == "auto" or target not in LANGS:
        goal = "al español; si el texto ya está en español, al inglés"
    else:
        goal = f"al {LANGS[target]}"
    system = (
        f"Eres un traductor. Traduce el texto del usuario {goal}. Responde solo con JSON: "
        '{"detected": "<idioma original, en español y en minúsculas>", "translation": "<traducción>"}. '
        "Conserva el formato y el tono; no expliques nada."
    )
    return system, text


# ---------------------------------------------------------------- SSE


class SseParser:
    """Trocea un flujo SSE en eventos JSON. Acepta bytes o texto en trozos de cualquier tamaño
    (incremental: una letra UTF-8 o un CRLF partidos entre dos trozos no se estropean)."""

    def __init__(self) -> None:
        self._buf = b""
        self._data: list[str] = []

    def feed(self, chunk: bytes | str) -> list[dict]:
        if isinstance(chunk, str):
            chunk = chunk.encode("utf-8")
        self._buf += chunk
        out: list[dict] = []
        while b"\n" in self._buf:
            raw, self._buf = self._buf.split(b"\n", 1)
            out.extend(self._line(raw.rstrip(b"\r").decode("utf-8", errors="replace")))
        return out

    def close(self) -> list[dict]:
        out = self._line(self._buf.rstrip(b"\r").decode("utf-8", errors="replace")) if self._buf else []
        self._buf = b""
        return out + self._line("")

    def _line(self, line: str) -> list[dict]:
        if line == "":  # fin de evento
            if not self._data:
                return []
            raw, self._data = "\n".join(self._data), []
            if raw.strip() == "[DONE]":
                return []
            try:
                ev = json.loads(raw)
            except ValueError:
                return []
            return [ev] if isinstance(ev, dict) else [e for e in ev if isinstance(e, dict)] if isinstance(ev, list) else []
        if line.startswith(":"):
            return []
        if line.startswith("data:"):
            self._data.append(line[5:].lstrip(" "))
        return []


@dataclass
class Chunk:
    text: str = ""
    finish: str | None = None
    blocked: str | None = None  # motivo si Gemini bloqueó la pregunta o la respuesta
    error: GeminiError | None = None


SAFETY_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"}


def read_chunk(ev: dict) -> Chunk:
    """Un evento del stream → texto nuevo y, si toca, motivo de fin o bloqueo."""
    if "error" in ev and isinstance(ev["error"], dict):
        e = ev["error"]
        return Chunk(error=error_for(int(e.get("code") or 0), json.dumps(ev).encode()))
    out = Chunk()
    fb = ev.get("promptFeedback") or {}
    if fb.get("blockReason"):
        out.blocked = str(fb["blockReason"])
    for cand in ev.get("candidates") or []:
        parts = ((cand.get("content") or {}).get("parts")) or []
        out.text += "".join(str(p.get("text", "")) for p in parts if isinstance(p, dict) and not p.get("thought"))
        fr = cand.get("finishReason")
        if fr:
            out.finish = str(fr)
            if fr in SAFETY_REASONS:
                out.blocked = str(fr)
        break  # solo el primer candidato
    return out


def safety_message(reason: str) -> str:
    if reason == "RECITATION":
        return "Gemini cortó la respuesta porque repetía texto protegido."
    return "Gemini bloqueó la respuesta por seguridad. Prueba a reformular la pregunta."


# ---------------------------------------------------------------- errores


def _error_text(body: bytes) -> tuple[str, str]:
    """(mensaje, estado/razón) del JSON de error de Google, si lo hay."""
    try:
        raw = json.loads(body.decode("utf-8", errors="replace"))
        if isinstance(raw, list) and raw:
            raw = raw[0]
        err = raw.get("error") or {}
        reason = str(err.get("status") or "")
        for d in err.get("details") or []:
            if isinstance(d, dict) and d.get("reason"):
                reason += " " + str(d["reason"])
        return str(err.get("message") or ""), reason
    except (ValueError, AttributeError, TypeError):
        return "", ""


def error_for(status: int, body: bytes = b"", model: str = "") -> GeminiError:
    """Error HTTP → mensaje claro en español."""
    msg, reason = _error_text(body)
    low = (msg + " " + reason).lower()
    if status == 429 or "resource_exhausted" in low:
        return GeminiError("Cuota de Gemini agotada. Espera un poco o revisa tu plan en AI Studio.", status, "quota")
    if "api_key_invalid" in low or "api key not valid" in low or "api key expired" in low:
        return GeminiError("Clave de Gemini inválida. Revísala en Ajustes → Pregunta.", status, "key")
    if status in (401, 403):
        return GeminiError("La clave no tiene permiso para Gemini (o la API no está activada).", status, "key")
    if status == 404:
        return GeminiError(f"El modelo {model or 'elegido'} no existe para esta clave.", status, "model")
    if status == 400:
        if "location" in low and "not supported" in low:
            return GeminiError("Gemini no está disponible en tu región con esta clave.", status, "key")
        return GeminiError("Gemini rechazó la petición (400)." + (f" {msg[:120]}" if msg else ""), status)
    if status >= 500:
        return GeminiError(f"Gemini no responde ahora ({status}). Prueba otra vez en un momento.", status, "server")
    return GeminiError(f"Error de Gemini ({status}).", status)


def network_error(e: BaseException) -> GeminiError:
    reason = getattr(e, "reason", e)
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(reason).lower():
        return GeminiError("Gemini no respondió a tiempo. Prueba otra vez.", 0, "timeout")
    return GeminiError("Sin conexión: no pude llegar a Gemini. Revisa tu red.", 0, "offline")


# ---------------------------------------------------------------- transporte (sustituible en tests)

# request(method, url, headers, body) -> (status, cuerpo)
Request = Callable[[str, str, dict, bytes | None], tuple[int, bytes]]
# stream(url, headers, body) -> líneas en bytes. Lanza GeminiError si la respuesta no es 200.
Stream = Callable[[str, dict, bytes], Iterable[bytes]]


def http_request(method: str, url: str, hdrs: dict, body: bytes | None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        try:
            data = e.read()
        except Exception:
            data = b""
        return e.code, data
    except (urllib.error.URLError, OSError) as e:
        raise network_error(e) from None


def http_stream(url: str, hdrs: dict, body: bytes) -> Iterator[bytes]:
    req = urllib.request.Request(url, data=body, headers=hdrs, method="POST")
    try:
        r = urllib.request.urlopen(req, timeout=TIMEOUT)
    except urllib.error.HTTPError as e:
        try:
            data = e.read()
        except Exception:
            data = b""
        raise error_for(e.code, data) from None
    except (urllib.error.URLError, OSError) as e:
        raise network_error(e) from None
    try:
        with r:
            while True:
                try:
                    line = r.readline()
                except (OSError, ValueError) as e:
                    raise network_error(e) from None
                if not line:
                    return
                yield line
    finally:
        r.close()


# ---------------------------------------------------------------- modelos


@dataclass(frozen=True)
class ModelInfo:
    name: str  # sin "models/"
    methods: tuple[str, ...]


def parse_models(body: bytes) -> list[ModelInfo]:
    try:
        raw = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    out = []
    for m in raw.get("models") or [] if isinstance(raw, dict) else []:
        if not isinstance(m, dict) or not m.get("name"):
            continue
        name = str(m["name"]).split("/")[-1]
        out.append(ModelInfo(name, tuple(str(x) for x in m.get("supportedGenerationMethods") or [])))
    return out


_FLASH = re.compile(r"^gemini-(\d+(?:\.\d+)?)-flash(?P<rest>.*)$")
_UNSTABLE = ("preview", "exp", "lite", "image", "tts", "live", "audio", "thinking", "8b", "native", "latest")


def flash_rank(name: str) -> tuple | None:
    """Orden de preferencia de un modelo flash: (estable, versión, sin sufijo). None si no es flash."""
    m = _FLASH.match(name)
    if not m:
        return None
    rest = m.group("rest")
    if any(t in rest for t in ("lite", "image", "tts", "live", "audio", "8b", "native")):
        return None
    stable = not any(t in rest for t in _UNSTABLE)
    return stable, float(m.group(1)), rest == ""


def pick_flash(models: list[ModelInfo]) -> str | None:
    """El flash estable más nuevo que admite generateContent (si no hay estable, el más nuevo)."""
    best, best_rank = None, None
    for m in models:
        if "generateContent" not in m.methods:
            continue
        rank = flash_rank(m.name)
        if rank is not None and (best_rank is None or rank > best_rank):
            best, best_rank = m.name, rank
    return best


@dataclass
class KeyCheck:
    ok: bool
    message: str
    endpoint: str = ""  # "aistudio" | "vertex"
    model: str = ""
    models: list[str] = field(default_factory=list)  # modelos útiles para elegir en Ajustes


def validate_key(key: str, model: str = DEFAULT_MODEL, prefer_vertex: bool = False,
                 request: Request = http_request) -> KeyCheck:
    """Comprueba la clave con una llamada ligera. Bloquea: llamar desde un hilo aparte."""
    key = key.strip()
    if not key:
        return KeyCheck(False, "Pega tu clave de Gemini")
    vertex_first = prefer_vertex or not key.startswith("AIza")
    order = ["vertex", "aistudio"] if vertex_first else ["aistudio", "vertex"]
    errors: list[GeminiError] = []
    for ep in order:
        try:
            if ep == "aistudio":
                status, body = request("GET", f"{AISTUDIO}/models?pageSize=1000", headers(key), None)
                if status == 200:
                    models = parse_models(body)
                    names = [m.name for m in models if "generateContent" in m.methods]
                    chosen = model if model in names else (pick_flash(models) or model)
                    useful = sorted((n for n in names if flash_rank(n) is not None
                                     or re.match(r"^gemini-[\d.]+-pro$", n)), reverse=True)
                    return KeyCheck(True, "Clave válida · Google AI Studio", "aistudio", chosen, useful)
                errors.append(error_for(status, body))
            else:
                tried = []
                for m in [model] + [x for x in VERTEX_FALLBACKS if x != model]:
                    tried.append(m)
                    payload = json.dumps({"contents": [{"role": "user", "parts": [{"text": "ok"}]}],
                                          "generationConfig": {"maxOutputTokens": 1}}).encode()
                    status, body = request("POST", generate_url("vertex", m), headers(key), payload)
                    if status == 200:
                        return KeyCheck(True, "Clave válida · Vertex AI (Google Cloud)", "vertex", m, tried[-1:])
                    if status != 404:
                        errors.append(error_for(status, body, m))
                        break
                else:
                    errors.append(error_for(404, b"", model))
        except GeminiError as e:
            if e.kind == "offline" or e.kind == "timeout":
                return KeyCheck(False, e.args[0])
            errors.append(e)
    # El error más útil: clave inválida o cuota antes que "no encontrado"
    errors.sort(key=lambda e: {"key": 0, "quota": 1, "server": 2}.get(e.kind, 3))
    return KeyCheck(False, errors[0].args[0] if errors else "No pude comprobar la clave")


# ---------------------------------------------------------------- traducción


def parse_translation(text: str) -> tuple[str, str] | None:
    """JSON {"detected", "translation"} → (idioma, traducción). Tolera ```json ... ``` alrededor."""
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        raw = json.loads(t)
    except ValueError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m:
            return None
        try:
            raw = json.loads(m.group(0))
        except ValueError:
            return None
    if not isinstance(raw, dict) or "translation" not in raw:
        return None
    return str(raw.get("detected") or "").strip(), str(raw.get("translation") or "")


def partial_field(text: str, name: str) -> str:
    """Valor (quizá a medias) de un campo de texto JSON aún incompleto: para ver la traducción fluir."""
    m = re.search(r'"' + re.escape(name) + r'"\s*:\s*"', text)
    if not m:
        return ""
    out, i, s = [], m.end(), text
    esc = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/", "r": "", "b": "", "f": ""}
    while i < len(s):
        c = s[i]
        if c == '"':
            break
        if c == "\\":
            if i + 1 >= len(s):
                break
            n = s[i + 1]
            if n == "u":
                if i + 6 > len(s):
                    break
                try:
                    out.append(chr(int(s[i + 2:i + 6], 16)))
                except ValueError:
                    pass
                i += 6
                continue
            out.append(esc.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


# ---------------------------------------------------------------- petición en curso


class StreamJob:
    """Una respuesta en streaming en un hilo propio. Eventos en `events` (cola):
    ("text", trozo) · ("done", motivo) · ("error", GeminiError) · ("model", nombre nuevo)."""

    def __init__(self, key: str, endpoint: str, model: str, body: dict, stream: Stream = http_stream,
                 request: Request = http_request, clock: Callable[[], float] = time.monotonic) -> None:
        self.events: queue.Queue = queue.Queue()
        self._key = key
        self._endpoint = endpoint or "aistudio"
        self._model = model or DEFAULT_MODEL
        self._body = body
        self._stream = stream
        self._request = request
        self.cancelled = False
        self.started = clock()
        self.thread: threading.Thread | None = None

    def start(self, sync: bool = False) -> "StreamJob":
        if sync:
            self._run()
        else:
            self.thread = threading.Thread(target=self._run, name="mi-notch-gemini", daemon=True)
            self.thread.start()
        return self

    def cancel(self) -> None:
        self.cancelled = True

    def _run(self) -> None:
        try:
            self._go(self._model, retry=True)
        except GeminiError as e:
            if not self.cancelled:
                self.events.put(("error", e))
        except Exception:  # noqa: BLE001 — nunca debe tumbar la app
            if not self.cancelled:
                self.events.put(("error", GeminiError("Algo falló al hablar con Gemini.")))

    def _go(self, model: str, retry: bool) -> None:
        data = json.dumps(self._body).encode("utf-8")
        try:
            lines = self._stream(stream_url(self._endpoint, model), headers(self._key), data)
            parser = SseParser()
            finish = None
            for line in lines:
                if self.cancelled:
                    return
                for ev in parser.feed(line):
                    finish = self._emit(read_chunk(ev)) or finish
                    if finish == "blocked":
                        return
            for ev in parser.close():
                finish = self._emit(read_chunk(ev)) or finish
                if finish == "blocked":
                    return
        except GeminiError as e:
            if e.status == 404 and retry and self._endpoint == "aistudio":
                better = self._better_model(model)
                if better and better != model:
                    self.events.put(("model", better))
                    self._go(better, retry=False)
                    return
            if e.status == 404:
                raise error_for(404, b"", model) from None
            raise
        if not self.cancelled:
            self.events.put(("done", finish or "STOP"))

    def _emit(self, ch: Chunk) -> str | None:
        if ch.error is not None:
            raise ch.error
        if ch.text and not self.cancelled:
            self.events.put(("text", ch.text))
        if ch.blocked:
            if not self.cancelled:
                self.events.put(("error", GeminiError(safety_message(ch.blocked), 0, "safety")))
            return "blocked"
        return ch.finish

    def _better_model(self, model: str) -> str | None:
        try:
            status, body = self._request("GET", f"{AISTUDIO}/models?pageSize=1000", headers(self._key), None)
        except GeminiError:
            return None
        return pick_flash(parse_models(body)) if status == 200 else None
