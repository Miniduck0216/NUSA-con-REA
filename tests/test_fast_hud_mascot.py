"""Gancho de teclado (Bloq Mayús y volumen), Bluetooth con batería, letras suaves, mascota y saludo."""

import time

from conftest import settle

from notch.idle import SACCADE_EVERY_S, eyes_at, look_at
from notch.keyhook import VK_CAPITAL, VK_VOLUME_DOWN, VK_VOLUME_MUTE, VK_VOLUME_UP, classify
from notch.media import MediaState


# ---------------------------------------------------------------- gancho de teclado

def test_classify_keys():
    assert classify(VK_CAPITAL, True, False, True) == ("caps", False)  # Bloq Mayús nunca se traga
    assert classify(VK_CAPITAL, False, False, True) == (None, False)
    assert classify(VK_VOLUME_UP, True, False, True) == ("up", True)  # el notch atiende el volumen
    assert classify(VK_VOLUME_UP, False, False, True) == (None, True)  # y se traga también al soltar
    assert classify(VK_VOLUME_DOWN, True, False, False) == (None, False)  # apagado: pasa a Windows
    assert classify(VK_VOLUME_MUTE, True, True, True) == (None, False)  # inyectadas: no se tocan
    assert classify(0x41, True, False, True) == (None, False)  # cualquier otra tecla: intacta


def test_rapid_caps_toggles_never_get_stuck(win):
    win._caps_state = False
    for i in range(9):  # pulsaciones muy seguidas
        win._on_key_event("caps")
        win._drain_keys()
        kind, hud = win.pill_kind()
        assert kind == "hud" and hud.value == ("Activado" if i % 2 == 0 else "Desactivado")
    assert win._caps_state is True


def test_volume_keys_change_volume_and_show_hud_instantly(win, probe):
    probe.audio_val = (40, False, "Altavoces")
    for ev in ("up", "up", "down", "up"):
        win._on_key_event(ev)
    win._drain_keys()
    assert probe.volume_sets == [42, 44, 42, 44]
    kind, hud = win.pill_kind()
    assert kind == "hud" and hud.value == "44%"


def test_volume_key_unmutes_and_mute_key_toggles(win, probe):
    probe.audio_val = (30, True, "Altavoces")
    win._on_key_event("up")
    win._drain_keys()
    assert probe.audio_val == (32, False, "Altavoces")
    win._on_key_event("mute")
    win._drain_keys()
    assert probe.audio_val[1] is True and win.pill_kind()[1].value == "Silencio"


# ---------------------------------------------------------------- batería y Bluetooth al instante

def test_charger_card_within_half_second(win, probe):
    from notch.battery import Battery

    probe.bat = Battery(58, True)
    win._last_poll["battery"] = time.monotonic() - 0.6  # pasó más de 0,5 s desde la última lectura
    win._tick()
    assert win.pill_kind()[0] == "card"


def test_bluetooth_card_shows_battery_when_known(win, probe):
    probe.battery_bt = {"AirBuds Pro": 70}
    probe.bt = {"AirBuds Pro"}
    win._last_poll.clear()
    settle(win)
    hud = win.pill_kind()[1]
    assert (hud.label, hud.sub, hud.level) == ("AirBuds Pro", "Conectado · 70%", 0.7)
    win.grab()


def test_bluetooth_battery_arriving_later_updates_card(win, probe):
    probe.bt = {"AirBuds Pro"}
    win._last_poll.clear()
    settle(win)
    assert win.pill_kind()[1].level is None
    probe.battery_bt = {"AirBuds Pro": 55}
    win._last_poll.clear()
    win._tick()
    assert win.pill_kind()[1].sub == "Conectado · 55%"


# ---------------------------------------------------------------- letras suaves

def test_media_position_is_smooth_but_follows_seeks(win):
    t0 = 1000.0
    m = MediaState("t", "a", "al", "app", True, 10.0, 200.0, t0)
    assert win.media_position(m, t0) == 10.0
    # el reproductor publica una muestra 0,3 s adelantada: la posición no salta
    m2 = MediaState("t", "a", "al", "app", True, 11.3, 200.0, t0 + 1.0)
    p = win.media_position(m2, t0 + 1.0)
    assert 11.0 <= p < 11.3
    # salto real (buscar): se pone al día de golpe
    m3 = MediaState("t", "a", "al", "app", True, 80.0, 200.0, t0 + 1.1)
    assert win.media_position(m3, t0 + 1.1) == 80.0


# ---------------------------------------------------------------- mascota

def test_eyes_look_far_and_jump_quickly():
    xs = [look_at(i * 0.05)[0] for i in range(600)]
    assert max(xs) - min(xs) > 1.2  # miran de lado a lado, no casi quietos
    seg_start = 5 * SACCADE_EVERY_S
    a = look_at(seg_start + 0.01)[0]
    b = look_at(seg_start + 0.2)[0]
    c = look_at(seg_start + 1.0)[0]
    assert abs(b - c) < 0.1  # tras el salto se quedan mirando ahí (con leve temblor)
    assert eyes_at(0.05).openness < 1  # siguen parpadeando


