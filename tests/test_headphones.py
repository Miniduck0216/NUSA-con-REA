"""Pausar la música al quitarse los auriculares."""

import time

from notch.hud import is_headphones, should_pause_on_output_change


def poll(win):
    win._last_poll.clear()
    win._last_frame = time.monotonic() - 1 / 60
    win._tick()


def test_headphone_names():
    assert is_headphones("Minipods") and is_headphones("Auriculares (Minipods)")
    assert is_headphones("WH-1000XM4") and is_headphones("Galaxy Buds2")
    assert not is_headphones("Altavoces (Realtek(R) Audio)") and not is_headphones("JBL Flip 5 Speaker")
    assert not is_headphones(None)


def test_output_change_rules():
    assert should_pause_on_output_change("Auriculares (Minipods)", "Altavoces (Realtek)")
    assert should_pause_on_output_change("Bocina X (Mi Cosa)", "Altavoces", {"Mi Cosa"})  # era Bluetooth
    assert not should_pause_on_output_change("Altavoces", "Auriculares (Minipods)")  # al ponérselos, no
    assert not should_pause_on_output_change("Auriculares A", "Auriculares B")
    assert not should_pause_on_output_change(None, "Altavoces")


def test_bluetooth_headphones_disconnect_pauses_everything(win, probe):
    probe.bt = {"Minipods"}
    poll(win)
    probe.bt = set()
    poll(win)
    assert ("pause_all", None) in probe.commands


def test_output_switch_to_speakers_pauses_once(win, probe):
    probe.bt = {"Minipods"}
    probe.audio_val = (40, False, "Auriculares (Minipods)")
    poll(win)
    probe.bt = set()
    probe.audio_val = (40, False, "Altavoces")
    poll(win)
    assert probe.commands.count(("pause_all", None)) == 1  # dos señales, una sola pausa


def test_setting_off_does_not_pause(win, probe):
    win._set_setting("pause_on_headphones", False)
    probe.bt = {"Minipods"}
    poll(win)
    probe.bt = set()
    poll(win)
    assert ("pause_all", None) not in probe.commands


def test_mouse_disconnect_does_not_pause(win, probe):
    probe.bt = {"MX Master 3"}
    poll(win)
    probe.bt = set()
    poll(win)
    assert ("pause_all", None) not in probe.commands
