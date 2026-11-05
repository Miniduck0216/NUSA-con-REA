import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

from fakes import FakeProbe


@pytest.fixture(scope="session")
def app():
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def probe():
    return FakeProbe()


@pytest.fixture
def lyrics_payload():
    """Respuesta simulada de LRCLIB; los tests la cambian. Nunca se toca la red."""
    return {"value": {}}


@pytest.fixture
def make_win(app, tmp_path, probe, lyrics_payload):
    from notch.app import NotchWindow
    from notch.lyrics import LyricsService

    wins = []

    class SyncLyrics(LyricsService):
        def request(self, key, artist, title, album, duration, sync=True):
            super().request(key, artist, title, album, duration, sync=True)

    def make(idle_s: float = 0.0, data_dir: Path | None = None):
        # Recordatorios que dependen de la hora real (agua, oración) apagados: si no, un test
        # que corre después de las 11:00 vería saltar "Hora de beber agua". Los tests que los
        # necesitan los activan.
        from notch.settings import Settings

        d = data_dir or tmp_path
        if not (d / "settings.json").exists():
            Settings(water_on=False, prayer_at_time=False, auto_hide=False).save(d / "settings.json")
        w = NotchWindow(
            data_dir=data_dir or tmp_path, idle_fn=lambda: idle_s, probe=probe, tray=False,
            lyrics=SyncLyrics(fetch=lambda url: lyrics_payload["value"]),
        )
        w._timer.stop()  # los tests llaman a _tick() a mano
        w.show()
        settle(w)
        app.processEvents()
        wins.append(w)
        return w

    yield make
    for w in wins:
        w.close()


def settle(w) -> None:
    """Un tick, todos los muelles en su destino y un repintado (registra zonas de clic)."""
    w._tick()
    for sp in w._springs:
        sp.snap(sp.target)
    w._tick()
    w.grab()


@pytest.fixture
def win(make_win):
    return make_win()
