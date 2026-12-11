"""Lectores del sistema Windows. Cada función devuelve None si no puede leer, nunca lanza.

Aislado aquí para que el resto del código se pruebe sin Win32.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

IS_WIN = sys.platform == "win32"

# SHQueryUserNotificationState: 2 = app a pantalla completa, 3 = Direct3D a pantalla completa,
# 4 = modo presentación.
_FULLSCREEN_STATES = {2, 3, 4}
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "MiNotch"


def is_fullscreen_state(state: int) -> bool:
    return state in _FULLSCREEN_STATES


def fullscreen_busy() -> bool | None:
    if not IS_WIN:
        return None
    import ctypes

    state = ctypes.c_int(0)
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return None
    return is_fullscreen_state(state.value)


def caps_lock_on() -> bool | None:
    if not IS_WIN:
        return None
    import ctypes

    return bool(ctypes.windll.user32.GetKeyState(0x14) & 1)


def num_lock_on() -> bool | None:
    if not IS_WIN:
        return None
    import ctypes

    return bool(ctypes.windll.user32.GetKeyState(0x90) & 1)


def input_language() -> str | None:
    """Idioma de teclado de la ventana en primer plano, p. ej. 'es-ES'."""
    if not IS_WIN:
        return None
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetKeyboardLayout.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    tid = user32.GetWindowThreadProcessId(hwnd, None)
    hkl = user32.GetKeyboardLayout(tid) or 0
    langid = hkl & 0xFFFF
    if not langid:
        return None
    buf = ctypes.create_unicode_buffer(85)
    if not ctypes.windll.kernel32.LCIDToLocaleName(langid, buf, 85, 0):
        return None
    return buf.value


# ---------------------------------------------------------------- qué hay debajo del notch

# Clases de ventana que son "escritorio": fondo, iconos del escritorio y barra de tareas.
DESKTOP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "SHELLDLL_DefView"}


def is_desktop_class(name: str | None) -> bool:
    return name is None or name in DESKTOP_CLASSES


def window_classes_at(points: list[tuple[int, int]], own_hwnd: int) -> list[str | None]:
    """Clase de la ventana principal bajo cada punto (píxeles físicos). '__self__' si es la nuestra.

    WindowFromPoint ignora ventanas que dejan pasar el ratón (como el notch cerrado), así que ve lo
    que realmente hay detrás.
    """
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes

    u = ctypes.windll.user32
    u.WindowFromPoint.restype = wintypes.HWND
    u.GetAncestor.restype = wintypes.HWND
    out: list[str | None] = []
    for x, y in points:
        h = u.WindowFromPoint(wintypes.POINT(int(x), int(y)))
        root = u.GetAncestor(h, 2) if h else None  # GA_ROOT
        if not root:
            out.append(None)
            continue
        if int(root) == int(own_hwnd):
            out.append("__self__")
            continue
        buf = ctypes.create_unicode_buffer(256)
        u.GetClassNameW(root, buf, 256)
        out.append(buf.value)
    return out


def area_covered(classes: list[str | None]) -> bool | None:
    """True si alguna ventana de una app está debajo del notch; False si solo hay escritorio.
    None si no se puede saber (todo es nuestra propia ventana)."""
    others = [c for c in classes if c != "__self__"]
    if not others:
        return None
    return any(not is_desktop_class(c) for c in others)


# ---------------------------------------------------------------- Wi-Fi

def parse_netsh_wlan(text: str) -> tuple[bool, str | None, int | None]:
    """(conectado, SSID, señal %) desde `netsh wlan show interfaces`, en español o inglés."""
    connected = False
    ssid = signal = None
    for raw in text.splitlines():
        if ":" not in raw:
            continue
        key, _, val = raw.partition(":")
        key, val = key.strip().lower(), val.strip()
        if key in ("estado", "state"):
            connected = val.lower() in ("conectado", "connected")
        elif key == "ssid":
            ssid = val or None
        elif key in ("señal", "signal", "senal"):
            digits = "".join(ch for ch in val if ch.isdigit())
            signal = int(digits) if digits else None
    if not connected:
        return False, ssid, None
    return True, ssid, signal


def wifi_info() -> tuple[bool, str | None, int | None] | None:
    """Lee el Wi-Fi actual. Tarda ~100 ms: llamar fuera del hilo de la interfaz."""
    if not IS_WIN:
        return None
    import subprocess

    try:
        out = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=5,
            creationflags=0x08000000,  # CREATE_NO_WINDOW: sin parpadeo de consola
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for enc in ("utf-8", "cp850", "mbcs"):
        try:
            return parse_netsh_wlan(out.decode(enc))
        except (UnicodeDecodeError, LookupError):
            continue
    return None


# ---------------------------------------------------------------- inicio con Windows

APP_ID = "MiNotch"  # Id de <Application> en AppxManifest.xml


def startup_command() -> str:
    """Comando que arranca la app sin consola.

    Si corre como paquete, se arranca por su entrada de paquete (shell:AppsFolder) para conservar
    la identidad y con ella la lectura de avisos; si no, pythonw del venv + main.py.
    """
    from .winnotif import package_family_name, package_full_name

    full = package_full_name()
    if full:
        return f'explorer.exe "shell:AppsFolder\\{package_family_name(full)}!{APP_ID}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{pythonw if pythonw.exists() else exe}" "{main}"'


def get_start_with_windows() -> bool:
    if not IS_WIN:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return True
    except OSError:
        return False


def set_start_with_windows(enabled: bool, command: str | None = None) -> bool:
    """Crea o borra el valor en HKCU\\...\\Run (solo para tu usuario). Devuelve True si lo logró."""
    if not IS_WIN:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, command or startup_command())
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- sonido

def chime() -> None:
    if IS_WIN:
        import winsound

        winsound.MessageBeep(winsound.MB_OK)


# ---------------------------------------------------------------- volumen y dispositivo de audio

class AudioReader:
    """Volumen del dispositivo de salida por defecto (Core Audio vía pycaw).

    Cada 0,5 s mira solo el id del dispositivo por defecto (~2 ms) para notar cambios (p. ej. auriculares
    Bluetooth). El dispositivo completo (nombre y control de volumen, ~100 ms) solo se vuelve a pedir
    cuando ese id cambia; antes se pedía cada 2 s y era lo que más CPU gastaba en reposo.
    """

    def __init__(self) -> None:
        self._endpoint = None
        self._name: str | None = None
        self._fetched_at = 0.0
        self._enum = None
        self._dev_id: str | None = None

    def _default_id(self) -> str | None:
        from pycaw.pycaw import AudioUtilities

        if self._enum is None:
            self._enum = AudioUtilities.GetDeviceEnumerator()
        return self._enum.GetDefaultAudioEndpoint(0, 1).GetId()  # eRender, eMultimedia

    def _refresh(self) -> None:
        from pycaw.pycaw import AudioUtilities

        dev = AudioUtilities.GetSpeakers()
        self._endpoint = dev.EndpointVolume
        self._name = getattr(dev, "FriendlyName", None)
        self._fetched_at = time.monotonic()
        try:
            self._dev_id = self._default_id()
        except Exception:
            self._dev_id = None

    def read(self) -> tuple[int, bool, str | None] | None:
        """(nivel 0..100, silenciado, nombre del dispositivo) o None."""
        if not IS_WIN:
            return None
        try:
            if self._endpoint is None:
                self._refresh()
            elif time.monotonic() - self._fetched_at > 0.5:  # pronto: al quitar auriculares hay que pausar
                self._fetched_at = time.monotonic()
                if self._default_id() != self._dev_id:  # cambió el dispositivo de salida
                    self._refresh()
            level = round(self._endpoint.GetMasterVolumeLevelScalar() * 100)
            return level, bool(self._endpoint.GetMute()), self._name
        except Exception:  # dispositivo desconectado, COM no disponible, etc.
            self._endpoint = None
            return None

    def set_level(self, level: int) -> bool:
        """Fija el volumen (0..100) del dispositivo de salida por defecto."""
        try:
            if self._endpoint is None:
                self._refresh()
            self._endpoint.SetMasterVolumeLevelScalar(max(0, min(100, level)) / 100, None)
            return True
        except Exception:
            self._endpoint = None
            return False

    def set_mute(self, muted: bool) -> bool:
        try:
            if self._endpoint is None:
                self._refresh()
            self._endpoint.SetMute(int(muted), None)
            return True
        except Exception:
            self._endpoint = None
            return False


class BrightnessWatcher:
    """Brillo por EVENTOS de Windows (WMI WmiMonitorBrightnessEvent), en un hilo propio.

    Antes se consultaba cada 0,15 s: el HUD iba por detrás de la tecla y, manteniéndola pulsada,
    se saltaba pasos y parecía trabarse. Ahora Windows avisa de cada cambio en cuanto ocurre.
    `value` = último brillo; `seq` sube en cada cambio (aunque se repita el valor).
    Si la suscripción falla, vuelve al sondeo.
    """

    def __init__(self, every: float = 0.15) -> None:
        import threading

        self.value: int | None = None
        self.seq = 0
        self.changed_at = 0.0
        self.mode = "starting"  # "events" | "polling" | "unavailable"
        self._every = every
        self._thread = threading.Thread(target=self._run, name="brightness", daemon=True)
        self._thread.start()

    def _set(self, v: int | None) -> None:
        import time as _t

        if v is None:
            return
        self.value = int(v)
        self.seq += 1
        self.changed_at = _t.monotonic()

    def _run(self) -> None:
        import time as _t

        if not IS_WIN:
            self.mode = "unavailable"
            return
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()  # COM en este hilo
        except Exception:
            self.mode = "unavailable"
            return
        reader = BrightnessReader()
        first = reader.read()
        if first is None:
            self.mode = "unavailable"  # la pantalla no expone brillo
            return
        self.value = first
        try:
            loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator", dynamic=True)
            svc = loc.ConnectServer(".", "root\\wmi")
            events = svc.ExecNotificationQuery("SELECT * FROM WmiMonitorBrightnessEvent")
            self.mode = "events"
            while True:
                try:
                    ev = events.NextEvent(1000)  # espera hasta 1 s; vuelve al momento si hay cambio
                except Exception:
                    continue  # tiempo agotado sin cambios
                try:
                    self._set(ev.Properties_("Brightness").Value)
                except Exception:
                    pass
        except Exception:
            self.mode = "polling"
            last = self.value
            while True:
                v = reader.read()
                if v is not None and v != last:
                    last = v
                    self._set(v)
                _t.sleep(self._every)


# ---------------------------------------------------------------- aviso de brillo/volumen de Windows

SHELL_FLYOUT_EXES = {"shellhost.exe", "explorer.exe", "shellexperiencehost.exe"}
SHELL_FLYOUT_CLASSES = {"Windows.UI.Core.CoreWindow", "XamlExplorerHostIslandWindow", "NativeHWNDHost"}


def is_osd_candidate(exe: str, cls: str, visible: bool, w: int, h: int, screen_w: int, screen_h: int) -> bool:
    """¿Puede ser el aviso (OSD) de Windows? Ventana del shell, visible y pequeña (no el menú Inicio,
    ni el centro de notificaciones, ni la configuración rápida, que son mucho más grandes)."""
    return (
        visible and exe in SHELL_FLYOUT_EXES and cls in SHELL_FLYOUT_CLASSES
        and 20 <= w <= screen_w * 0.35 and 20 <= h <= screen_h * 0.2
    )


def shell_windows() -> list[tuple[int, str, str, bool, tuple[int, int, int, int]]]:
    """(hwnd, exe, clase, visible, rect) de las ventanas de primer nivel de los procesos del shell."""
    if not IS_WIN:
        return []
    import ctypes
    from ctypes import wintypes

    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    exes: dict[int, str] = {}
    out = []

    def exe_of(pid: int) -> str:
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return "?"
        buf = ctypes.create_unicode_buffer(260)
        n = wintypes.DWORD(260)
        ok = k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
        k.CloseHandle(h)
        return buf.value.rsplit("\\", 1)[-1].lower() if ok else "?"

    cb_t = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _l):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = exes.get(pid.value) or exes.setdefault(pid.value, exe_of(pid.value))
        if exe in SHELL_FLYOUT_EXES:
            c = ctypes.create_unicode_buffer(128)
            u.GetClassNameW(hwnd, c, 128)
            r = wintypes.RECT()
            u.GetWindowRect(hwnd, ctypes.byref(r))
            out.append((int(hwnd), exe, c.value, bool(u.IsWindowVisible(hwnd)),
                        (r.left, r.top, r.right - r.left, r.bottom - r.top)))
        return True

    u.EnumWindows(cb_t(cb), 0)
    return out


class AsusOsdGuard:
    """Saca de la pantalla el aviso de ASUS (ventana `CNewOsd` de AsusOSD.exe).

    Ocultarlo no sirve: el registro mostró que AsusOSD lo vuelve a mostrar decenas de veces por
    segundo mientras dura su animación, y se veía igual. En cambio la ventana siempre está en la misma
    posición: se mueve a (-32000, -32000) y, aunque AsusOSD la muestre, se dibuja fuera de la vista.
    Cada frame se comprueba (microsegundos) por si AsusOSD la recoloca.
    """

    OFF = -32000

    def __init__(self) -> None:
        self._hwnd = 0
        self._found_at = -1e9
        self.blocked = False  # True si Windows no deja moverla (AsusOSD con más privilegios)

    def check(self, now: float) -> tuple[int, int, int, int] | None:
        """Si el aviso estaba dentro de la pantalla, lo saca y devuelve dónde estaba; si no, None."""
        if not IS_WIN:
            return None
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        if not self._hwnd or now - self._found_at > 5.0:
            u.FindWindowW.restype = wintypes.HWND
            self._hwnd = int(u.FindWindowW("CNewOsd", None) or 0)
            self._found_at = now
        if not self._hwnd or self.blocked:
            return None
        r = wintypes.RECT()
        if not u.GetWindowRect(self._hwnd, ctypes.byref(r)) or r.left <= self.OFF + 100:
            return None
        u.SetWindowPos(self._hwnd, None, self.OFF, self.OFF, 0, 0,
                       0x0001 | 0x0004 | 0x0010)  # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
        after = wintypes.RECT()
        u.GetWindowRect(self._hwnd, ctypes.byref(after))
        if after.left == r.left and after.top == r.top:
            # AsusOSD corre como administrador y Windows (UIPI) no deja que un programa normal mueva
            # sus ventanas. No se reintenta: lo hace el ayudante tools\asus_osd_guard.ps1 con permisos.
            self.blocked = True
            return None
        return (r.left, r.top, r.right - r.left, r.bottom - r.top)


def force_foreground(hwnd: int) -> bool:
    """Pone la ventana delante y con el teclado. Windows solo lo deja a quien recibió la última entrada:
    tras un atajo suele bastar SetForegroundWindow; si no, se une un momento la entrada de nuestro hilo a
    la de la ventana activa (AttachThreadInput), que es lo que permite cambiar el foco."""
    if not IS_WIN:
        return False
    import ctypes

    user32 = ctypes.windll.user32
    try:
        fg = user32.GetForegroundWindow()
        if fg == hwnd:
            return True
        me = ctypes.windll.kernel32.GetCurrentThreadId()
        other = user32.GetWindowThreadProcessId(fg, None) if fg else 0
        attached = bool(other and other != me and user32.AttachThreadInput(me, other, True))
        try:
            user32.BringWindowToTop(hwnd)
            ok = bool(user32.SetForegroundWindow(hwnd))
        finally:
            if attached:
                user32.AttachThreadInput(me, other, False)
        return ok
    except (OSError, AttributeError):
        return False


def hide_window(hwnd: int) -> bool:
    if not IS_WIN:
        return False
    import ctypes

    return bool(ctypes.windll.user32.ShowWindow(hwnd, 0))  # SW_HIDE


class BrightnessReader:
    """Brillo de la pantalla interna vía WMI (root\\wmi WmiMonitorBrightness).

    Monitores externos no lo exponen: devuelve None.
    """

    def __init__(self) -> None:
        self._svc = None
        self._broken = False

    def read(self) -> int | None:
        if not IS_WIN or self._broken:
            return None
        try:
            if self._svc is None:
                import comtypes.client

                loc = comtypes.client.CreateObject("WbemScripting.SWbemLocator", dynamic=True)
                self._svc = loc.ConnectServer(".", "root\\wmi")
            res = self._svc.ExecQuery("SELECT CurrentBrightness FROM WmiMonitorBrightness")
            for item in res:
                return int(item.Properties_("CurrentBrightness").Value)
            return None
        except Exception:
            self._broken = True  # no hay soporte: no seguir intentando cada segundo
            return None
