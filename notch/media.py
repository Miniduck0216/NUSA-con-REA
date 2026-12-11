"""Música de cualquier reproductor y dispositivos Bluetooth, vía WinRT (pywinrt) en un hilo aparte.

- Música: GlobalSystemMediaTransportControlsSessionManager (la sesión "Reproduciendo ahora" de
  Windows). Funciona con Spotify, Apple Music, navegadores con YouTube y cualquier app que la publique.
- Bluetooth: lista de dispositivos conectados cada 3 s.

La interfaz solo lee `worker.media` / `worker.bt_connected` (cambios de referencia atómicos) y manda
órdenes con `worker.command(...)`; nunca espera al hilo.
"""

from __future__ import annotations

import asyncio
import threading
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone


@dataclass(frozen=True)
class MediaState:
    title: str
    artist: str
    album: str
    app_id: str
    playing: bool
    position: float  # segundos en `sampled`
    duration: float
    sampled: float  # time.monotonic() de la muestra
    can_seek: bool = True
    art: bytes | None = None

    @property
    def key(self) -> tuple[str, str, str]:
        return self.app_id, self.artist, self.title

    def position_at(self, now: float) -> float:
        pos = self.position + (now - self.sampled if self.playing else 0.0)
        return max(0.0, min(pos, self.duration)) if self.duration > 0 else max(0.0, pos)


def extrapolate_position(position: float, last_updated: datetime | None, now_utc: datetime, playing: bool) -> float:
    """Posición actual a partir de la última que publicó la app.

    Algunas apps publican una fecha absurda (año 1601) o futura: entonces no se extrapola.
    """
    if not playing or last_updated is None:
        return position
    delta = (now_utc - last_updated).total_seconds()
    if 0 <= delta < 6 * 3600:
        return position + delta
    return position


def diag(msg: str) -> None:
    """Registro de diagnóstico del hilo WinRT (%LOCALAPPDATA%\\mi-notch\\winrt_diag.txt).
    Solo estados y errores; nunca el texto de avisos ni de canciones. Máx. ~200 KB."""
    import os
    from pathlib import Path

    try:
        path = Path(os.environ.get("LOCALAPPDATA", ".")) / "mi-notch" / "winrt_diag.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 200_000:
            path.unlink()
        with path.open("a", encoding="utf-8") as f:
            print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", file=f)
    except OSError:
        pass


