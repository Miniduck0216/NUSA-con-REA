"""Sistema simulado para tests y capturas. Sin efectos al importar."""

from notch.battery import Battery


class FakeProbe:
    """Los tests cambian estos valores y llaman a _tick()."""

    def __init__(self) -> None:
        self.caps_on = False
        self.num_on = True
        self.lang = "es-EC"
        self.full = False
        self.bat = Battery(73, False)
        self.audio_val = (40, False, "Altavoces")
        self.bright = 80
        self.bright_seq = 0
        self.shell = []
        self.hidden = []
        self.startup = False
        self.startup_ok = True
        self.chimes = 0
        self.wifi_val = (True, "SOLCA-WIFI", 92)
        self.media_val = None
        self.commands: list = []
        self.bt: set[str] | None = set()
        self.muted_calls: list = []
        self.volume_sets = []
        self.battery_bt = {}

    def caps(self):
        return self.caps_on

    def numlock(self):
        return self.num_on

    def language(self):
        return self.lang

    def fullscreen(self):
        return self.full

    def battery(self):
        return self.bat

    def chime(self):
        self.chimes += 1

    def set_startup(self, enabled):
        if self.startup_ok:
            self.startup = enabled
        return self.startup_ok

    def get_startup(self):
        return self.startup

    def audio(self):
        return self.audio_val

    def set_mute(self, muted):
        self.muted_calls.append(muted)
        self.audio_val = (self.audio_val[0], muted, self.audio_val[2])
        return True

    def brightness(self):
        return self.bright

    def set_brightness_event(self, value):
        self.bright = value
        self.bright_seq += 1

    def brightness_event(self):
        return self.bright_seq, self.bright

    def shell_windows(self):
        return list(self.shell)

    def hide_window(self, hwnd):
        self.hidden.append(hwnd)
        self.shell = [(h, e, c, False if h == hwnd else v, r) for h, e, c, v, r in self.shell]
        return True

    def wifi_async(self, callback):
        callback(self.wifi_val)

    def media(self):
        return self.media_val

    def media_command(self, name, arg=None):
        self.commands.append((name, arg))

    def bluetooth(self):
        return self.bt

    notif_access = "no-package"
    win_notifs = None

    def windows_notifications(self):
        return self.notif_access, self.win_notifs

    under = "Chrome_WidgetWin_1"  # clase de la ventana detrás del notch ("Progman" = escritorio)

    def classes_under(self, points, own_hwnd):
        return [self.under] * len(points)

    volume_sets: list = []
    battery_bt: dict = {}

    def set_volume(self, level):
        self.audio_val = (level, self.audio_val[1], self.audio_val[2])
        self.volume_sets.append(level)
        return True

    def bt_battery(self, name):
        return self.battery_bt.get(name)

    asus_visible = None  # rect si el aviso de ASUS "aparece" en el próximo tick

    def hide_asus_osd(self, now):
        rect, self.asus_visible = self.asus_visible, None
        return rect
