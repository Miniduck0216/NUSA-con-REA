from datetime import datetime
from pathlib import Path

from notch.battery import _parse_status
from notch.data import (
    ClipboardHistory,
    Notification,
    NotificationFeed,
    Shelf,
    TodoList,
    current_lyric_index,
    is_sensitive_clipboard,
    parse_lrc,
    parse_time_range,
)
from notch.state import HoverState, Mode
from notch.timers import LONG_BREAK, SHORT_BREAK, WORK, Pomodoro, WaterPlan


# ---------------------------------------------------------------- HoverState

def test_hover_opens_only_after_delay():
    h = HoverState()
    assert h.pointer(True, 0.0) is Mode.PILL
    assert h.pointer(True, 0.10) is Mode.PILL
    assert h.pointer(True, 0.16) is Mode.EXPANDED


def test_hover_close_has_longer_delay():
    h = HoverState(mode=Mode.EXPANDED)
    assert h.pointer(False, 0.0) is Mode.EXPANDED
    assert h.pointer(False, 0.3) is Mode.EXPANDED
    assert h.pointer(False, 0.41) is Mode.PILL


def test_brief_pass_through_border_does_not_open():
    h = HoverState()
    h.pointer(True, 0.0)
    h.pointer(False, 0.05)  # sale antes del retardo
    assert h.pointer(True, 0.5) is Mode.PILL  # reinicia el conteo, aún no abre
    assert h.pointer(True, 0.66) is Mode.EXPANDED


# ---------------------------------------------------------------- Pomodoro

def test_pomodoro_work_then_short_break_waits_paused():
    p = Pomodoro(work_s=10, short_break_s=5, long_break_s=20, long_every=2)
    p.start(0)
    assert p.phase == WORK
    assert p.remaining(4) == 6
    assert p.tick(10) == SHORT_BREAK
    assert p.completed_work == 1
    assert p.paused and p.remaining(100) == 5  # no empieza solo
    assert p.tick(100) is None


def test_pomodoro_long_break_every_n():
    p = Pomodoro(work_s=10, short_break_s=5, long_break_s=20, long_every=2)
    p.start(0)
    p.tick(10)   # descanso corto, en pausa
    p.resume(10)
    p.tick(15)   # vuelve a trabajo, en pausa
    assert p.phase == WORK
    p.resume(15)
    assert p.tick(25) == LONG_BREAK
    assert p.completed_work == 2


def test_pomodoro_pause_and_resume_keeps_time():
    p = Pomodoro(work_s=100)
    p.start(0)
    p.pause(30)
    assert p.remaining(500) == 70
    p.resume(500)
    assert round(p.remaining(510)) == 60


def test_pomodoro_stop_is_idle():
    p = Pomodoro()
    p.start(0)
    p.stop()
    assert p.remaining(1) == 0.0
    assert p.tick(10_000) is None


# ---------------------------------------------------------------- Agua

def test_water_schedule_spreads_bottles():
    w = WaterPlan(goal_ml=1500, bottle_ml=500, active_from=8 * 60, active_until=17 * 60)
    assert w.schedule() == [11 * 60, 14 * 60, 17 * 60]


def test_water_reminds_once_per_slot_only_when_behind():
    w = WaterPlan(goal_ml=1500, bottle_ml=500, active_from=8 * 60, active_until=17 * 60)
    assert not w.due(10 * 60, day=1)
    assert w.due(11 * 60, day=1)
    assert not w.due(11 * 60 + 5, day=1)  # mismo tramo: no repite
    w.drink(day=1)
    w.drink(day=1)
    assert not w.due(14 * 60, day=1)  # va adelantado
    assert w.fraction() == 1000 / 1500


def test_water_resets_each_day_and_disabled():
    w = WaterPlan()
    w.drink(day=1)
    w.due(0, day=2)
    assert w.drank_ml == 0
    w.enabled = False
    assert not w.due(23 * 60, day=2)


# ---------------------------------------------------------------- To-do

def test_todo_reminder_fires_once():
    t = TodoList()
    t.add("Llamar", due=datetime(2026, 1, 1, 10, 0))
    assert t.due_reminders(datetime(2026, 1, 1, 9, 59)) == []
    assert [k for _, k in t.due_reminders(datetime(2026, 1, 1, 10, 0))] == ["start"]
    assert t.due_reminders(datetime(2026, 1, 1, 11, 0)) == []


def test_todo_end_reminder_and_start_disabled():
    t = TodoList()
    t.add("Reunión", due=datetime(2026, 1, 1, 10), end=datetime(2026, 1, 1, 11))
    assert t.due_reminders(datetime(2026, 1, 1, 10), start=False) == []  # marcado, sin aviso
    assert [k for _, k in t.due_reminders(datetime(2026, 1, 1, 11))] == ["end"]


def test_todo_snooze_rearms():
    t = TodoList()
    t.add("x", due=datetime(2026, 1, 1, 10))
    t.due_reminders(datetime(2026, 1, 1, 10))
    t.snooze(0, 10, datetime(2026, 1, 1, 10, 1))
    assert t.due_reminders(datetime(2026, 1, 1, 10, 10)) == []
    assert len(t.due_reminders(datetime(2026, 1, 1, 10, 11))) == 1


