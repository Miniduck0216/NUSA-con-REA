"""Genera AppxManifest.xml (paquete local) a partir de AppxManifest.template.xml con la ruta de esta carpeta.

- {MAIN_PY}: ruta absoluta de main.py (las apps empaquetadas arrancan en System32: tiene que ser absoluta).
- {VERSION}: la del AppxManifest.xml que ya hubiera; si el contenido cambia, sube un número
  (Windows no deja volver a registrar un manifiesto distinto con la misma versión: 0x80073CFB).

Imprime "cambiado" o "igual". Uso: .venv\\Scripts\\python.exe tools\\make_manifest.py
"""

import re
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "AppxManifest.template.xml"
OUT = ROOT / "AppxManifest.xml"


def render(version: str) -> str:
    text = TEMPLATE.read_text(encoding="utf-8")
    return text.replace("{MAIN_PY}", escape(str(ROOT / "main.py"))).replace("{VERSION}", version)


def current_version() -> str | None:
    if not OUT.exists():
        return None
    m = re.search(r'<Identity [^>]*Version="([\d.]+)"', OUT.read_text(encoding="utf-8"))
    return m.group(1) if m else None


def bump(version: str) -> str:
    a, b, c, d = (int(x) for x in version.split("."))
    return f"{a}.{b}.{c + 1}.{d}"


def main() -> str:
    old = current_version()
    if old and OUT.read_text(encoding="utf-8") == render(old):
        return "igual"
    version = bump(old) if old else "1.0.0.0"
    OUT.write_text(render(version), encoding="utf-8")
    return "cambiado"


if __name__ == "__main__":
    print(main())
