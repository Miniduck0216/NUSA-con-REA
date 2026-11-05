"""Crea `runtime\\`: el intérprete de Python real enlazado dentro de la carpeta del paquete.

Por qué: el `pythonw.exe` del .venv es un lanzador que abre el Python real como proceso hijo
*fuera* del contenedor del paquete, así que ese hijo pierde la identidad y Windows no le deja leer
avisos (comprobado con GetPackageFullName). Con `runtime\\pythonw.exe` (enlace simbólico al Python
base) el paquete arranca directamente el intérprete real, sin hijo.

- Los .exe se COPIAN (~100 KB): la activación del paquete rechaza un ejecutable que sea enlace
  simbólico o enlace duro (error 0x80070057, comprobado con ambos). Las DLL van como enlaces duros
  (comparten datos con el original, sin permisos especiales) y, si no se puede, como copia.
  Si actualizas Python, vuelve a ejecutar este script.
- `python3XX._pth` fija las rutas de la biblioteca estándar; main.py añade las librerías del .venv.

Uso: .venv\\Scripts\\python.exe tools\\make_runtime.py
"""

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"


def base_home() -> Path:
    cfg = (ROOT / ".venv" / "pyvenv.cfg").read_text(encoding="utf-8")
    for line in cfg.splitlines():
        key, _, val = line.partition("=")
        if key.strip() == "home":
            return Path(val.strip())
    raise RuntimeError("pyvenv.cfg sin 'home'")


def main() -> None:
    home = base_home()
    ver = f"{sys.version_info.major}{sys.version_info.minor}"
    files = ["pythonw.exe", "python.exe", f"python{ver}.dll", "python3.dll",
             "vcruntime140.dll", "vcruntime140_1.dll"]
    RUNTIME.mkdir(exist_ok=True)
    for name in files:
        src, dst = home / name, RUNTIME / name
        if not src.exists():
            continue
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        if name.endswith(".exe"):
            shutil.copy2(src, dst)
            print("copia:", dst)
            continue
        try:
            os.link(src, dst)  # enlace duro: misma unidad
            print("enlace duro:", dst, "->", src)
        except OSError:
            shutil.copy2(src, dst)
            print("copia:", dst)
    pth = RUNTIME / f"python{ver}._pth"
    pth.write_text(
        "\n".join([str(home / "Lib"), str(home / "DLLs"), str(ROOT), "import site", ""]),
        encoding="utf-8",
    )
    print("rutas:", pth)


if __name__ == "__main__":
    main()
