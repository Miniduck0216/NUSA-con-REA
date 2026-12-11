"""Deja los avisos de Windows y de ASUS como antes: mi-notch deja de quedarse las teclas de volumen y de
ocultar el aviso de Windows y el de ASUS. Solo cambia esos tres ajustes de mi-notch.

Uso (con mi-notch cerrado): .venv\\Scripts\\python.exe tools\\restaurar_avisos.py
"""

import json
import os
from pathlib import Path

path = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "mi-notch" / "settings.json"
data = json.loads(path.read_text(encoding="utf-8"))
for key in ("take_volume_keys", "hide_windows_osd", "hide_asus_osd"):
    data[key] = False
path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print("listo:", path)
