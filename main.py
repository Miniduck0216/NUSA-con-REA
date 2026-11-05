"""Arranque del notch propio."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
# Como paquete, Windows arranca con la carpeta de trabajo en System32: fijarla a la del proyecto.
os.chdir(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Con pythonw no hay consola: si algo falla al arrancar, dejarlo escrito para poder diagnosticarlo.
_LOG = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "mi-notch" / "error.log"


def _log_crash(exc_type, exc, tb) -> None:
    import traceback

    _LOG.parent.mkdir(parents=True, exist_ok=True)
    with _LOG.open("a", encoding="utf-8") as f:
        f.write("".join(traceback.format_exception(exc_type, exc, tb)) + "\n")
    sys.__excepthook__(exc_type, exc, tb)


sys.excepthook = _log_crash

# Desde runtime\pythonw.exe (paquete) no se está "dentro" del .venv: añadir sus librerías.
_venv_site = ROOT / ".venv" / "Lib" / "site-packages"
if _venv_site.is_dir() and str(_venv_site) not in sys.path:
    import site

    site.addsitedir(str(_venv_site))

from PySide6.QtWidgets import QApplication  # noqa: E402

from notch.app import NotchWindow  # noqa: E402
from notch.single import SingleInstance  # noqa: E402


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)  # cerrar Ajustes no debe cerrar el notch
    instance = SingleInstance()
    if not instance.acquire():
        instance.notify("activate")  # la que ya está abierta muestra un aviso
        return 0
    window = NotchWindow()
    instance.message.connect(lambda _m: window.show_toast("mi-notch ya está abierto"))
    window.show()
    code = app.exec()
    instance.release()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
