from notch.idle import SLEEPY_AFTER_S, eyes_at, is_idle, read_idle_seconds, ring_color


def test_idle_threshold():
    assert not is_idle(59.9)
    assert is_idle(60)


def test_eyes_blink_smoothly_every_cycle():
    assert eyes_at(0.05).open is False
    assert 0 < eyes_at(0.05).openness < 1  # a mitad del parpadeo, no salto brusco
    assert eyes_at(0.2).open is True
    assert eyes_at(4.1).open is False
    assert eyes_at(6.0).open is True


def test_eyes_look_within_bounds():
    for t in range(400):
        e = eyes_at(t / 10)
        assert -1 <= e.look_x <= 1 and -1 <= e.look_y <= 1


def test_eyes_happy_moment_then_normal():
    assert eyes_at(14.0).mood == "happy"
    assert eyes_at(14.0).open
    assert eyes_at(16.0).mood == "normal"


def test_eyes_get_sleepy_after_long_idle():
    e = eyes_at(10.0, idle_for=SLEEPY_AFTER_S + 1)
    assert e.mood == "sleepy" and e.openness <= 0.4


def test_ring_colors():
    assert ring_color(73, False) == "#30d158"
    assert ring_color(15, False) == "#ff9f0a"
    assert ring_color(5, False) == "#ff453a"
    assert ring_color(5, True) == "#30d158"


def test_read_idle_seconds_is_non_negative():
    assert read_idle_seconds() >= 0


# ---------------------------------------------------------------- en la ventana

def test_active_pc_shows_clock(make_win):
    w = make_win(idle_s=1)
    kind, text = w._pill_content()
    assert kind == "status"
    assert len(text) == 5 and text[2] == ":"


def test_idle_pc_shows_eyes(make_win):
    assert make_win(idle_s=300)._pill_content()[0] == "eyes"


def test_toast_wins_over_eyes(make_win):
    w = make_win(idle_s=300)
    w.post_notification("Mail", "Hola")
    kind, n = w._pill_content()
    assert kind == "notif" and (n.app, n.title) == ("Mail", "Hola")


def test_mascot_off_shows_clock_when_idle(make_win):
    w = make_win(idle_s=300)
    w._set_setting("mascot", False)
    assert w._pill_content()[0] == "status"