class WinRTWorker(threading.Thread):
    MEDIA_EVERY = 0.25
    PROPS_EVERY = 1.0
    BT_EVERY = 30.0  # solo respaldo: los cambios llegan al momento por el DeviceWatcher (antes cada 2 s, innecesario)
    NOTIF_EVERY = 1.5

    def __init__(self) -> None:
        super().__init__(name="winrt-worker", daemon=True)
        self.media: MediaState | None = None
        self.bt_connected: set[str] | None = None
        self.bt_battery: dict[str, int] = {}  # nombre → % de batería (si el dispositivo lo publica)
        # Avisos de Windows: solo con identidad de paquete (ver winnotif.py).
        self.notifications = None  # list[WinNotification] | None
        self.notif_state: dict = {"access": "no-package"}
        self.available = True
        self._loop: asyncio.AbstractEventLoop | None = None
        self._session = None
        self._props = None
        self._props_at = 0.0
        self._art_key = None
        self._art: bytes | None = None
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception:
            import traceback

            diag("hilo WinRT terminado por error:\n" + traceback.format_exc())
            self.available = False

    async def _main(self) -> None:
        from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

        from .winnotif import package_full_name, read_notifications

        self._loop = asyncio.get_running_loop()
        mgr = await Manager.request_async()
        self._mgr = mgr
        packaged = package_full_name() is not None
        self._start_bt_watcher()
        if packaged:
            # Tarea aparte con límite de tiempo: si leer un aviso o un logo se atasca, la música sigue.
            self._notif_task = asyncio.create_task(self._notif_loop(read_notifications))
        bt_at = 0.0
        diag(f"inicio: paquete={packaged}")
        last_err = None
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._poll_media(mgr), 5)
                if last_err is not None:
                    diag("música: vuelve a leerse")
                    last_err = None
            except Exception as e:  # incluye TimeoutError
                err = f"{type(e).__name__}: {e}"
                if err != last_err:
                    diag(f"música: error {err}")
                    last_err = err
                self.media = None
                self._session = None
            now = time.monotonic()
            if now - bt_at >= self.BT_EVERY:
                bt_at = now
                try:
                    self.bt_connected = await self._poll_bt()
                except Exception:
                    pass
            await asyncio.sleep(self.MEDIA_EVERY)

    async def _notif_loop(self, read_notifications) -> None:
        while not self._stop.is_set():
            try:
                self.notifications = await asyncio.wait_for(read_notifications(self.notif_state), 8)
            except Exception as e:  # incluye TimeoutError
                diag(f"avisos: error {type(e).__name__}: {e}")
                self.notif_state["access"] = "error"
            await asyncio.sleep(self.NOTIF_EVERY)

    async def _poll_media(self, mgr) -> None:
        session = mgr.get_current_session()
        self._session = session
        if session is None:
            self.media = None
            return
        now = time.monotonic()
        if self._props is None or now - self._props_at >= self.PROPS_EVERY:
            self._props = await session.try_get_media_properties_async()
            self._props_at = now
        props = self._props
        info = session.get_playback_info()
        tl = session.get_timeline_properties()
        playing = int(info.playback_status) == 4  # PLAYING
        duration = max(0.0, (tl.end_time - tl.start_time).total_seconds())
        position = extrapolate_position(
            (tl.position - tl.start_time).total_seconds(),
            getattr(tl, "last_updated_time", None),
            datetime.now(timezone.utc),
            playing,
        )
        app_id = session.source_app_user_model_id or ""
        key = (app_id, props.artist or "", props.title or "")
        if key != self._art_key:
            self._art_key = key
            self._art = await self._read_thumbnail(props.thumbnail)
        controls = info.controls
        self.media = MediaState(
            title=props.title or "",
            artist=props.artist or "",
            album=props.album_title or "",
            app_id=app_id,
            playing=playing,
            position=position,
            duration=duration,
            sampled=now,
            can_seek=bool(getattr(controls, "is_playback_position_enabled", True)) and duration > 0,
            art=self._art,
        )

    async def _read_thumbnail(self, ref) -> bytes | None:
        if ref is None:
            return None
        try:
            from winrt.windows.storage.streams import DataReader

            stream = await ref.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > 8 * 1024 * 1024:
                return None
            reader = DataReader(stream.get_input_stream_at(0))
            await reader.load_async(size)
            buf = bytearray(size)
            try:
                reader.read_bytes(buf)
            except TypeError:
                buf = bytearray(bytes(reader.read_buffer(size)))
            return bytes(buf)
        except Exception:
            return None

    # ------------------------------------------------------------ Bluetooth por eventos

    def _start_bt_watcher(self) -> None:
        """DeviceWatcher sobre "dispositivos BT conectados": Windows avisa al momento de cada conexión y
        desconexión (antes se consultaba cada 3 s y la tarjeta llegaba tarde)."""
        try:
            from winrt.windows.devices.bluetooth import BluetoothConnectionStatus, BluetoothDevice
            from winrt.windows.devices.enumeration import DeviceInformation

            sel = BluetoothDevice.get_device_selector_from_connection_status(BluetoothConnectionStatus.CONNECTED)
            watcher = DeviceInformation.create_watcher_aqs_filter(sel)
            self._bt_ids: dict[str, str] = {}

            def added(_w, info):
                if info.name:
                    self._bt_ids[info.id] = info.name
                    self.bt_connected = set(self._bt_ids.values())
                    if self._loop is not None:
                        asyncio.run_coroutine_threadsafe(self._read_bt_battery(), self._loop)

            def removed(_w, update):
                self._bt_ids.pop(update.id, None)
                self.bt_connected = set(self._bt_ids.values())

            watcher.add_added(added)
            watcher.add_removed(removed)
            watcher.start()
            self._bt_watcher = watcher  # referencia viva
        except Exception:
            self._bt_watcher = None

    async def _read_bt_battery(self) -> None:
        """Nivel de batería que Windows guarda para auriculares BT (propiedad DEVPKEY_Bluetooth_Battery).
        No todos los dispositivos lo publican: entonces no se muestra."""
        await asyncio.sleep(1.5)  # Windows lo rellena un momento después de conectar
        try:
            from winrt.windows.devices.enumeration.pnp import PnpObject, PnpObjectType

            from winrt.system import unbox_string, unbox_uint8

            key = "{104EA319-6EE2-4701-BD47-8DDBF425BBE5} 2"
            objs = await PnpObject.find_all_async(PnpObjectType.DEVICE, [key, "System.ItemNameDisplay"])
            levels: dict[str, int] = {}
            for o in objs:
                props = o.properties
                raw_level = props.lookup(key) if props.has_key(key) else None
                raw_name = props.lookup("System.ItemNameDisplay") if props.has_key("System.ItemNameDisplay") else None
                if raw_level is None or raw_name is None:  # la mayoría de dispositivos no lo publican
                    continue
                try:  # WinRT entrega los valores "en caja": hay que desempaquetarlos
                    levels[unbox_string(raw_name)] = int(unbox_uint8(raw_level))
                except Exception:
                    continue
            out = {}
            for name in self.bt_connected or set():
                match = next((v for n, v in levels.items() if n == name or n.startswith(name)), None)
                if match is not None:
                    out[name] = match
            self.bt_battery = out
        except Exception:
            pass

    async def _poll_bt(self) -> set[str]:
        from winrt.windows.devices.bluetooth import BluetoothConnectionStatus, BluetoothDevice
        from winrt.windows.devices.enumeration import DeviceInformation

        sel = BluetoothDevice.get_device_selector_from_connection_status(BluetoothConnectionStatus.CONNECTED)
        devs = await DeviceInformation.find_all_async_aqs_filter(sel)
        return {d.name for d in devs if d.name}

    # ------------------------------------------------------------ órdenes

    def command(self, name: str, arg: float | None = None) -> None:
        """Órdenes: toggle, play, pause, next, prev, seek (segundos), pause_all. Sin espera."""
        loop, session = self._loop, self._session
        if name == "pause_all":  # todo lo que suena (Spotify, navegador…), no solo la sesión actual
            mgr = getattr(self, "_mgr", None)
            if loop is not None and mgr is not None:
                if self.media is not None and self.media.playing:
                    self.media = replace(self.media, playing=False,
                                         position=self.media.position_at(time.monotonic()), sampled=time.monotonic())
                asyncio.run_coroutine_threadsafe(self._pause_all(mgr), loop)
            return
        if loop is None or session is None:
            return
        if name == "seek" and self.media is not None and arg is not None:
            # Respuesta inmediata en la interfaz; el reproductor confirmará en el siguiente sondeo.
            self.media = replace(self.media, position=float(arg), sampled=time.monotonic())
        elif name in ("toggle", "play", "pause") and self.media is not None:
            playing = {"toggle": not self.media.playing, "play": True, "pause": False}[name]
            self.media = replace(self.media, playing=playing,
                                 position=self.media.position_at(time.monotonic()), sampled=time.monotonic())
        asyncio.run_coroutine_threadsafe(self._do(session, name, arg), loop)

    async def _pause_all(self, mgr) -> None:
        for s in mgr.get_sessions():
            try:
                if int(s.get_playback_info().playback_status) == 4:  # 4 = reproduciendo
                    await s.try_pause_async()
            except Exception:
                pass

    async def _do(self, session, name: str, arg) -> None:
        try:
            if name == "toggle":
                await session.try_toggle_play_pause_async()
            elif name == "play":
                await session.try_play_async()
            elif name == "pause":
                await session.try_pause_async()
            elif name == "next":
                await session.try_skip_next_async()
            elif name == "prev":
                await session.try_skip_previous_async()
            elif name == "seek":
                await session.try_change_playback_position_async(int(float(arg) * 10_000_000))
            self._props = None  # releer título tras saltar de pista
        except Exception:
            pass
