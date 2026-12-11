"""Clima (MET Norway), página Widgets, orden/ocultar páginas, hora/fecha de la cabecera y etiquetas de Oración.

Nunca se toca la red: las peticiones van a un `fetch` falso que cuenta las llamadas.
"""

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import settle

from notch import weather as wx
from notch.battery import Battery, _parse_status, remaining_text
from notch.settings import PAGE_KEYS, Settings

FIXTURE = Path(__file__).parent / "fixtures" / "met_compact.json"
T0 = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)  # primer punto del fixture


def payload():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class FakeNet:
    """Servidor falso: responde 200 con el fixture o lo que se le diga, y apunta cada petición."""

    def __init__(self, status=200, body=None, headers=None):
        self.calls: list[tuple[str, dict]] = []
        self.status = status
        self.body = FIXTURE.read_bytes() if body is None else body
        self.headers = headers if headers is not None else {
            "expires": "Thu, 19 Nov 2026 13:00:00 GMT", "last-modified": "Thu, 19 Nov 2026 11:58:12 GMT"}

    def __call__(self, url, headers):
        self.calls.append((url, dict(headers)))
        if self.status == 0:
            raise OSError("sin red")
        return self.status, dict(self.headers), self.body if self.status == 200 else b""


class Clock:
    def __init__(self, t=T0.timestamp()):
        self.t = t

    def __call__(self):
        return self.t


# ---------------------------------------------------------------- parseo

def test_parse_fixture_points_and_symbols():
    pts = wx.parse_forecast(payload())
    assert len(pts) == 52
    assert pts[0].time == T0 and pts[0].temp == pytest.approx(15 + 6 * __import__("math").sin(-2 / 24 * 6.283185), abs=0.1)
    assert pts[0].symbol == "partlycloudy_day"
    # Más adelante solo hay bloques de 6 h: el símbolo sale de next_6_hours.
    assert pts[-1].symbol == "cloudy" and pts[-1].time - pts[-2].time == timedelta(hours=6)


def test_parse_is_tolerant_to_garbage():
    assert wx.parse_forecast(None) == []
    assert wx.parse_forecast({"properties": {"timeseries": [{"time": "nope"}, {"data": {}}]}}) == []


@pytest.mark.parametrize("symbol,cond", [
    ("clearsky_day", "clear"), ("clearsky_night", "clear-night"), ("clearsky_polartwilight", "clear-night"),
    ("fair_day", "partly"), ("partlycloudy_night", "partly-night"), ("cloudy", "cloudy"),
    ("lightrainshowers_day", "rain"), ("sleet", "rain"), ("heavysnow", "snow"), ("fog", "fog"),
    ("rainandthunder", "storm"), ("heavysnowshowersandthunder_day", "storm"), (None, "cloudy"),
])
def test_condition_mapping(symbol, cond):
    assert wx.condition(symbol) == cond


def test_forecast_current_range_and_hours():
    fc = wx.Forecast(-0.18, -78.47, tuple(wx.parse_forecast(payload())), 0)
    now = T0 + timedelta(hours=2, minutes=20)
    cur = fc.current(now)
    assert cur.time == T0 + timedelta(hours=2)
    hours = fc.hours(now, 4)
    assert [h.time for h in hours] == [T0 + timedelta(hours=i) for i in (3, 4, 5, 6)]
    hi, lo = fc.day_range(now)
    assert hi >= cur.temp >= lo
    assert fc.current(T0 + timedelta(days=10)) is None  # datos viejos: nada que mostrar


def test_url_rounds_coordinates_and_user_agent_is_generic():
    url = wx.build_url(-0.180653, -78.467838)
    assert url.endswith("?lat=-0.18&lon=-78.47")
    assert url.startswith("https://api.met.no/weatherapi/locationforecast/2.0/compact")
    assert wx.USER_AGENT == "mi-notch/1.0"  # sin nombres, correos ni URLs personales


def test_fmt_temp_has_no_negative_zero():
    assert wx.fmt_temp(-0.4) == "0°" and wx.fmt_temp(12.6) == "13°" and wx.fmt_temp(None) == "–"


