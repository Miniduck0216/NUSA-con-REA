"""Instancia única: si mi-notch ya está abierto, la segunda copia avisa a la primera y se cierra.

- Detección: mutex con nombre de Windows (`Local\\MiNotch.SingleInstance`). El sistema lo libera
  aunque la app se cierre de golpe, así que no quedan bloqueos huérfanos.
- Aviso: QLocalServer/QLocalSocket (tubería con nombre) para que la primera muestre "ya está abierto".
"""

from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

ERROR_ALREADY_EXISTS = 183


class SingleInstance(QObject):
    message = Signal(str)

    def __init__(self, name: str = "MiNotch") -> None:
        super().__init__()
        self.name = name
        self._mutex = None
        self._server: QLocalServer | None = None
        self._sockets: list[QLocalSocket] = []

    def _take_mutex(self) -> bool:
        if sys.platform != "win32":
            return True
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        handle = kernel32.CreateMutexW(None, False, f"Local\\{self.name}.SingleInstance")
        if not handle:
            return True  # sin mutex no se bloquea el arranque
        if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            return False
        self._mutex = handle  # se mantiene abierto mientras viva la app
        return True

    def acquire(self) -> bool:
        """True si esta es la primera instancia (y empieza a escuchar avisos)."""
        if not self._take_mutex():
            return False
        QLocalServer.removeServer(self.name)  # tubería vieja de un cierre brusco
        self._server = QLocalServer(self)
        self._server.newConnection.connect(self._on_connection)
        self._server.listen(self.name)
        return True

    def notify(self, text: str = "activate", timeout_ms: int = 1500) -> bool:
        """Desde la segunda instancia: manda un mensaje a la primera."""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(text.encode("utf-8"))
        ok = sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        return ok

    def _on_connection(self) -> None:
        # Sin lambdas que capturen el socket: Qt lo borra al desconectarse y una lambda
        # podría usarlo después (acceso inválido a memoria).
        while self._server and self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            self._sockets.append(sock)
            sock.readyRead.connect(self._on_ready)
            sock.disconnected.connect(self._on_gone)
            if sock.bytesAvailable():
                self._read(sock)

    def _on_ready(self) -> None:
        sock = self.sender()
        if isinstance(sock, QLocalSocket):
            self._read(sock)

    def _on_gone(self) -> None:
        sock = self.sender()
        if isinstance(sock, QLocalSocket):
            if sock in self._sockets:
                self._sockets.remove(sock)
            sock.deleteLater()

    def _read(self, sock: QLocalSocket) -> None:
        data = bytes(sock.readAll()).decode("utf-8", "replace").strip()
        if data:
            self.message.emit(data)

    def release(self) -> None:
        for sock in self._sockets:
            sock.readyRead.disconnect(self._on_ready)
            sock.disconnected.disconnect(self._on_gone)
            sock.abort()
            sock.deleteLater()
        self._sockets.clear()
        if self._server:
            self._server.newConnection.disconnect(self._on_connection)
            self._server.close()
            self._server.deleteLater()
            self._server = None
        if self._mutex and sys.platform == "win32":
            import ctypes

            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._mutex))
            self._mutex = None
