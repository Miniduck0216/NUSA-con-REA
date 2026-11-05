"""Vigila cuándo APARECE una ventana (SetWinEventHook, EVENT_OBJECT_SHOW) para ocultar al momento
los avisos ajenos que duplican al del notch:

- `CNewOsd` de AsusOSD.exe: el aviso de ASUS (Bloq Num, Bloq Mayús, brillo…).
- La ventanita del aviso de brillo de Windows (shellhost/explorer), solo si aparece justo alrededor
  de un cambio de brillo.

Antes se buscaba recorriendo ventanas cada frame *después* del cambio, y el aviso ya estaba visible:
se descartaba como "abierto de antes". Con este gancho Windows nos avisa en el mismo instante.
No lee títulos ni contenido de ventanas: solo proceso, clase y posición.
"""

from __future__ import annotations

import sys
import time
from collections import deque
from typing import Callable

EVENT_OBJECT_SHOW = 0x8002
WINEVENT_OUTOFCONTEXT = 0x0000
WINEVENT_SKIPOWNPROCESS = 0x0002
OBJID_WINDOW = 0

ASUS_OSD = ("asusosd.exe", "CNewOsd")
SHELL_EXES = {"shellhost.exe", "explorer.exe", "shellexperiencehost.exe"}


def should_hide(exe: str, cls: str, rect: tuple[int, int, int, int], screen: tuple[int, int],
                brightness_age: float | None, hide_asus: bool, hide_windows: bool) -> str | None:
    """Motivo para ocultar ("asus" / "windows") o None. Lógica pura.

    - ASUS: siempre que aparece su ventana de aviso (si está activado).
    - Windows: ventana del shell que aparece a menos de 0,6 s de un cambio de brillo, y que es o bien
      pequeña (el aviso) o bien la capa transparente a pantalla completa donde Windows 11 lo dibuja.
      Nunca fuera de ese margen: así no se toca el menú Inicio, la configuración rápida, etc.
    """
    if hide_asus and (exe, cls) == ASUS_OSD:
        return "asus"
    if not hide_windows or exe not in SHELL_EXES or brightness_age is None or brightness_age > 0.6:
        return None
    _x, _y, w, h = rect
    sw, sh = screen
    small = 20 <= w <= sw * 0.35 and 20 <= h <= sh * 0.2
    overlay = cls == "XamlExplorerHostIslandWindow" and w >= sw * 0.9 and h >= sh * 0.8
    return "windows" if small or overlay else None


class ShowWatcher:
    """Llama a `on_show(hwnd, exe, cls, rect, t)` cuando aparece una ventana de primer nivel de otro proceso."""

    def __init__(self, on_show: Callable) -> None:
        self._on_show = on_show
        self._hook = None
        self._proc = None
        self._exe_cache: dict[int, str] = {}
        self.recent: deque = deque(maxlen=40)  # (t, hwnd, exe, cls, rect) de los últimos segundos

    @property
    def installed(self) -> bool:
        return self._hook is not None

    def install(self) -> bool:
        if sys.platform != "win32" or self._hook:
            return bool(self._hook)
        import ctypes
        from ctypes import wintypes

        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        proc_t = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND, wintypes.LONG,
                                    wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
        u.SetWinEventHook.restype = wintypes.HANDLE
        u.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, proc_t,
                                      wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        u.GetAncestor.restype = wintypes.HWND

        def exe_of(pid: int) -> str:
            if pid in self._exe_cache:
                return self._exe_cache[pid]
            h = k.OpenProcess(0x1000, False, pid)
            name = "?"
            if h:
                buf = ctypes.create_unicode_buffer(260)
                n = wintypes.DWORD(260)
                if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    name = buf.value.rsplit("\\", 1)[-1].lower()
                k.CloseHandle(h)
            if len(self._exe_cache) > 500:
                self._exe_cache.clear()
            self._exe_cache[pid] = name
            return name

        def proc(_hook, _event, hwnd, id_object, _id_child, _thread, _time):
            try:
                if id_object != OBJID_WINDOW or not hwnd or u.GetAncestor(hwnd, 2) != hwnd:
                    return
                pid = wintypes.DWORD()
                u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                exe = exe_of(pid.value)
                if exe not in SHELL_EXES and exe != ASUS_OSD[0]:
                    return  # solo interesan el shell y el aviso de ASUS
                c = ctypes.create_unicode_buffer(128)
                u.GetClassNameW(hwnd, c, 128)
                r = wintypes.RECT()
                u.GetWindowRect(hwnd, ctypes.byref(r))
                item = (time.monotonic(), int(hwnd), exe, c.value, (r.left, r.top, r.right - r.left, r.bottom - r.top))
                self.recent.append(item)
                self._on_show(*item[1:], item[0])
            except Exception:
                pass

        self._proc = proc_t(proc)  # referencia viva
        self._hook = u.SetWinEventHook(EVENT_OBJECT_SHOW, EVENT_OBJECT_SHOW, None, self._proc, 0, 0,
                                       WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)
        return bool(self._hook)

    def uninstall(self) -> None:
        if self._hook and sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.UnhookWinEvent(self._hook)
        self._hook = None
