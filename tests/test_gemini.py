"""Gemini: stream SSE, errores HTTP, bloqueo por seguridad, elección de modelo y validación de la clave.
Todo con respuestas de fixture: nunca se llama a la red."""

import json
import queue
import urllib.error
from pathlib import Path

import pytest

from notch import gemini
from notch.gemini import GeminiError, SseParser, StreamJob, read_chunk

FIX = Path(__file__).parent / "fixtures"
KEY = "AIzaClaveDePrueba123"


def sse_lines(name: str) -> list[bytes]:
    return FIX.joinpath(name).read_bytes().splitlines(keepends=True)


def drain(job) -> list:
    out = []
    while True:
        try:
            out.append(job.events.get_nowait())
        except queue.Empty:
            return out


def test_sse_parser_reads_fixture():
    p = SseParser()
    events = []
    for line in sse_lines("gemini_stream.txt"):
        events += p.feed(line)
    events += p.close()
    chunks = [read_chunk(e) for e in events]
    assert "".join(c.text for c in chunks) == "Hola, soy **Gemini**. ¿En qué te ayudo?"
    assert chunks[-1].finish == "STOP" and not any(c.blocked for c in chunks)


@pytest.mark.parametrize("size", [1, 7, 64, 10_000])
def test_sse_parser_is_incremental(size):
    raw = FIX.joinpath("gemini_stream.txt").read_bytes()
    p = SseParser()
    events = []
    for i in range(0, len(raw), size):
        events += p.feed(raw[i:i + size])
    events += p.close()
    assert "".join(read_chunk(e).text for e in events).endswith("¿En qué te ayudo?")


def test_read_chunk_skips_thoughts_and_reads_errors():
    ev = {"candidates": [{"content": {"parts": [{"text": "pienso…", "thought": True}, {"text": "Respuesta"}]}}]}
    assert read_chunk(ev).text == "Respuesta"
    err = read_chunk({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}})
    assert err.error is not None and err.error.kind == "quota"


def fake_stream(lines=None, error=None, seen=None):
    def stream(url, hdrs, body):
        if seen is not None:
            seen.append((url, hdrs, json.loads(body)))
        if error is not None:
            raise error
        yield from lines or []

    return stream


def test_stream_job_emits_text_then_done_and_keeps_key_out_of_url():
    seen = []
    body = gemini.build_body([("user", "hola")])
    job = StreamJob(KEY, "aistudio", "gemini-2.5-flash", body, fake_stream(sse_lines("gemini_stream.txt"), seen=seen))
    job.start(sync=True)
    events = drain(job)
    assert [k for k, _ in events] == ["text", "text", "text", "done"]
    assert "".join(v for k, v in events if k == "text").startswith("Hola, soy")
    url, hdrs, sent = seen[0]
    assert url == f"{gemini.AISTUDIO}/models/gemini-2.5-flash:streamGenerateContent?alt=sse"
    assert KEY not in url and hdrs["x-goog-api-key"] == KEY
    assert sent["systemInstruction"]["parts"][0]["text"] == gemini.SYSTEM_PROMPT
    assert sent["contents"] == [{"role": "user", "parts": [{"text": "hola"}]}]


def test_vertex_endpoint_url():
    assert gemini.stream_url("vertex", "gemini-2.5-flash") == (
        "https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-2.5-flash:streamGenerateContent?alt=sse")


def test_safety_block_is_reported():
    job = StreamJob(KEY, "aistudio", "m", {}, fake_stream(sse_lines("gemini_safety.txt")))
    job.start(sync=True)
    events = drain(job)
    assert events[0] == ("text", "Empiezo a responder")
    kind, err = events[-1]
    assert kind == "error" and err.kind == "safety" and "seguridad" in err.args[0]
    assert ("done", "STOP") not in events


def test_prompt_blocked_by_feedback():
    line = b'data: {"promptFeedback": {"blockReason": "SAFETY"}}\n\n'
    job = StreamJob(KEY, "aistudio", "m", {}, fake_stream([line]))
    job.start(sync=True)
    assert drain(job)[-1][1].kind == "safety"


@pytest.mark.parametrize("status,body,kind,text", [
    (429, b'{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}', "quota", "Cuota"),
    (400, b'{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status":'
          b' "INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}', "key", "inválida"),
    (403, b'{"error": {"code": 403, "status": "PERMISSION_DENIED"}}', "key", "permiso"),
    (404, b"", "model", "no existe"),
    (503, b"", "server", "no responde"),
])
def test_http_errors_have_clear_spanish_messages(status, body, kind, text):
    err = gemini.error_for(status, body)
    assert err.kind == kind and text in err.args[0] and err.status == status
    job = StreamJob(KEY, "vertex", "m", {}, fake_stream(error=err))
    job.start(sync=True)
    (ev, got), = drain(job)
    assert ev == "error" and got.kind == kind


