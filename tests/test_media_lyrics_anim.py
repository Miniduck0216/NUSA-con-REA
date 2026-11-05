from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from notch.anim import Spring, approach
from notch.data import TodoList, parse_task_input
from notch.lyrics import LyricsService, build_get_url, clean_track, pick_synced
from notch.media import MediaState, extrapolate_position


# ---------------------------------------------------------------- muelles

def test_spring_reaches_target_with_slight_overshoot():
    s = Spring(0.0)
    s.set(1.0)
    peak = 0.0
    for _ in range(120):
        peak = max(peak, s.step(1 / 60))
    assert s.value == 1.0 and s.settled
    assert 1.0 < peak < 1.08  # rebote leve, no goma


def test_spring_is_frame_rate_independent():
    a, b = Spring(0.0), Spring(0.0)
    a.set(1.0)
    b.set(1.0)
    for _ in range(12):
        a.step(1 / 60)
    for _ in range(6):
        b.step(1 / 30)
    assert abs(a.value - b.value) < 0.02


def test_spring_ignores_huge_pause():
    s = Spring(0.0)
    s.set(1.0)
    s.step(5.0)
    assert s.value < 1.2


def test_approach():
    assert abs(approach(0.0, 1.0, 10.0) - 1.0) < 1e-6
    assert 0 < approach(0.0, 1.0, 0.016) < 0.5


# ---------------------------------------------------------------- música

def test_media_position_advances_only_when_playing():
    m = MediaState("t", "a", "al", "app", True, 10.0, 100.0, 1000.0)
    assert m.position_at(1005.0) == 15.0
    assert m.position_at(2000.0) == 100.0  # no pasa del final
    paused = MediaState("t", "a", "al", "app", False, 10.0, 100.0, 1000.0)
    assert paused.position_at(1005.0) == 10.0


def test_extrapolate_position_guards_bad_timestamps():
    now = datetime(2026, 11, 4, 12, tzinfo=timezone.utc)
    assert extrapolate_position(10, now - timedelta(seconds=3), now, True) == 13
    assert extrapolate_position(10, datetime(1601, 1, 1, tzinfo=timezone.utc), now, True) == 10
    assert extrapolate_position(10, now + timedelta(seconds=30), now, True) == 10
    assert extrapolate_position(10, now - timedelta(seconds=3), now, False) == 10


# ---------------------------------------------------------------- letras

def test_clean_track():
    assert clean_track("", "Coldplay - Yellow (Official Video)") == ("Coldplay", "Yellow")
    assert clean_track("ColdplayVEVO", "Coldplay - Yellow [Lyrics]") == ("Coldplay", "Yellow")
    assert clean_track("Bad Bunny", "Tití Me Preguntó (feat. X)") == ("Bad Bunny", "Tití Me Preguntó")
    assert clean_track("Queen", "Bohemian Rhapsody - Remastered 2011") == ("Queen", "Bohemian Rhapsody - Remastered 2011")


def test_build_get_url():
    q = parse_qs(urlparse(build_get_url("Coldplay", "Yellow", "Parachutes", 266.6)).query)
    assert q == {"artist_name": ["Coldplay"], "track_name": ["Yellow"], "album_name": ["Parachutes"],
                 "duration": ["267"]}


def test_pick_synced():
    assert pick_synced({"plainLyrics": "x", "syncedLyrics": None}) is None
    assert pick_synced([{"syncedLyrics": ""}, {"syncedLyrics": "[00:01.00]Hola"}]) == [(1.0, "Hola")]


def test_lyrics_service_falls_back_to_search_and_caches():
    calls = []

    def fetch(url):
        calls.append(url)
        if "/get?" in url:
            raise OSError("404")
        return [{"syncedLyrics": "[00:02.00]Hi"}]

    svc = LyricsService(fetch=fetch)
    key = ("app", "A", "T")
    svc.request(key, "A", "T", "", 0, sync=True)
    svc.request(key, "A", "T", "", 0, sync=True)
    assert svc.get(key) == [(2.0, "Hi")]
    assert len(calls) == 2  # get + search, y nada más: queda en caché


def test_lyrics_service_none_when_nothing_found():
    svc = LyricsService(fetch=lambda url: {})
    svc.request(("a", "b", "c"), "b", "c", "", 0, sync=True)
    assert svc.get(("a", "b", "c")) == "none"


# ---------------------------------------------------------------- tareas

def test_parse_task_input():
    assert parse_task_input("Llamar a Ana 10:00-10:30") == ("Llamar a Ana", "10:00-10:30")
    assert parse_task_input("Comprar pan 9:15") == ("Comprar pan", "9:15")
    assert parse_task_input("Leer 10 páginas") == ("Leer 10 páginas", "")
    assert parse_task_input("  Gym 18:00 - 19:00 ") == ("Gym", "18:00-19:00")


def test_todo_toggle_update_remove():
    t = TodoList()
    t.add("a", due=datetime(2026, 1, 1, 9))
    t.due_reminders(datetime(2026, 1, 1, 9))
    t.update(0, "b", datetime(2026, 1, 1, 10), None)
    assert t.tasks[0].title == "b" and not t.tasks[0].reminded
    t.toggle(0)
    assert t.tasks[0].done
    t.toggle(0)
    assert not t.tasks[0].done
    t.remove(0)
    assert t.tasks == []
