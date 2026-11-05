"""Crea el icono `assets\\mi-notch.ico` y un acceso directo "mi-notch" en tu escritorio.

El acceso directo ejecuta `abrir-mi-notch.pyw` con el pythonw.exe del .venv: no abre consola y
elige solo entre la versión con paquete o la normal. Volver a ejecutar este script lo reemplaza.
Uso: .venv\\Scripts\\python.exe tools\\make_shortcut.py
Quitar: borra "mi-notch.lnk" del escritorio.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))


def make_ico() -> Path:
    from PySide6.QtGui import QGuiApplication

    from make_logos import logo

    QGuiApplication.instance() or QGuiApplication(sys.argv)
    ico = ROOT / "assets" / "mi-notch.ico"
    ico.parent.mkdir(exist_ok=True)
    if not logo(256).save(str(ico), "ICO"):  # Windows escala el icono de 256 px a cada tamaño
        raise RuntimeError("Qt no pudo escribir el .ico")
    return ico


def make_shortcut(ico: Path) -> Path:
    import comtypes.client

    shell = comtypes.client.CreateObject("WScript.Shell", dynamic=True)
    desktop = Path(shell.SpecialFolders("Desktop"))  # respeta escritorios movidos a OneDrive
    lnk = desktop / "mi-notch.lnk"
    sc = shell.CreateShortcut(str(lnk))
    sc.TargetPath = str(ROOT / ".venv" / "Scripts" / "pythonw.exe")
    sc.Arguments = f'"{ROOT / "abrir-mi-notch.pyw"}"'
    sc.WorkingDirectory = str(ROOT)
    sc.IconLocation = f"{ico},0"
    sc.Description = "Abrir mi-notch"
    sc.Save()
    return lnk


if __name__ == "__main__":
    ico = make_ico()
    print("icono:", ico)
    print("acceso directo:", make_shortcut(ico))