def test_offline_and_timeout():
    assert gemini.network_error(urllib.error.URLError(OSError("getaddrinfo failed"))).kind == "offline"
    assert gemini.network_error(urllib.error.URLError(TimeoutError("timed out"))).kind == "timeout"


MODELS = json.dumps({"models": [
    {"name": "models/gemini-2.0-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": ["generateContent", "countTokens"]},
    {"name": "models/gemini-2.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.0-flash-preview", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.5-pro", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
]}).encode()


def test_pick_newest_stable_flash():
    assert gemini.pick_flash(gemini.parse_models(MODELS)) == "gemini-2.5-flash"
    only_preview = [gemini.ModelInfo("gemini-3.0-flash-preview", ("generateContent",))]
    assert gemini.pick_flash(only_preview) == "gemini-3.0-flash-preview"


def test_404_model_retries_with_best_flash():
    calls = []

    def stream(url, hdrs, body):
        calls.append(url)
        if "gemini-1.0-flash" in url:
            raise gemini.error_for(404)
        yield from sse_lines("gemini_stream.txt")

    job = StreamJob(KEY, "aistudio", "gemini-1.0-flash", {}, stream, lambda *a: (200, MODELS))
    job.start(sync=True)
    events = drain(job)
    assert events[0] == ("model", "gemini-2.5-flash") and events[-1][0] == "done"
    assert len(calls) == 2


def test_validate_key_ai_studio_picks_model():
    seen = []

    def request(method, url, hdrs, body):
        seen.append((method, url, hdrs))
        return 200, MODELS

    res = gemini.validate_key(KEY, "gemini-9-flash", request=request)
    assert res.ok and res.endpoint == "aistudio" and res.model == "gemini-2.5-flash"
    assert "gemini-2.5-pro" in res.models and "text-embedding-004" not in res.models
    method, url, hdrs = seen[0]
    assert method == "GET" and KEY not in url and hdrs["x-goog-api-key"] == KEY


def test_validate_key_falls_back_to_vertex():
    def request(method, url, hdrs, body):
        if "generativelanguage" in url:
            return 403, b'{"error": {"code": 403, "status": "PERMISSION_DENIED"}}'
        return 200, b'{"candidates": []}'

    res = gemini.validate_key(KEY, "gemini-2.5-flash", request=request)
    assert res.ok and res.endpoint == "vertex" and "Vertex" in res.message


def test_validate_key_vertex_first_when_marked_and_reports_invalid():
    order = []

    def request(method, url, hdrs, body):
        order.append("vertex" if "aiplatform" in url else "aistudio")
        return 400, b'{"error": {"code": 400, "details": [{"reason": "API_KEY_INVALID"}]}}'

    res = gemini.validate_key(KEY, prefer_vertex=True, request=request)
    assert not res.ok and "inválida" in res.message and order[0] == "vertex"
    assert gemini.validate_key("   ").message == "Pega tu clave de Gemini"


def test_validate_key_offline():
    def request(*a):
        raise gemini.network_error(urllib.error.URLError(OSError("no route")))

    res = gemini.validate_key(KEY, request=request)
    assert not res.ok and "Sin conexión" in res.message


def test_translation_json_and_partial_field():
    raw = '```json\n{"detected": "inglés", "translation": "Hola \\"mundo\\"\\nadiós"}\n```'
    assert gemini.parse_translation(raw) == ("inglés", 'Hola "mundo"\nadiós')
    assert gemini.partial_field('{"detected": "ing', "detected") == "ing"
    assert gemini.partial_field('{"detected": "x", "translation": "Hola, mu', "translation") == "Hola, mu"
    assert gemini.partial_field('{"translation": "caf\\u00e9 \\', "translation") == "café "
    assert gemini.parse_translation("nada") is None


def test_translate_prompt_targets():
    system, text = gemini.translate_prompt("hello", "auto")
    assert "español" in system and "inglés" in system and text == "hello"
    assert "japonés" in gemini.translate_prompt("hola", "ja")[0]
    body = gemini.build_body([("user", "x")], system=system, json_mode=True)
    assert body["generationConfig"]["responseMimeType"] == "application/json"


def test_error_message_never_includes_key():
    err = gemini.error_for(400, json.dumps({"error": {"message": "bad request"}}).encode())
    assert KEY not in err.args[0]
    with pytest.raises(GeminiError):
        raise err
