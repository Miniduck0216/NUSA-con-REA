from notch.winnotif import (
    NotificationTracker,
    WinNotification,
    package_family_name,
    package_full_name,
    split_texts,
)


def n(id_, app="WhatsApp", title="Ana", body="Hola"):
    return WinNotification(id_, app, title, body)


def test_split_texts():
    assert split_texts(["Ana", "Hola", "¿vienes?"]) == ("Ana", "Hola ¿vienes?")
    assert split_texts(["  ", "Solo título"]) == ("Solo título", "")
    assert split_texts([]) == ("", "")


def test_tracker_seeds_then_reports_only_new():
    t = NotificationTracker()
    assert t.update([n(1), n(2)]) == ([n(1), n(2)], True)
    assert t.update([n(1), n(2), n(3)]) == ([n(3)], False)
    assert t.update([n(3)]) == ([], False)


def test_tracker_skips_own_app():
    t = NotificationTracker()
    t.update([])
    assert t.update([n(5, app="mi-notch")]) == ([], False)


def test_package_names():
    assert package_family_name("MiNotch.Local_1.0.0.0_x64__abc123") == "MiNotch.Local_abc123"
    assert package_full_name() is None  # los tests corren sin paquete


# ---------------------------------------------------------------- en la ventana

def test_existing_notifications_go_to_feed_silently(win, probe):
    probe.notif_access, probe.win_notifs = "allowed", [n(2, title="Luis"), n(1)]
    win._poll_windows_notifications()
    assert [x.title for x in win.feed.items] == ["Luis", "Ana"]
    assert win.pill_kind()[0] == "status"


def test_new_windows_notification_shows_pill(win, probe):
    probe.notif_access, probe.win_notifs = "allowed", []
    win._poll_windows_notifications()
    probe.win_notifs = [n(7, app="Outlook", title="Factura", body="secreto")]
    win._poll_windows_notifications()
    kind, shown = win.pill_kind()
    assert kind == "notif" and win.notif_lines(shown) == ("Outlook", "Factura", "")


def test_denied_access_warns_once(win, probe):
    probe.notif_access = "denied"
    win._poll_windows_notifications()
    assert win.pill_kind()[0] == "toast"
    win._overlay = None
    win._poll_windows_notifications()
    assert win.pill_kind()[0] == "status"


def test_status_text(win, probe):
    assert "menú Inicio" in win.notif_status_text()
    probe.notif_access = "allowed"
    assert win.notif_status_text().startswith("Activa")


def test_settings_shows_notification_status(win, probe):
    probe.notif_access = "allowed"
    win.open_settings("Avisos")
    assert win.settings_window.notif_status_label.text().startswith("Activa")
    win.settings_window.close()


def test_in_thread_returns_result_and_errors():
    import asyncio

    import pytest

    from notch.winnotif import in_thread

    assert asyncio.run(in_thread(lambda a, b: a + b, 2, 3)) == 5

    def boom():
        raise ValueError("x")

    with pytest.raises(ValueError):
        asyncio.run(in_thread(boom))
