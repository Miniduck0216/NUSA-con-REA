"""Avisos de Windows (UserNotificationListener).

Windows solo deja leerlos a apps con identidad de paquete que declaren `userNotificationListener`
(ver AppxManifest.xml). Sin paquete, la app sigue funcionando y solo recibe avisos por post_notification.
Los avisos se guardan solo en memoria.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

APPMODEL_ERROR_NO_PACKAGE = 15700
OWN_APP_NAMES = {"mi-notch"}


def package_full_name() -> str | None:
    """Nombre completo del paquete si el proceso tiene identidad; None si no."""
    if sys.platform != "win32":
        return None
    import ctypes

    length = ctypes.c_uint32(0)
    rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
    if rc == APPMODEL_ERROR_NO_PACKAGE or length.value == 0:
        return None
    buf = ctypes.create_unicode_buffer(length.value)
    if ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), buf) != 0:
        return None
    return buf.value


def package_family_name(full_name: str) -> str:
    """'Nombre_1.0.0.0_x64__hash' → 'Nombre_hash' (para shell:AppsFolder)."""
    parts = full_name.split("_")
    return f"{parts[0]}_{parts[-1]}" if len(parts) >= 2 else full_name


@dataclass(frozen=True)
class WinNotification:
    id: int
    app: str
    title: str
    body: str
    # Logo de la app: bytes de imagen (PNG…) tal como lo da Windows, o (ancho, alto, BGRA premultiplicado)
    # del icono del shell. None si no hay ninguno.
    logo: bytes | tuple | None = None
    aumid: str = ""


LOGO_PX = 64


def split_texts(texts: list[str]) -> tuple[str, str]:
    """Textos de un toast → (título, cuerpo). El primero es el título; el resto, el cuerpo."""
    texts = [t.strip() for t in texts if t and t.strip()]
    if not texts:
        return "", ""
    return texts[0], " ".join(texts[1:])


class NotificationTracker:
    """Detecta avisos nuevos por id. La primera lectura no cuenta como nueva:
    decisión, los avisos que ya estaban al arrancar van a la página Hoy sin saltar en la píldora."""

    def __init__(self) -> None:
        self._seen: set[int] | None = None

    def update(self, items: list[WinNotification]) -> tuple[list[WinNotification], bool]:
        """(avisos a mostrar, es_primera_lectura)."""
        items = [n for n in items if n.app.lower() not in OWN_APP_NAMES]
        if self._seen is None:
            self._seen = {n.id for n in items}
            return items, True
        new = [n for n in items if n.id not in self._seen]
        self._seen |= {n.id for n in items}
        return new, False


async def in_thread(fn, *args):
    """Ejecuta fn en un hilo propio y espera el resultado. No usa asyncio.to_thread: en el intérprete
    del paquete (3.15) run_in_executor fallaba con "'lazy_import' object is not callable"."""
    import asyncio
    import threading

    loop = asyncio.get_running_loop()
    fut = loop.create_future()

    def work():
        try:
            res, err = fn(*args), None
        except BaseException as e:  # noqa: BLE001
            res, err = None, e

        def done():
            if fut.done():
                return
            if err is not None:
                fut.set_exception(err)
            else:
                fut.set_result(res)

        loop.call_soon_threadsafe(done)

    threading.Thread(target=work, name="mi-notch-icono", daemon=True).start()
    return await fut


async def read_logo(app_info) -> bytes | None:
    """Logo de la app que envió el aviso (AppInfo.DisplayInfo.GetLogo). None si Windows no da ninguno."""
    from winrt.windows.foundation import Size
    from winrt.windows.storage.streams import DataReader, InputStreamOptions

    try:
        ref = app_info.display_info.get_logo(Size(LOGO_PX, LOGO_PX))
        if ref is None:
            return None
        stream = await ref.open_read_async()
        size = int(stream.size)
        if not 0 < size <= 4_000_000:
            return None
        reader = DataReader(stream.get_input_stream_at(0))
        reader.input_stream_options = InputStreamOptions.READ_AHEAD
        await reader.load_async(size)
        buf = reader.read_buffer(size)
        return bytes(buf)
    except Exception as e:
        from .media import diag

        diag(f"logo winrt: {type(e).__name__}: {e}")
        return None


async def read_notifications(state: dict) -> list[WinNotification] | None:
    """Lee los toasts del Centro de actividades. Actualiza state['access'].

    Devuelve None si no hay permiso. Se llama desde el hilo WinRT (asyncio).
    """
    from winrt.windows.ui.notifications import KnownNotificationBindings, NotificationKinds
    from winrt.windows.ui.notifications.management import UserNotificationListener

    listener = UserNotificationListener.current
    status = int(listener.get_access_status())  # 0 sin decidir, 1 permitido, 2 denegado
    if status == 0 and not state.get("asked"):
        state["asked"] = True
        status = int(await listener.request_access_async())
    state["access"] = {0: "unspecified", 1: "allowed", 2: "denied"}.get(status, "denied")
    if status != 1:
        return None
    out = []
    logos: dict = state.setdefault("logos", {})  # caché por id de app: el logo se lee una sola vez
    for n in await listener.get_notifications_async(NotificationKinds.TOAST):
        try:
            info = n.app_info
            app = info.display_info.display_name if info else ""
            aumid = ""
            try:
                aumid = info.app_user_model_id if info else ""
            except Exception:
                pass
            binding = n.notification.visual.get_binding(KnownNotificationBindings.toast_generic)
            texts = [t.text for t in binding.get_text_elements()] if binding else []
            title, body = split_texts(texts)
            key = aumid or app
            if key not in logos:
                # Primero el icono del shell (el del menú Inicio): funciona con apps empaquetadas y de
                # escritorio. Si no hay, el logo que da Windows en el aviso.
                # Cada lectura con límite de tiempo; el icono del shell en otro hilo (COM propio).
                import asyncio
                import importlib

                shell_icon_bgra = importlib.import_module("notch.appicon").shell_icon_bgra

                logo = None
                if aumid:
                    try:
                        logo = await asyncio.wait_for(in_thread(shell_icon_bgra, aumid, LOGO_PX), 2)
                    except Exception as e:
                        import traceback

                        from .media import diag

                        diag(f"icono shell {aumid}: {type(e).__name__}: {e}\n{traceback.format_exc()}")
                        logo = None
                if logo is None and info:
                    try:
                        logo = await asyncio.wait_for(read_logo(info), 2)
                    except Exception:
                        logo = None
                logos[key] = logo
                from .media import diag

                kind = "ninguno" if logo is None else "shell" if isinstance(logo, tuple) else "winrt"
                diag(f"logo app={aumid or '(sin id)'}: {kind}")
            out.append(WinNotification(int(n.id), app or "Windows", title, body, logos[key], aumid))
        except Exception:
            continue
    return out