def test_parse_time_range():
    day = datetime(2026, 1, 1)
    assert parse_time_range("", day) == (None, None)
    assert parse_time_range("09:30", day) == (datetime(2026, 1, 1, 9, 30), None)
    assert parse_time_range("9:00-10:15", day)[1] == datetime(2026, 1, 1, 10, 15)
    for bad in ("10:00-09:00", "25:00", "abc"):
        try:
            parse_time_range(bad, day)
        except ValueError:
            continue
        raise AssertionError(bad)


def test_todo_done_tasks_do_not_remind():
    t = TodoList()
    t.add("x", due=datetime(2026, 1, 1))
    t.complete(0)
    assert t.due_reminders(datetime(2026, 1, 2)) == []


def test_todo_rejects_empty_title():
    try:
        TodoList().add("   ")
    except ValueError:
        return
    raise AssertionError("debía fallar")


def test_todo_round_trip(tmp_path: Path):
    path = tmp_path / "todo.json"
    t = TodoList()
    t.add("Comprar pan", due=datetime(2026, 5, 4, 18, 30))
    t.add("Sin fecha")
    t.save(path)
    loaded = TodoList.load(path)
    assert [x.title for x in loaded.tasks] == ["Comprar pan", "Sin fecha"]
    assert loaded.tasks[0].due == datetime(2026, 5, 4, 18, 30)
    assert loaded.tasks[1].due is None


def test_todo_load_missing_file_is_empty(tmp_path: Path):
    assert TodoList.load(tmp_path / "nope.json").tasks == []


# ---------------------------------------------------------------- Estante

def test_shelf_dedupes_and_clears():
    s = Shelf()
    a = Path("a.txt")
    assert s.add([a, a, Path("b.txt")]) == 2
    s.remove(0)
    assert s.paths == [Path("b.txt")]
    s.clear()
    assert s.paths == []


# ---------------------------------------------------------------- Portapapeles

def test_clipboard_dedupes_moves_to_front_and_caps():
    h = ClipboardHistory(max_items=2)
    h.push("uno")
    h.push("dos")
    h.push("uno")
    assert h.items == ["uno", "dos"]
    h.push("tres")
    assert h.items == ["tres", "uno"]


def test_clipboard_ignores_blank():
    h = ClipboardHistory()
    assert not h.push("   ")
    assert h.items == []


QT = 'application/x-qt-windows-mime;value="{}"'


def test_sensitive_clipboard_formats():
    no_data = lambda _f: b""  # noqa: E731
    assert not is_sensitive_clipboard(["text/plain"], no_data)
    assert is_sensitive_clipboard(
        ["text/plain", QT.format("ExcludeClipboardContentFromMonitorProcessing")], no_data)
    hist = QT.format("CanIncludeInClipboardHistory")
    assert is_sensitive_clipboard([hist], lambda _f: b"\x00\x00\x00\x00")
    assert not is_sensitive_clipboard([hist], lambda _f: b"\x01\x00\x00\x00")


def test_clipboard_set_max_trims():
    h = ClipboardHistory()
    for x in "abcde":
        h.push(x)
    h.set_max(2)
    assert h.items == ["e", "d"]


# ---------------------------------------------------------------- Notificaciones

def test_notifications_hide_body_by_default():
    f = NotificationFeed()
    f.post(Notification(app="Mail", title="Hola", body="secreto"))
    assert f.pill_text() == "Mail: Hola"


def test_notifications_show_body_when_preview_on():
    f = NotificationFeed(preview=True)
    f.post(Notification(app="Mail", title="Hola", body="texto"))
    assert f.pill_text() == "Mail: Hola — texto"


def test_notifications_newest_first_and_cap():
    f = NotificationFeed(max_items=2)
    for i in range(3):
        f.post(Notification(app="A", title=str(i)))
    assert [n.title for n in f.items] == ["2", "1"]


def test_notifications_clear():
    f = NotificationFeed()
    f.post(Notification(app="A", title="x"))
    f.clear()
    assert f.pill_text() is None


# ---------------------------------------------------------------- LRC

LRC = """[ar:Artista]
[00:01.00]Primera
[00:04.50]Segunda
texto sin tiempo
[00:09.00]Tercera
"""


def test_parse_lrc_skips_metadata_and_untimed():
    lines = parse_lrc(LRC)
    assert lines == [(1.0, "Primera"), (4.5, "Segunda"), (9.0, "Tercera")]


def test_current_lyric_index():
    lines = parse_lrc(LRC)
    assert current_lyric_index(lines, 0.5) is None
    assert current_lyric_index(lines, 4.5) == 1
    assert current_lyric_index(lines, 100) == 2


def test_parse_lrc_multiple_stamps_on_one_line():
    lines = parse_lrc("[00:01.00][00:03.00]Repite")
    assert lines == [(1.0, "Repite"), (3.0, "Repite")]


# ---------------------------------------------------------------- Batería

def test_battery_unknown_percent_is_none():
    assert _parse_status(1, 255) is None


def test_battery_charging_flag():
    b = _parse_status(1, 80)
    assert b.percent == 80 and b.charging is True
    assert _parse_status(0, 40).charging is False
