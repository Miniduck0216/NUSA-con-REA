from datetime import date, datetime, timedelta

from notch.battery import Battery
from notch.hud import (
    ChangeDetector,
    battery_popup,
    bluetooth_changes,
    bluetooth_popup,
    caps_hud,
    ring_value,
    volume_hud,
    wifi_popup,
)
from notch.prayer import PrayerReminder, city_by_name, next_prayer, prayer_times
from notch.settings import Settings
from notch.system import is_fullscreen_state, parse_netsh_wlan


# ---------------------------------------------------------------- ajustes

def test_settings_round_trip(tmp_path):
    s = Settings(ring_mode="todo", pomo_focus=40)
    s.save(tmp_path / "s.json")
    loaded = Settings.load(tmp_path / "s.json")
    assert (loaded.ring_mode, loaded.pomo_focus) == ("todo", 40)


def test_settings_clamp_and_unknown_keys(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"ring_mode": "nope", "pomo_focus": 999, "zzz": 1, "glass_tint": -5,'
                 ' "active_from": 600, "active_until": 500, "prayer_shift": {"Subuh": 99}}')
    s = Settings.load(p)
    assert s.ring_mode == "auto" and s.pomo_focus == 120 and s.glass_tint == 0
    assert s.active_until == 630
    assert s.prayer_shift["Subuh"] == 30 and s.prayer_shift["Isya"] == 0


def test_settings_wrong_types_and_corrupt_file(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"mascot": "yes", "pomo_focus": "10"}')
    s = Settings.load(p)
    assert s.mascot is True and s.pomo_focus == 25
    p.write_text("{no es json")
    assert Settings.load(p) == Settings()


def test_scale():
    assert Settings(size="auto").scale() == 1.0
    assert Settings(size="130").scale() == 1.3


# ---------------------------------------------------------------- HUD

def test_change_detector_ignores_first_and_none():
    d = ChangeDetector()
    assert d.update(False) is None
    assert d.update(None) is None
    assert d.update(False) is None
    assert d.update(True) == (False, True)


def test_hud_texts():
    assert caps_hud(False).value == "Desactivado"
    assert caps_hud(True).icon == "caps"
    assert volume_hud(30, True).value == "Silencio"
    assert volume_hud(30, False).level == 0.3
    off = wifi_popup(False, "SOLCA-WIFI", None)
    assert (off.label, off.sub, off.card) == ("SOLCA-WIFI", "Desconectado", True)
    on = wifi_popup(True, "SOLCA-WIFI", 92)
    assert (on.right, on.level) == ("bars", 0.92)
    assert wifi_popup(True, None, None).right == "icon:wifi"


def test_bluetooth_popups_and_changes():
    assert bluetooth_popup("Minipods", True).right == "icon:headphones"
    assert bluetooth_popup("Teclado MX", True).right == "icon:bluetooth"
    assert bluetooth_popup("Minipods", False).right == "icon-dim:headphones"
    assert bluetooth_changes({"A", "B"}, {"B", "C"}) == [("A", False), ("C", True)]
    assert bluetooth_changes({"A"}, {"A"}) == []


def test_parse_netsh_spanish_and_english():
    es = "    Estado                  : conectado\n    SSID                   : SOLCA-WIFI\n" \
         "    AP BSSID               : 5e:d6\n    Señal                           : 92% \n"
    assert parse_netsh_wlan(es) == (True, "SOLCA-WIFI", 92)
    en = "    State : connected\n    SSID : Home\n    BSSID : aa\n    Signal : 40%\n"
    assert parse_netsh_wlan(en) == (True, "Home", 40)
    assert parse_netsh_wlan("    State : disconnected\n") == (False, None, None)


def test_battery_popups():
    assert battery_popup(None, Battery(50, False)) is None
    assert battery_popup(Battery(50, False), Battery(50, True)).label == "Cargando"
    unplug = battery_popup(Battery(58, True), Battery(58, False))
    assert (unplug.label, unplug.sub, unplug.value) == ("Cargador desconectado", "Queda 58 %", "58%")
    assert battery_popup(Battery(21, False), Battery(20, False)).label == "Batería baja"
    assert battery_popup(Battery(15, False), Battery(14, False)) is None
    assert battery_popup(Battery(11, False), Battery(10, False)).label == "Batería baja"


def test_ring_modes():
    bat = Battery(73, False)
    assert ring_value("off", bat, 0.5, (1, 2)) is None
    assert ring_value("auto", None, 0.5, (1, 2)) is None
    assert ring_value("auto", bat, 0.5, (1, 2))[0] == 0.73
    assert ring_value("water", bat, 0.5, (1, 2))[0] == 0.5
    assert ring_value("todo", bat, 0.5, (1, 4))[0] == 0.25
    assert ring_value("todo", bat, 0.5, (0, 0))[0] == 0.0


def test_fullscreen_states():
    assert [is_fullscreen_state(s) for s in range(1, 6)] == [False, True, True, True, False]


# ---------------------------------------------------------------- oración

def test_jakarta_times_close_to_published():
    # Referencia aproximada Kemenag para Jakarta, 4 nov 2026 (±4 min por ihtiyat y redondeo).
    t = prayer_times(city_by_name("Jakarta"), date(2026, 11, 4))
    expected = {"Subuh": (4, 3), "Dzuhur": (11, 38), "Ashar": (14, 56), "Maghrib": (17, 49), "Isya": (19, 1)}
    for name, (h, m) in expected.items():
        diff = abs((t[name].hour * 60 + t[name].minute) - (h * 60 + m))
        assert diff <= 4, (name, t[name])


def test_prayer_order_and_shift():
    t = prayer_times(city_by_name("Quito"), date(2026, 6, 1), {"Isya": 5})
    order = [t[n] for n in ("Subuh", "Dzuhur", "Ashar", "Maghrib", "Isya")]
    assert order == sorted(order)
    base = prayer_times(city_by_name("Quito"), date(2026, 6, 1))
    assert (t["Isya"] - base["Isya"]).seconds == 300


def test_next_prayer_and_reminder_once():
    t = prayer_times(city_by_name("Jakarta"), date(2026, 11, 4))
    noon = datetime(2026, 11, 4, 12, 0)
    assert next_prayer(t, noon)[0] == "Ashar"
    r = PrayerReminder()
    at = t["Ashar"]
    assert r.check(t, at, True, False) == [("Ashar", "now")]
    assert r.check(t, at, True, False) == []
    soon = t["Maghrib"] - timedelta(minutes=5)
    assert r.check(t, soon, False, True) == [("Maghrib", "soon")]


def test_unknown_city_falls_back():
    assert city_by_name("Atlantis").name == "Jakarta"
