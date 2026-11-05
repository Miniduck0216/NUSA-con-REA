"""Doble clic para abrir mi-notch (lo usa el acceso directo del escritorio).

Si el paquete está registrado, abre esa versión (lee avisos de Windows); si no, la normal.
Si ya está abierto, la instancia abierta muestra "mi-notch ya está abierto".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from notch.launcher import launch  # noqa: E402

launch()
