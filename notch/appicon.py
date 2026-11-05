"""Logo y color de la app que envía un aviso.

- Logo: primero el que da Windows en el aviso (AppInfo.DisplayInfo.GetLogo, ver winnotif.read_logo);
  si no hay (apps de escritorio sin paquete), el icono que el shell muestra para su id de app
  (shell:AppsFolder\\<AUMID>), el mismo del menú Inicio.
- Color: el tono dominante del logo. Decisión: si el logo es casi gris (p. ej. Autodesk, negro y blanco),
  no se inventa un color: se usa un gris claro neutro. Sin logo, un color fijo derivado del nombre,
  para que cada app tenga siempre el mismo.
"""

from __future__ import annotations

import colorsys
import ctypes
import sys
import zlib
from ctypes import wintypes

NEUTRAL = "#c7c7cc"
PALETTE = ["#0a84ff", "#30d158", "#ff9f0a", "#ff375f", "#bf5af2", "#64d2ff", "#ffd60a", "#ff453a", "#5e5ce6"]


def fallback_color(name: str) -> str:
    """Color estable por nombre de app (sin logo)."""
    return PALETTE[zlib.crc32(name.strip().lower().encode("utf-8")) % len(PALETTE)]


def initial(name: str) -> str:
    name = name.strip()
    return name[:1].upper() if name else "?"


def accent_from_pixels(pixels) -> str | None:
    """Color dominante de una lista de (r, g, b, a) 0..255. None si no hay píxeles visibles.

    Agrupa los píxeles bastante saturados por tono (24 sectores) y pesa cada uno por saturación;
    gana el sector con más peso. Si casi todo es gris, devuelve NEUTRAL.
    """
    bins = [0.0] * 24
    sums = [[0.0, 0.0, 0.0] for _ in range(24)]
    visible = 0
    colorful = 0.0
    for r, g, b, a in pixels:
        if a < 128:
            continue
        visible += 1
        h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if s < 0.35 or l < 0.12 or l > 0.92:
            continue
        w = s
        i = int(h * 24) % 24
        bins[i] += w
        sums[i][0] += r * w
        sums[i][1] += g * w
        sums[i][2] += b * w
        colorful += 1
    if visible == 0:
        return None
    if colorful < 0.08 * visible:
        return NEUTRAL
    i = max(range(24), key=lambda j: bins[j])
    r, g, b = (c / bins[i] for c in sums[i])
    # Aclarar tonos muy oscuros para que se lean sobre negro.
    h, l, s = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
    l = min(max(l, 0.5), 0.68)
    r, g, b = colorsys.hls_to_rgb(h, l, min(1.0, s))
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


# ---------------------------------------------------------------- icono del shell (Windows)

class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _GUID(ctypes.Structure):
    _fields_ = [("d1", ctypes.c_uint32), ("d2", ctypes.c_uint16), ("d3", ctypes.c_uint16),
                ("d4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    g = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(ctypes.c_wchar_p(text), ctypes.byref(g))
    return g


class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", ctypes.c_long),
                ("biYPelsPerMeter", ctypes.c_long), ("biClrUsed", wintypes.DWORD),
                ("biClrImportant", wintypes.DWORD)]


class _BITMAP(ctypes.Structure):
    _fields_ = [("bmType", ctypes.c_long), ("bmWidth", ctypes.c_long), ("bmHeight", ctypes.c_long),
                ("bmWidthBytes", ctypes.c_long), ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD),
                ("bmBits", ctypes.c_void_p)]


def _diag(msg: str) -> None:
    from .media import diag

    diag(msg)


IID_IShellItemImageFactory ="{bcc18b79-ba16-442f-80c4-8a59c30c463b}"
SIIGBF_ICONONLY = 0x4


def shell_icon_bgra(aumid: str, px: int = 64) -> tuple[int, int, bytes] | None:
    """Icono del shell para un id de app: (ancho, alto, píxeles BGRA premultiplicados de arriba abajo)."""
    if sys.platform != "win32" or not aumid:
        return None
    ole32, shell32, gdi32 = ctypes.oledll.ole32, ctypes.windll.shell32, ctypes.windll.gdi32
    try:
        ole32.CoInitializeEx(None, 2)
    except OSError:
        pass  # ya inicializado en otro modo: sirve igual
    unk = ctypes.c_void_p()
    iid = _guid(IID_IShellItemImageFactory)
    hr = shell32.SHCreateItemFromParsingName(ctypes.c_wchar_p(f"shell:AppsFolder\\{aumid}"), None,
                                             ctypes.byref(iid), ctypes.byref(unk))
    if hr != 0 or not unk:
        _diag(f"icono shell {aumid}: SHCreateItemFromParsingName hr={hr & 0xffffffff:#x}")
        return None
    vtbl = ctypes.cast(ctypes.cast(unk, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtbl[2])
    get_image = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, _SIZE, ctypes.c_int,
                                   ctypes.POINTER(ctypes.c_void_p))(vtbl[3])
    hbmp = ctypes.c_void_p()
    try:
        hr = get_image(unk, _SIZE(px, px), SIIGBF_ICONONLY, ctypes.byref(hbmp))
        if hr != 0 or not hbmp:
            _diag(f"icono shell {aumid}: GetImage hr={hr & 0xffffffff:#x}")
            return None
    finally:
        release(unk)
    try:
        bm = _BITMAP()
        gdi32.GetObjectW(hbmp, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, abs(bm.bmHeight)
        bih = _BITMAPINFOHEADER(ctypes.sizeof(_BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = ctypes.create_string_buffer(w * h * 4)
        hdc = ctypes.windll.user32.GetDC(None)
        try:
            lines = gdi32.GetDIBits(hdc, hbmp, 0, h, buf, ctypes.byref(bih), 0)
        finally:
            ctypes.windll.user32.ReleaseDC(None, hdc)
        if lines != h:
            return None
        return w, h, buf.raw
    finally:
        gdi32.DeleteObject(hbmp)
