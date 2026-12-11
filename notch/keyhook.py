"""Gancho de teclado de bajo nivel (WH_KEYBOARD_LL) solo para Bloq Mayús y teclas de volumen.

Por qué:
- Bloq Mayús: GetKeyState solo se actualiza cuando NUESTRO hilo recibe teclado; sin foco llegaba tarde
  o se perdían pulsaciones rápidas. El gancho ve cada pulsación al instante.
- Volumen: si el gancho se queda las teclas de volumen y el notch cambia el volumen él mismo,
  Windows no muestra su propio aviso (solo sale el del notch).

Atajos de respaldo: si otra app ya tenía registrado Ctrl+Alt+Q o Ctrl+Alt+T (RegisterHotKey
falla), el gancho los reconoce y se los queda (solo esas dos combinaciones).

Privacidad: no se guarda ni se registra ninguna tecla. Todo lo que no sea Bloq Mayús, volumen o esos
atajos se devuelve a Windows sin mirarlo. Si la app se cuelga, Windows quita el gancho solo (tiempo límite).
El brillo NO pasa por aquí: sus teclas las gestiona el firmware del portátil, no llegan como teclas.
"""

from __future__ import annotations

import sys
from typing import Callable

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_KEYUP, WM_SYSKEYDOWN, WM_SYSKEYUP = 0x0100, 0x0101, 0x0104, 0x0105
VK_CAPITAL = 0x14
VK_NUMLOCK = 0x90
VK_VOLUME_MUTE, VK_VOLUME_DOWN, VK_VOLUME_UP = 0xAD, 0xAE, 0xAF
LLKHF_INJECTED = 0x10
VOLUME_KEYS = {VK_VOLUME_MUTE: "mute", VK_VOLUME_DOWN: "down", VK_VOLUME_UP: "up"}
VK_Q, VK_T = 0x51, 0x54
VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C
COMBOS = {VK_Q: "ask", VK_T: "ocr"}  # con Ctrl+Alt (sin Mayús ni Windows)


def classify_combo(vk: int, down: bool, injected: bool, ctrl: bool, alt: bool, other_mods: bool,
                   wanted: set[str]) -> tuple[str | None, bool]:
    """(evento "hotkey-ask" / "hotkey-ocr", tragar) para los atajos de respaldo. Lógica pura."""
    name = COMBOS.get(vk)
    if injected or name is None or name not in wanted or not (ctrl and alt) or other_mods:
        return None, False
    return (f"hotkey-{name}" if down else None), True


def classify(vk: int, down: bool, injected: bool, take_volume: bool) -> tuple[str | None, bool]:
    """(evento, tragar). Lógica pura para poder probarla.

    - Bloq Mayús / Bloq Num al bajar: evento "caps" / "num"; nunca se tragan (Windows cambia el estado).
    - Volumen: si take_volume, evento al bajar ("up"/"down"/"mute") y se traga al bajar y al subir.
    - Teclas inyectadas por otros programas no se tocan.
    """
    if injected:
        return None, False
    if vk == VK_CAPITAL:
        return ("caps" if down else None), False
    if vk == VK_NUMLOCK:
        return ("num" if down else None), False
    if vk in VOLUME_KEYS and take_volume:
        return (VOLUME_KEYS[vk] if down else None), True
    return None, False


class KeyHook:
    def __init__(self, on_event: Callable[[str], None], take_volume: Callable[[], bool]) -> None:
        self._on_event = on_event
        self._take_volume = take_volume
        self.combos: set[str] = set()  # atajos que atiende el gancho porque otra app los tenía
        self._hook = None
        self._proc = None  # referencia viva al callback (si no, Python lo libera y Windows se cuelga)

    @property
    def installed(self) -> bool:
        return self._hook is not None

    def install(self) -> bool:
        if sys.platform != "win32" or self._hook:
            return bool(self._hook)
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

        LRESULT = ctypes.c_ssize_t
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.CallNextHookEx.restype = LRESULT
        user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.SetWindowsHookExW.restype = ctypes.c_void_p
        user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]

        def proc(code, wparam, lparam):
            if code == 0:
                try:
                    kb = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    vk, injected = int(kb.vkCode), bool(kb.flags & LLKHF_INJECTED)
                    event, swallow = classify(vk, down, injected, self._take_volume())
                    if not event and not swallow and self.combos and vk in COMBOS:
                        key = user32.GetAsyncKeyState
                        pressed = lambda v: bool(key(v) & 0x8000)  # noqa: E731
                        event, swallow = classify_combo(
                            vk, down, injected, pressed(VK_CONTROL), pressed(VK_MENU),
                            pressed(VK_SHIFT) or pressed(VK_LWIN) or pressed(VK_RWIN), self.combos)
                    if event:
                        self._on_event(event)  # debe ser rápido: la app solo lo encola
                    if swallow:
                        return 1
                except Exception:
                    pass
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(proc)
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, None, 0)
        return bool(self._hook)

    def uninstall(self) -> None:
        if self._hook and sys.platform == "win32":
            import ctypes

            ctypes.windll.user32.UnhookWindowsHookEx(ctypes.c_void_p(self._hook))
        self._hook = None
