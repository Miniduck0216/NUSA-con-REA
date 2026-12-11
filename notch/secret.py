"""Secretos de los ajustes (clave de Gemini, URL secreta del calendario) cifrados con DPAPI de Windows.

Solo tu usuario de Windows en este PC puede descifrarlos: si alguien copia settings.json a otro equipo,
no sirven. Fuera de Windows (o si DPAPI falla) se guardan tal cual, como antes.
"""

from __future__ import annotations

import base64
import sys

PREFIX = "dpapi:"


def _blob_type():
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    return Blob


def _call(fn_name: str, data: bytes) -> bytes | None:
    import ctypes

    Blob = _blob_type()
    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    fn = getattr(ctypes.windll.crypt32, fn_name)
    ok = fn(ctypes.byref(src), None, None, None, None, 0x1, ctypes.byref(out))  # 0x1: sin interfaz
    if not ok:
        return None
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


def protect(text: str) -> str:
    if not text or sys.platform != "win32":
        return text
    try:
        blob = _call("CryptProtectData", text.encode("utf-8"))
    except (OSError, AttributeError):
        blob = None
    return PREFIX + base64.b64encode(blob).decode("ascii") if blob else text


def unprotect(text: str) -> str:
    """Valor guardado → texto. Si no se puede descifrar (otro usuario u otro PC), vacío."""
    if not isinstance(text, str) or not text.startswith(PREFIX):
        return text if isinstance(text, str) else ""
    if sys.platform != "win32":
        return ""
    try:
        data = _call("CryptUnprotectData", base64.b64decode(text[len(PREFIX):]))
    except (OSError, AttributeError, ValueError):
        data = None
    return data.decode("utf-8", errors="replace") if data else ""
