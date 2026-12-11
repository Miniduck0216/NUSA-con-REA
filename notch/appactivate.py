"""Abrir la app que envió un aviso: activa su ventana si ya está abierta; si no, la lanza por su AUMID.

Se busca entre las ventanas visibles la que mejor encaja con el aviso (id de la app del paquete, nombre
del ejecutable, título). Si no hay ninguna, `shell:AppsFolder\\<AUMID>` abre la app (Windows reutiliza la
instancia abierta en la mayoría). Bloquea un poco: llamar desde un hilo aparte.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class WinInfo:
    hwnd: int
    exe: str  # nombre del ejecutable en minúsculas ("discord.exe")
    title: str
    aumid: str = ""  # id de la app si el proceso es de un paquete


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_score(aumid: str, app: str, w: WinInfo) -> int:
    """Cuánto encaja una ventana con el aviso. 0 = nada."""
    if aumid and w.aumid and aumid.lower() == w.aumid.lower():
        return 100
    stem = _norm(os.path.splitext(w.exe)[0])
    name = _norm(app)
    score = 0
    if aumid.lower().endswith(".exe") and os.path.basename(aumid.replace("\\", "/")).lower() == w.exe:
        score = max(score, 90)
    if stem and name and stem == name:
        score = max(score, 80)
    elif stem and name and len(stem) >= 4 and len(name) >= 4 and (stem in name or name in stem):
        score = max(score, 60)
    tokens = {_norm(t) for t in re.split(r"[!._\\/\s-]+", aumid) if len(_norm(t)) >= 4}
    if stem and len(stem) >= 4 and any(stem in t or t in stem for t in tokens):
        score = max(score, 50)
    if name and len(name) >= 3 and name in _norm(w.title):
        score = max(score, 40)
    return score


def best_window(aumid: str, app: str, wins: list[WinInfo]) -> int | None:
    """Ventana que más encaja (la de más arriba si empatan). None si ninguna encaja."""
    best, best_score = None, 0
    for w in wins:  # en orden Z: la primera es la de encima
        sc = match_score(aumid, app, w)
        if sc > best_score:
            best, best_score = w.hwnd, sc
    return best if best_score >= 40 else None


def windows() -> list[WinInfo]:
    """Ventanas de nivel superior visibles (sin las propias), en orden Z."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    dwm = ctypes.windll.dwmapi
    own = os.getpid()
    out: list[WinInfo] = []
    names: dict[int, tuple[str, str]] = {}

    def proc_info(pid: int) -> tuple[str, str]:
        if pid in names:
            return names[pid]
        exe, aumid = "", ""
        h = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if h:
            try:
                size = wintypes.DWORD(1024)
                buf = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                    exe = os.path.basename(buf.value).lower()
                n = ctypes.c_uint32(256)
                abuf = ctypes.create_unicode_buffer(256)
                if kernel32.GetApplicationUserModelId(h, ctypes.byref(n), abuf) == 0:
                    aumid = abuf.value
            except (OSError, AttributeError):
                pass
            finally:
                kernel32.CloseHandle(h)
        names[pid] = (exe, aumid)
        return exe, aumid

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _l):
        try:
            if not user32.IsWindowVisible(hwnd) or user32.GetWindow(hwnd, 4):  # GW_OWNER: ventanas hijas
                return True
            ex = user32.GetWindowLongW(hwnd, -20)
            if ex & 0x80:  # WS_EX_TOOLWINDOW
                return True
            cloaked = ctypes.c_int(0)
            dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)  # DWMWA_CLOAKED
            if cloaked.value:
                return True
            n = user32.GetWindowTextLengthW(hwnd)
            if n <= 0:
                return True
            title = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, title, n + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == own:
                return True
            exe, aumid = proc_info(pid.value)
            if exe == "applicationframehost.exe":  # apps de la tienda: el título es lo que vale
                exe = ""
            out.append(WinInfo(int(hwnd), exe, title.value, aumid))
        except Exception:
            pass
        return True

    user32.EnumWindows(cb, 0)
    return out


def activate(aumid: str, app: str) -> bool:
    """Trae al frente la app del aviso o la abre. True si se hizo algo."""
    if sys.platform != "win32":
        return False
    import ctypes

    user32 = ctypes.windll.user32
    hwnd = best_window(aumid, app, windows())
    if hwnd:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    if aumid and len(aumid) < 300 and not re.search(r'["<>|\x00-\x1f]', aumid):
        user32.AllowSetForegroundWindow(-1)  # ASFW_ANY: la app que se abre puede ponerse delante
        rc = ctypes.windll.shell32.ShellExecuteW(None, "open", f"shell:AppsFolder\\{aumid}", None, None, 1)
        return rc > 32
    return False