# ---------------------------------------------------------------- caché y límites

def test_cache_round_trip_survives_restart(tmp_path):
    net, clock = FakeNet(), Clock()
    a = wx.WeatherService(tmp_path / "weather.json", fetch=net, locate=None, clock=clock)
    assert a.refresh(-0.18, -78.47, sync=True)
    assert a.forecast is not None and len(net.calls) == 1
    b = wx.WeatherService(tmp_path / "weather.json", fetch=None, locate=None, clock=clock)
    assert b.forecast is not None and (b.forecast.lat, b.forecast.lon) == (-0.18, -78.47)
    assert len(b.forecast.points) == len(a.forecast.points)


def test_at_most_one_request_every_30_minutes(tmp_path):
    net, clock = FakeNet(headers={}), Clock()  # sin Expires: manda el límite propio
    svc = wx.WeatherService(tmp_path / "weather.json", fetch=net, locate=None, clock=clock)
    assert svc.refresh(-0.18, -78.47, sync=True)
    for minutes in (1, 10, 29):
        clock.t = T0.timestamp() + minutes * 60
        assert not svc.refresh(-0.18, -78.47, sync=True)
    clock.t = T0.timestamp() + 30 * 60
    assert svc.refresh(-0.18, -78.47, sync=True)
    assert len(net.calls) == 2


def test_limit_also_holds_after_restart(tmp_path):
    net, clock = FakeNet(headers={}), Clock()
    wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock).refresh(1, 2, sync=True)
    clock.t += 5 * 60
    again = wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock)
    assert not again.refresh(1, 2, sync=True) and len(net.calls) == 1


def test_expires_header_is_respected(tmp_path):
    clock = Clock()
    expires = (T0 + timedelta(hours=2)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    net = FakeNet(headers={"expires": expires})
    svc = wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock)
    svc.refresh(1, 2, sync=True)
    clock.t += 45 * 60  # pasaron los 30 min, pero los datos siguen vigentes
    assert not svc.refresh(1, 2, sync=True)
    clock.t = (T0 + timedelta(hours=2)).timestamp()
    assert svc.refresh(1, 2, sync=True)


def test_if_modified_since_and_304_keep_cache(tmp_path):
    clock = Clock()
    net = FakeNet(headers={"last-modified": "Thu, 19 Nov 2026 11:58:12 GMT"})
    svc = wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock)
    svc.refresh(1, 2, sync=True)
    clock.t += 31 * 60
    net.status = 304
    assert svc.refresh(1, 2, sync=True)
    assert net.calls[-1][1]["If-Modified-Since"] == "Thu, 19 Nov 2026 11:58:12 GMT"
    assert svc.forecast is not None and svc.error is None


def test_offline_keeps_cache_and_reports(tmp_path):
    clock = Clock()
    net = FakeNet()
    svc = wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock)
    svc.refresh(1, 2, sync=True)
    clock.t += 3600
    net.status = 0  # sin red
    svc.refresh(1, 2, sync=True)
    assert svc.error == "offline" and svc.forecast is not None
    clock.t += 60  # tras un fallo tampoco se insiste antes de 30 min
    assert not svc.refresh(1, 2, sync=True)


def test_new_place_can_be_asked_soon_but_not_spammed(tmp_path):
    net, clock = FakeNet(), Clock()
    svc = wx.WeatherService(tmp_path / "w.json", fetch=net, locate=None, clock=clock)
    svc.refresh(1, 2, sync=True)
    clock.t += 10
    assert not svc.refresh(40.42, -3.70, sync=True)  # menos de 60 s entre peticiones
    clock.t += 60
    assert svc.refresh(40.42, -3.70, sync=True)


def test_no_fetch_means_no_network(tmp_path):
    svc = wx.WeatherService(tmp_path / "w.json", fetch=None, locate=None)
    assert not svc.refresh(1, 2, sync=True) and svc.forecast is None


