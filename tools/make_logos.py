"""Genera los logos del paquete (diseño propio: notch negro con los ojos de la mascota sobre degradado).

Uso: .venv\\Scripts\\python.exe tools\\make_logos.py
"""

import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter

OUT = Path(__file__).resolve().parent.parent / "assets"
SIZES = {"Square150x150Logo.png": 150, "Square44x44Logo.png": 44, "StoreLogo.png": 50}


def logo(size: int) -> QImage:
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 100
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor("#22d3ee"))
    g.setColorAt(0.5, QColor("#3b6cf6"))
    g.setColorAt(1, QColor("#a855f7"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(4 * s, 4 * s, 92 * s, 92 * s), 24 * s, 24 * s)
    p.setBrush(QColor(0, 0, 0, 235))
    p.drawRoundedRect(QRectF(14 * s, 30 * s, 72 * s, 40 * s), 20 * s, 20 * s)
    p.setBrush(QColor("white"))
    for x in (38, 56):
        p.drawRoundedRect(QRectF(x * s, 39 * s, 7 * s, 22 * s), 3.5 * s, 3.5 * s)
    p.end()
    return img


def main() -> None:
    QGuiApplication(sys.argv)
    OUT.mkdir(exist_ok=True)
    for name, size in SIZES.items():
        logo(size).save(str(OUT / name))
        print("saved", OUT / name)


if __name__ == "__main__":
    main()
