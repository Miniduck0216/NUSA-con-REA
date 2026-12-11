"""Atajos globales con RegisterHotKey (Ctrl+Alt+Q para Pregunta, Ctrl+Alt+T para OCR).

Un hilo propio registra los atajos y espera WM_HOTKEY con GetMessage (0 % de CPU en reposo). Al
pulsarse, avisa a la interfaz con una señal de Qt (llega en el hilo de la interfaz). Windows se queda la
combinación: no llega a la app que tenga el foco. Si otra app ya la tiene registrada, se anota en
`failed` y la app lo dice una vez.
"""

from __future__ import annotations

import sys
import threading

from PySide6.QtCore import QObject, Signal

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
VK_Q, VK_T = 0x51, 0x54
WM_HOTKEY, WM_QUIT, WM_APP = 0x0312, 0x0012, 0x8000
WM_SET = WM_APP + 7  # wparam = índice del atajo, lparam = 1 activar / 0 desactivar

HOTKEYS = {
    "ask": (MOD_CONTROL | MOD_ALT, VK_Q, "Ctrl+Alt+Q"),
    "ocr": (MOD_CONTROL | MOD_ALT, VK_T, "Ctrl+Alt+T"),
}


class GlobalHotkeys(QObject):
    triggered = Signal(str)
    failed_changed = Signal(str)  # nombre del atajo que no se pudo registrar

    def __init__(self, wanted: dict[str, bool], parent=None) -> None:
        super().__init__(parent)
        self._names = list(HOTKEYS)
        self._wanted = {n: bool(wanted.get(n, True)) for n in self._names}
        self.failed: set[str] = set()
        self.active: set[str] = set()
        self._tid = 0
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if sys.platform != "win32" or self._thread is not None:
            return False
        self._thread = threading.Thread(target=self._loop, name="mi-notch-atajos", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return True

    def set_enabled(self, name: str, on: bool) -> None:
        if name not in self._wanted:
            return
        self._wanted[name] = on
        if self._tid:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_SET, self._names.index(name), 1 if on else 0)

    def stop(self) -> None:
        if self._tid:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
        self._tid = 0

    # ---- hilo de los atajos

    def _register(self, user32, name: str, on: bool) -> None:
        i = self._names.index(name)
        if on and name not in self.active:
            mods, vk, _label = HOTKEYS[name]
            if user32.RegisterHotKey(None, i + 1, mods | MOD_NOREPEAT, vk):
                self.active.add(name)
                self.failed.discard(name)
            else:
                self.failed.add(name)
                self.failed_changed.emit(name)
        elif not on and name in self.active:
            user32.UnregisterHotKey(None, i + 1)
            self.active.discard(name)
            self.failed.discard(name)

    def _loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        msg = wintypes.MSG()
        # Crea la cola de mensajes del hilo antes de que nadie le escriba.
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._tid = kernel32.GetCurrentThreadId()
        for name in self._names:
            self._register(user32, name, self._wanted[name])
        self._ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    i = int(msg.wParam) - 1
                    if 0 <= i < len(self._names):
                        self.triggered.emit(self._names[i])
                elif msg.message == WM_SET:
                    i = int(msg.wParam)
                    if 0 <= i < len(self._names):
                        self._register(user32, self._names[i], bool(msg.lParam))
        finally:
            for name in list(self.active):
                user32.UnregisterHotKey(None, self._names.index(name) + 1)
            self.active.clear()
