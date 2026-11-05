"""Lanzador: abre mi-notch por su paquete si está registrado (así lee avisos de Windows);
si no, con pythonw.exe del .venv (sin consola).

El nombre de familia del paquete se calcula del manifiesto (nombre + hash del editor), y se
comprueba en el registro de usuario si el paquete está instalado: sin llamar a PowerShell.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "AppxManifest.xml"
APP_ID = "MiNotch"
_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"  # base32 de los ids de editor de Windows
_REPO = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"


def publisher_id(publisher: str) -> str:
    """Hash de 13 caracteres que Windows añade al nombre de familia (p. ej. '8wekyb3d8bbwe')."""
    digest = hashlib.sha256(publisher.encode("utf-16-le")).digest()[:8]
    bits = "".join(f"{b:08b}" for b in digest) + "0"  # 64 bits + relleno → 65 = 13 × 5
    return "".join(_ALPHABET[int(bits[i:i + 5], 2)] for i in range(0, 65, 5))


def manifest_identity(path: Path = MANIFEST) -> dict[str, str]:
    ns = {"m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10"}
    ident = ET.parse(path).getroot().find("m:Identity", ns)
    return dict(ident.attrib)


def package_names(identity: dict[str, str]) -> tuple[str, str]:
    """(nombre completo, nombre de familia) como los forma Windows."""
    pid = publisher_id(identity["Publisher"])
    full = f"{identity['Name']}_{identity['Version']}_{identity.get('ProcessorArchitecture', 'neutral')}__{pid}"
    return full, f"{identity['Name']}_{pid}"


def is_registered(full_name: str) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{_REPO}\\{full_name}").Close()
        return True
    except OSError:
        return False


def launch_command() -> tuple[str, list[str]]:
    """('package', [uri]) o ('python', [pythonw, main.py])."""
    try:
        full, family = package_names(manifest_identity())
        if is_registered(full):
            return "package", [f"shell:AppsFolder\\{family}!{APP_ID}"]
    except (OSError, ET.ParseError, KeyError, AttributeError):
        pass
    pythonw = ROOT / ".venv" / "Scripts" / "pythonw.exe"
    return "python", [str(pythonw), str(ROOT / "main.py")]


def launch() -> str:
    kind, args = launch_command()
    if kind == "package":
        os.startfile(args[0])  # explorer abre la app empaquetada (con identidad)
    else:
        subprocess.Popen(args, cwd=str(ROOT), creationflags=0x08000000)  # CREATE_NO_WINDOW
    return kind
