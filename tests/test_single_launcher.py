import uuid

from notch.launcher import launch_command, manifest_identity, package_names, publisher_id


# ---------------------------------------------------------------- lanzador

def test_publisher_id_matches_windows_known_value():
    # Vector conocido: las apps de Microsoft terminan en ..._8wekyb3d8bbwe
    pub = "CN=Microsoft Corporation, O=Microsoft Corporation, L=Redmond, S=Washington, C=US"
    assert publisher_id(pub) == "8wekyb3d8bbwe"


def test_package_names_from_manifest():
    ident = manifest_identity()
    assert ident["Name"] == "MiNotch.Local"
    full, family = package_names(ident)
    pid = publisher_id("CN=mi-notch")
    assert full == f"MiNotch.Local_{ident['Version']}_x64__{pid}"
    assert family == f"MiNotch.Local_{pid}"


def test_launch_command_falls_back_to_pythonw_when_not_registered(monkeypatch):
    import notch.launcher as L

    monkeypatch.setattr(L, "is_registered", lambda full: False)
    kind, args = launch_command()
    assert kind == "python" and args[0].endswith("pythonw.exe") and args[1].endswith("main.py")
    monkeypatch.setattr(L, "is_registered", lambda full: True)
    kind, args = launch_command()
    assert kind == "package" and args[0].startswith("shell:AppsFolder\\MiNotch.Local_") and args[0].endswith("!MiNotch")


# ---------------------------------------------------------------- instancia única

SECOND = """
import sys
sys.path.insert(0, {root!r})
from PySide6.QtCore import QCoreApplication
from notch.single import SingleInstance
app = QCoreApplication([])
s = SingleInstance({name!r})
print("acquired" if s.acquire() else "refused", "notified" if s.notify("activate") else "not-notified")
"""


def test_second_instance_is_refused_and_first_gets_message(app):
    """La segunda copia corre en otro proceso, como en la vida real."""
    import subprocess
    import sys
    import time
    from pathlib import Path

    from notch.single import SingleInstance

    name = f"MiNotchTest-{uuid.uuid4().hex[:8]}"
    first = SingleInstance(name)
    assert first.acquire()
    got = []
    first.message.connect(got.append)

    root = str(Path(__file__).resolve().parent.parent)
    proc = subprocess.Popen([sys.executable, "-c", SECOND.format(root=root, name=name)],
                            stdout=subprocess.PIPE, text=True)
    deadline = time.monotonic() + 15
    while (proc.poll() is None or not got) and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    out = proc.communicate(timeout=5)[0].strip()
    assert out == "refused notified"
    assert got == ["activate"]

    first.release()
    third = SingleInstance(name)
    assert third.acquire()  # liberado: se puede volver a abrir
    third.release()
    for _ in range(5):
        app.processEvents()  # que Qt borre ya los sockets y servidores liberados
