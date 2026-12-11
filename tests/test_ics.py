"""Calendario iCal: parser propio (TZID, UTC, todo el día, RRULE con EXDATE, instancias movidas),
recordatorios y servicio con caché. Las horas se comparan en UTC: los tests valen en cualquier zona."""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from notch import ics

FIXTURE = Path(__file__).parent / "fixtures" / "calendar.ics"
NOW = datetime(2026, 11, 19, 12, 0)


@pytest.fixture(scope="module")
def events():
    return ics.parse_ics(FIXTURE.read_text(encoding="utf-8"), now=NOW)


def utc(e):
    return e.start.astimezone(timezone.utc).replace(tzinfo=None)  # hora local del PC → UTC


def by_title(events, title):
    return [e for e in events if e.title == title]


def test_unfold_and_escapes(events):
    (bday,) = [e for e in events if e.title.startswith("Cumpleaños")]
    assert bday.title == ("Cumpleaños, Ana y una línea muy larga que Google parte en dos para que "
                          "no pase de 75 octetos")
    (ny,) = by_title(events, "Reunión NY")
    assert ny.location == "Sala 2, piso 3"


def test_tzid_with_vtimezone_and_utc(events):
    (ny,) = by_title(events, "Reunión NY")
    assert utc(ny) == datetime(2026, 11, 20, 15, 0)  # 10:00 en Nueva York (EST, -5)
    assert ny.end - ny.start == timedelta(hours=1)
    (call,) = by_title(events, "Llamada")
    assert utc(call) == datetime(2026, 11, 21, 13, 0) and call.end - call.start == timedelta(minutes=30)
    (cafe,) = by_title(events, "Café")  # sin zona: la del calendario (X-WR-TIMEZONE)
    assert utc(cafe) == datetime(2026, 11, 22, 13, 0)


def test_all_day(events):
    (bday,) = [e for e in events if e.title.startswith("Cumpleaños")]
    assert bday.all_day and bday.start == datetime(2026, 11, 25) and bday.end == datetime(2026, 11, 26)
    assert bday.on(date(2026, 11, 25)) and not bday.on(date(2026, 11, 26))


def test_weekly_byday_count_exdate_and_moved_instance(events):
    starts = [utc(e) for e in by_title(events, "Clase")]
    # COUNT=6 cuenta también la excluida (4 nov); el 11 se movió a las 12:00 con RECURRENCE-ID
    assert starts == [datetime(2026, 11, 2, 14), datetime(2026, 11, 9, 14), datetime(2026, 11, 16, 14),
                      datetime(2026, 11, 18, 14)]
    (moved,) = by_title(events, "Clase (movida)")
    assert utc(moved) == datetime(2026, 11, 11, 17)


def test_weekly_until_keeps_wall_time_across_dst(events):
    assert [utc(e) for e in by_title(events, "Yoga")] == [
        datetime(2026, 10, 21, 11), datetime(2026, 10, 28, 11),  # 07:00 EDT (-4)
        datetime(2026, 11, 4, 12),  # 07:00 EST (-5): misma hora de pared tras el cambio de hora
    ]
    assert all(e.end - e.start == timedelta(hours=1) for e in by_title(events, "Yoga"))


def test_monthly_nth_weekday(events):
    assert [utc(e).date() for e in by_title(events, "Comité")] == [
        date(2026, 10, 13), date(2026, 11, 10), date(2026, 12, 8), date(2027, 1, 12)]


def test_daily_until_all_day(events):
    assert [e.start.date() for e in by_title(events, "Medicina")] == [
        date(2026, 11, 18), date(2026, 11, 19), date(2026, 11, 20)]


def test_cancelled_skipped(events):
    assert not by_title(events, "Cancelado")


def test_window_limits_expansion():
    text = FIXTURE.read_text(encoding="utf-8")
    few = ics.parse_ics(text, now=NOW, past_days=1, future_days=5)  # holgura: vale en cualquier zona
    assert {e.title for e in few} >= {"Reunión NY", "Llamada", "Café"}
    assert not by_title(few, "Comité")


def test_rrule_bymonthday_negative_and_interval():
    text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261031T100000Z\r\nDTEND:20261031T110000Z\r\n"
            "RRULE:FREQ=MONTHLY;BYMONTHDAY=-1;COUNT=3\r\nSUMMARY:Fin de mes\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261101\r\nRRULE:FREQ=DAILY;INTERVAL=10;COUNT=3\r\n"
            "SUMMARY:Cada 10\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
    evs = ics.parse_ics(text, now=NOW)
    assert [utc(e).date() for e in by_title(evs, "Fin de mes")] == [date(2026, 10, 31), date(2026, 11, 30),
                                                                   date(2026, 12, 31)]
    assert [e.start.date() for e in by_title(evs, "Cada 10")] == [date(2026, 11, 1), date(2026, 11, 11),
                                                                 date(2026, 11, 21)]