def test_resolve_location_city_custom_and_auto(tmp_path):
    svc = wx.WeatherService(tmp_path / "w.json", fetch=None, locate=None)
    s = Settings(weather_city="Quito")
    assert wx.resolve_location(s, svc)[2] == "Quito"
    s = Settings(weather_city="custom", weather_lat=40.42, weather_lon=-3.7)
    assert wx.resolve_location(s, svc)[:2] == (40.42, -3.7)
    s = Settings(weather_city="auto")
    assert wx.resolve_location(s, svc) is None  # sin ubicación de Windows ni coordenadas
    svc._cache["geo"] = [1.23, 4.56, 0]
    assert wx.resolve_location(s, svc)[:2] == (1.23, 4.56)


def test_locate_runs_in_thread_and_rounds(tmp_path):
    svc = wx.WeatherService(tmp_path / "w.json", fetch=None, locate=lambda: (-0.180653, -78.467838))
    svc.locate_async()
    for _ in range(100):
        if svc.geo():
            break
        time.sleep(0.01)
    assert svc.geo() == (-0.18, -78.47)


# ---------------------------------------------------------------- color del cielo

def lum(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def test_sky_color_by_time_of_day():
    night, day = wx.sky_color(2, "clear"), wx.sky_color(13, "clear")
    dawn, dusk = wx.sky_color(6.0, "clear", 6.0, 18.0), wx.sky_color(18.0, "clear", 6.0, 18.0)
    assert night == pytest.approx(wx.SKY["night"]) and day == pytest.approx(wx.SKY["day"])
    assert dawn[0] > dawn[2]  # amanecer naranja: más rojo que azul
    assert dusk[0] > 150 and dusk[2] > 150  # atardecer rosa/violeta
    assert lum(night) < lum(day)


def test_sky_color_is_continuous_and_grays_when_cloudy():
    prev = wx.sky_color(0, "clear")
    for i in range(1, 24 * 60):
        cur = wx.sky_color(i / 60, "clear")
        assert max(abs(a - b) for a, b in zip(prev, cur)) < 12  # sin saltos minuto a minuto
        prev = cur
    clear, cloudy = wx.sky_color(13, "clear"), wx.sky_color(13, "cloudy")
    spread = lambda c: max(c) - min(c)  # noqa: E731
    assert spread(cloudy) < spread(clear)  # más gris


def test_sun_hours_quito_are_about_six_and_six():
    rise, set_ = wx.sun_hours(-0.18, -78.47, datetime(2026, 11, 19).date(), -5)
    assert 5.5 < rise < 6.3 and 17.6 < set_ < 18.5


# ---------------------------------------------------------------- batería

def test_battery_remaining_text():
    assert remaining_text(Battery(80, True)) == "Enchufado"
    assert remaining_text(Battery(80, False, 3 * 3600 + 25 * 60)) == "3,5 h restantes"
    assert remaining_text(Battery(15, False, 40 * 60)) == "40 min restantes"
    assert remaining_text(Battery(50, False)) == "Calculando…"
    assert _parse_status(0, 50, 7200).seconds_left == 7200
    assert _parse_status(0, 50, 0xFFFFFFFF).seconds_left is None
    assert Battery(50, False, 100) == Battery(50, False, 999)  # el tiempo no cuenta como cambio


# ---------------------------------------------------------------- ajustes de páginas

def test_new_settings_hide_today_and_prayer_and_show_widgets():
    s = Settings()
    assert s.page_order == PAGE_KEYS and s.hidden_pages == ["today", "prayer"]
    assert s.widgets_page and s.show_clock and s.show_date and s.weather_on


@pytest.mark.parametrize("prayer_page,today_page", [(False, False), (True, False), (True, True)])
def test_migration_from_old_settings_keeps_choice(tmp_path, prayer_page, today_page):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"prayer_page": prayer_page, "today_page": today_page, "ring_mode": "water"}))
    s = Settings.load(p)
    assert ("prayer" in s.hidden_pages) is (not prayer_page)
    assert ("today" in s.hidden_pages) is (not today_page)
    assert s.page_order == PAGE_KEYS and s.ring_mode == "water"