def test_wave_when_returning_from_idle(make_win):
    idle = {"s": 300.0}
    w = make_win(idle_s=0)
    w._idle_fn = lambda: idle["s"]
    settle(w)
    assert w.pill_kind()[0] == "eyes"
    idle["s"] = 0.0
    w._tick()
    assert w.pill_kind()[0] == "wave"  # te saluda con la mano
    for dt in (0.1, 0.6, 1.5):
        w._wave_until = time.monotonic() + (2.0 - dt)
        w.grab()
    w._wave_until = time.monotonic() - 0.01
    w._tick()
    assert w.pill_kind()[0] == "status"


def test_glow_is_a_single_layer_cached(make_win):
    w = make_win(idle_s=300)
    w.grab()
    first = w._glow_cache
    w.grab()
    assert first is not None and w._glow_cache is first


# ---------------------------------------------------------------- Bloq Num y brillo

def test_numlock_by_hook_and_settings(win):
    from notch.keyhook import VK_NUMLOCK

    assert classify(VK_NUMLOCK, True, False, True) == ("num", False)  # nunca se traga
    win._num_state = True
    win._on_key_event("num")
    win._drain_keys()
    kind, hud = win.pill_kind()
    assert kind == "hud" and (hud.label, hud.value, hud.icon) == ("Bloq Num", "Desactivado", "numpad")
    win._set_setting("hud_numlock", False)
    win._overlay = None
    win._on_key_event("num")
    win._drain_keys()
    assert win.pill_kind()[0] != "hud"


def test_brightness_hud_on_every_windows_event(win, probe):
    for level in (60, 70, 70):  # el tercer aviso repite valor: también se muestra
        probe.set_brightness_event(level)
        win._tick()
        kind, hud = win.pill_kind()
        assert kind == "hud" and hud.label == "Brillo" and hud.value == f"{level}%"


def test_should_hide_rules():
    from notch.osdhook import should_hide

    scr = (1920, 1080)
    # aviso de ASUS: siempre (si está activado)
    assert should_hide("asusosd.exe", "CNewOsd", (822, 663, 275, 276), scr, None, True, True) == "asus"
    assert should_hide("asusosd.exe", "CNewOsd", (822, 663, 275, 276), scr, None, False, True) is None
    # Windows: ventanita del shell justo tras un cambio de brillo
    assert should_hide("shellhost.exe", "Windows.UI.Core.CoreWindow", (800, 950, 300, 80), scr, 0.1, True, True) == "windows"
    # capa transparente a pantalla completa donde Windows 11 dibuja el aviso
    assert should_hide("explorer.exe", "XamlExplorerHostIslandWindow", (0, 0, 1920, 1080), scr, 0.2, True, True) == "windows"
    # sin cambio de brillo reciente, el shell no se toca (menú Inicio, configuración rápida…)
    assert should_hide("shellhost.exe", "Windows.UI.Core.CoreWindow", (800, 950, 300, 80), scr, 2.0, True, True) is None
    assert should_hide("shellhost.exe", "Windows.UI.Core.CoreWindow", (800, 950, 300, 80), scr, None, True, True) is None
    # ventanas grandes del shell nunca (configuración rápida, centro de notificaciones)
    assert should_hide("shellhost.exe", "Windows.UI.Core.CoreWindow", (1500, 300, 400, 700), scr, 0.1, True, True) is None
    # otras apps nunca
    assert should_hide("chrome.exe", "Chrome_WidgetWin_1", (800, 950, 300, 80), scr, 0.1, True, True) is None


def test_asus_osd_hidden_when_it_appears(win, probe):
    win._on_window_shown(501, "asusosd.exe", "CNewOsd", (300, 300, 120, 120), time.monotonic())
    assert probe.hidden == [501]


def test_windows_osd_shown_just_before_brightness_event_is_still_hidden(win, probe):
    from notch.osdhook import ShowWatcher

    w = ShowWatcher(lambda *a: None)  # sin instalar: solo su lista de ventanas recientes
    win._show_watcher = w
    t = time.monotonic()
    w.recent.append((t - 0.05, 601, "shellhost.exe", "Windows.UI.Core.CoreWindow", (300, 500, 200, 60)))
    w.recent.append((t - 3.0, 602, "shellhost.exe", "Windows.UI.Core.CoreWindow", (300, 500, 200, 60)))  # antiguo
    probe.set_brightness_event(55)
    win._tick()
    assert probe.hidden == [601]


def test_osd_hiding_can_be_turned_off(win, probe):
    win._set_setting("hide_windows_osd", False)
    win._set_setting("hide_asus_osd", False)
    probe.set_brightness_event(40)
    win._tick()
    win._on_window_shown(701, "shellhost.exe", "Windows.UI.Core.CoreWindow", (300, 500, 200, 60), time.monotonic())
    win._on_window_shown(702, "asusosd.exe", "CNewOsd", (300, 300, 120, 120), time.monotonic())
    assert probe.hidden == []


def test_asus_osd_guard_runs_every_frame(win, probe, tmp_path):
    probe.asus_visible = (822, 663, 275, 276)
    win._tick()
    assert "fuera-de-pantalla asusosd.exe CNewOsd" in (tmp_path / "osd_diag.txt").read_text(encoding="utf-8")
    win._set_setting("hide_asus_osd", False)
    probe.asus_visible = (1, 1, 1, 1)
    win._tick()
    assert probe.asus_visible == (1, 1, 1, 1)  # apagado: no se toca