def test_builtin_zone_without_vtimezone():
    text = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;TZID=America/Guayaquil:20261120T090000\r\n"
            "DTEND;TZID=America/Guayaquil:20261120T100000\r\nSUMMARY:Quito\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART;TZID=Europe/Madrid:20260715T090000\r\nSUMMARY:Verano\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n")
    evs = ics.parse_ics(text, now=datetime(2026, 9, 1), past_days=60, future_days=120)
    assert utc(by_title(evs, "Quito")[0]) == datetime(2026, 11, 20, 14)
    assert utc(by_title(evs, "Verano")[0]) == datetime(2026, 7, 15, 7)  # CEST, +2


def test_broken_lines_do_not_crash():
    text = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:nada\r\nSUMMARY:Mal\r\nEND:VEVENT\r\nBASURA\r\n"
    assert ics.parse_ics(text, now=NOW) == []


def test_reminders_once_and_only_timed():
    start = datetime(2026, 11, 19, 10, 0)
    evs = [ics.CalEvent("Reunión", start, start + timedelta(hours=1), uid="a"),
           ics.CalEvent("Todo el día", datetime(2026, 11, 19), datetime(2026, 11, 20), True, uid="b")]
    sent: set = set()
    assert ics.due_reminders(evs, start - timedelta(minutes=11), 10, sent) == []
    assert [e.title for e in ics.due_reminders(evs, start - timedelta(minutes=10), 10, sent)] == ["Reunión"]
    assert ics.due_reminders(evs, start - timedelta(minutes=5), 10, sent) == []  # una sola vez
    assert ics.due_reminders(evs, start - timedelta(minutes=5), 0, set()) == []  # 0 = sin aviso


def test_event_days_and_next():
    s = datetime(2026, 11, 19, 23, 0)
    evs = [ics.CalEvent("Noche", s, s + timedelta(hours=2)),
           ics.CalEvent("Viaje", datetime(2026, 11, 22), datetime(2026, 11, 24), True)]
    days = ics.event_days(evs)
    assert set(days) == {date(2026, 11, 19), date(2026, 11, 20), date(2026, 11, 22), date(2026, 11, 23)}
    assert ics.next_event(evs, datetime(2026, 11, 19, 12)).title == "Noche"


class Clock:
    def __init__(self):
        self.t = 5_000_000.0

    def __call__(self):
        return self.t


def test_service_downloads_caches_and_hides_url(tmp_path):
    url = "webcal://calendar.google.com/calendar/ical/secreto%40group/private-abc123/basic.ics"
    calls = []

    def fetch(u):
        calls.append(u)
        return 200, FIXTURE.read_bytes()

    clock = Clock()
    svc = ics.CalendarService(tmp_path / "calendar.json", fetch, clock)
    svc.tick(url, sync=True)
    assert calls == ["https://" + url[9:]] and svc.error is None and svc.fetched == clock.t
    raw = (tmp_path / "calendar.json").read_text(encoding="utf-8")
    assert "private-abc123" not in raw and "secreto" not in raw  # la URL secreta no se guarda
    assert json.loads(raw)["url_hash"] == ics.url_hash(url)
    clock.t += 10 * 60
    svc.tick(url, sync=True)
    assert len(calls) == 1  # menos de 15 min: no se vuelve a pedir
    clock.t += 6 * 60
    svc.tick(url, sync=True)
    assert len(calls) == 2
    # Otro arranque, sin red: los eventos salen de la caché
    again = ics.CalendarService(tmp_path / "calendar.json", None, clock)
    again.tick(url, sync=True)
    assert again.events  # se expandieron desde el .ics guardado
    # Otra URL: lo de antes se olvida
    again.tick("https://example.com/otro.ics", sync=True)
    assert again.events == []
    again.tick("", sync=True)
    assert not (tmp_path / "calendar.json").exists()


def test_service_errors(tmp_path):
    svc = ics.CalendarService(tmp_path / "c.json", lambda u: (404, b""), Clock())
    svc.tick("https://example.com/x.ics", sync=True)
    assert "404" in svc.error and svc.events == []
    svc2 = ics.CalendarService(tmp_path / "d.json", lambda u: (200, b"<html>login</html>"), Clock())
    svc2.tick("https://example.com/x.ics", sync=True)
    assert svc2.error == "No es un calendario iCal"

    def offline(u):
        raise OSError("sin red")

    svc3 = ics.CalendarService(tmp_path / "e.json", offline, Clock())
    svc3.tick("https://example.com/x.ics", sync=True)
    assert svc3.error == "Sin conexión"
    assert ics.valid_url("webcal://a.b/c.ics") and not ics.valid_url("hola")