def test_page_order_is_cleaned_and_completed(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"page_order": ["todo", "zzz", "music", "todo", 3], "hidden_pages": ["water", "nope"]}))
    s = Settings.load(p)
    assert s.page_order[:2] == ["todo", "music"] and sorted(s.page_order) == sorted(PAGE_KEYS)
    assert s.hidden_pages == ["water"]
    assert s.today_page and s.prayer_page  # la lista manda: no están ocultas


def test_toggles_and_hidden_pages_stay_in_sync():
    s = Settings()
    s.prayer_page = True
    s.sync_pages("prayer_page")
    assert "prayer" not in s.hidden_pages
    s.set_page_visible("widgets", False)
    assert s.widgets_page is False and "widgets" in s.hidden_pages


def test_float_settings_accept_ints_from_json(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"weather_lat": 0, "weather_lon": -78, "weather_city": "custom"}))
    s = Settings.load(p)
    assert (s.weather_lat, s.weather_lon, s.weather_city) == (0.0, -78.0, "custom")


# ---------------------------------------------------------------- ventana

def open_page(w, key):
    from notch.state import Mode

    w.force_inside = True
    w.hover.mode = Mode.EXPANDED
    w._apply_mode(Mode.EXPANDED)
    assert w.go_key(key), f"{key} no está visible"
    settle(w)


def hit_ids(w):
    return {i for i, _ in w._hits}


def test_window_follows_page_order_and_hidden(win):
    win.settings.page_order = ["todo", "music"] + [k for k in PAGE_KEYS if k not in ("todo", "music")]
    win._on_setting("page_order")
    win.settings.set_page_visible("water", False)
    win._on_setting("hidden_pages")
    keys = [p.key for p in win.pages()]
    assert keys[:2] == ["todo", "music"] and "water" not in keys and "prayer" not in keys
    open_page(win, "music")
    # Los puntos de página son uno por página visible.
    assert len(win.pages()) == len(keys)


def test_hiding_every_page_leaves_music(win):
    for k in PAGE_KEYS:
        win.settings.set_page_visible(k, False)
    win._on_setting("hidden_pages")
    assert [p.key for p in win.pages()] == ["music"]


def test_hidden_shelf_does_not_break_drag(win):
    win.settings.set_page_visible("shelf", False)
    win._on_setting("hidden_pages")
    assert not win.go_key("shelf")


def test_reorder_keeps_current_page(win):
    open_page(win, "water")
    order = list(win.settings.page_order)
    order.remove("water")
    win.settings.page_order = ["water"] + order
    win._on_setting("page_order")
    assert win.page_key() == "water" and win.page == 0


def test_settings_window_page_list(win):
    from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton

    win.open_settings("Páginas")
    sw = win.settings_window
    sw.findChild(QPushButton, "page_down_music").click()
    QApplication.processEvents()
    assert win.settings.page_order[:2] == ["focus", "music"]
    sw.findChild(QCheckBox, "page_show_prayer").setChecked(True)
    assert win.settings.prayer_page and "prayer" in [p.key for p in win.pages()]
    assert sw.findChild(QCheckBox, "toggle_prayer_page").isChecked()  # el interruptor de Oración, a la par
    sw.findChild(QCheckBox, "toggle_widgets_page").setChecked(False)
    assert not sw.findChild(QCheckBox, "page_show_widgets").isChecked()
    assert "widgets" not in [p.key for p in win.pages()]
    sw.close()


def test_header_clock_and_date_switches(win):
    wall = datetime(2026, 11, 19, 19, 29)
    assert win.header_texts(wall) == ("jue 19 nov", "19:29")
    win._set_setting("show_clock", False)
    assert win.header_texts(wall) == ("jue 19 nov", "")
    win._set_setting("show_date", False)
    assert win.header_texts(wall) == ("", "")
    open_page(win, "music")  # se pinta sin hora ni fecha, sin errores
    win._set_setting("show_clock", True)
    assert win.header_texts(wall) == ("", "19:29")


# ---------------------------------------------------------------- página Widgets

@pytest.fixture
def wwin(make_win, tmp_path):
    net = FakeNet()
    shifted = payload()
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    for i, it in enumerate(shifted["properties"]["timeseries"]):
        it["time"] = (start + (datetime.fromisoformat(it["time"].replace("Z", "+00:00")) - T0)).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    net.body = json.dumps(shifted).encode()
    w = make_win()
    w.weather = wx.WeatherService(tmp_path / "weather.json", fetch=net, locate=None)
    w.settings.weather_city = "Quito"
    w.weather.refresh(*w.weather_place()[:2], sync=True)
    return w


def test_widgets_page_paints_cards(wwin, probe):
    probe.bat = Battery(82, True)
    wwin._last_poll.clear()  # que lea la batería nueva ya
    wwin.todo.add("Weekly sync", datetime.now() + timedelta(minutes=30))
    open_page(wwin, "widgets")
    assert {"wg-week", "wg-battery", "nav-prev", "nav-next"} <= hit_ids(wwin)
    assert "wg-weather" not in hit_ids(wwin)  # tercera tarjeta, fuera de la vista
    assert wwin.wg_battery.value == pytest.approx(0.82)


def test_widgets_carousel_arrows_then_pages(wwin):
    open_page(wwin, "widgets")
    r = wwin._hit_rect("nav-next")
    wwin._on_action("nav-next", r.center())
    assert wwin.page_key() == "widgets" and wwin.wg_scroll.target == 1.0
    settle(wwin)
    assert "wg-weather" in hit_ids(wwin)
    assert wwin.sky_rgb is not None  # el resplandor del clima tiene color
    wwin._on_action("nav-next", r.center())  # en el borde: siguiente página
    assert wwin.page_key() != "widgets"


def test_widgets_wheel_scrolls_carousel(wwin):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QWheelEvent

    open_page(wwin, "widgets")
    pos = wwin._hit_rect("wg-week").center()
    ev = QWheelEvent(pos, wwin.mapToGlobal(pos), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                     Qt.NoScrollPhase, False)
    wwin.wheelEvent(ev)
    assert wwin.page_key() == "widgets" and wwin.wg_scroll.target == 1.0


def test_widgets_without_weather_or_battery(win, probe):
    probe.bat = None
    win._set_setting("weather_on", False)
    open_page(win, "widgets")
    assert win.widget_cards() == ["week", "battery"] and win.wg_max_scroll() == 0
    win._set_setting("weather_on", True)  # sin ubicación ni datos: mensaje discreto, sin errores
    win.wg_scroll.snap(1.0)
    settle(win)
    assert "wg-weather" in hit_ids(win)


def test_sky_color_fades_instead_of_jumping(wwin):
    open_page(wwin, "widgets")
    wwin.wg_scroll.snap(1)
    start = (0.0, 0.0, 0.0)
    wwin.sky_rgb = start
    wwin._last_frame = time.monotonic() - 0.016
    wwin._tick()
    target = wwin._sky_target()
    assert wwin.sky_rgb != pytest.approx(target)  # un frame no basta: se acerca poco a poco
    assert max(wwin.sky_rgb) > 0


def test_weather_status_text(wwin):
    assert wwin.weather_status_text().startswith("Quito")


# ---------------------------------------------------------------- Oración: etiquetas sin pisarse

def test_prayer_labels_never_overlap_nor_leave_the_card():
    from PySide6.QtCore import QRectF

    from notch.pages import place_labels

    bounds = QRectF(0, 0, 260, 110)
    # Puntos como en Quito: Maghrib (18:12) e Isya (19:22) casi juntos al final del arco.
    anchors = [(20, 68, 44, 28), (130, 18, 50, 28), (200, 40, 44, 28), (243, 58, 56, 28), (250, 68, 40, 28)]
    labels = place_labels(anchors, bounds, 5)
    for i, a in enumerate(labels):
        assert bounds.contains(a)
        for b in labels[i + 1:]:
            assert not a.intersects(b)
        for j, (x, y, _, _) in enumerate(anchors):
            assert not a.contains(x, y) or j == i


def test_prayer_page_paints_with_quito(win):
    win._set_setting("prayer_page", True)
    win._set_setting("prayer_city", "Quito")
    open_page(win, "prayer")
    assert win._prayer_labels[1] and len(win._prayer_labels[1]) == 5
