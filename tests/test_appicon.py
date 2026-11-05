"""Logo y color de la app en los avisos."""

import sys

import pytest
from PySide6.QtGui import QColor, QImage

from notch.appicon import NEUTRAL, PALETTE, accent_from_pixels, fallback_color, shell_icon_bgra
from notch.ui import logo_image


def test_accent_picks_dominant_hue():
    red = [(220, 30, 40, 255)] * 60
    blue = [(20, 100, 240, 255)] * 20
    c = QColor(accent_from_pixels(red + blue))
    assert c.red() > c.blue() and c.red() > c.green()


def test_gray_logo_gives_neutral_not_invented_color():
    gray = [(0, 0, 0, 255)] * 50 + [(255, 255, 255, 255)] * 50 + [(120, 120, 120, 255)] * 20
    assert accent_from_pixels(gray) == NEUTRAL


def test_transparent_only_gives_none():
    assert accent_from_pixels([(255, 0, 0, 0)] * 10) is None


def test_dark_hue_is_lifted_for_black_background():
    c = QColor(accent_from_pixels([(60, 0, 10, 255)] * 10))
    assert c.lightnessF() >= 0.45


def test_fallback_color_is_stable_per_app():
    assert fallback_color("Outlook") == fallback_color(" outlook ")
    assert fallback_color("Outlook") in PALETTE


def test_logo_image_from_png_and_bgra():
    img = QImage(8, 8, QImage.Format_ARGB32)
    img.fill(QColor("#ff0000"))
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice

    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    assert logo_image(bytes(ba)).width() == 8
    raw = bytes([0, 0, 255, 255]) * 4  # BGRA rojo 2×2
    out = logo_image((2, 2, raw))
    assert out.pixelColor(1, 1).red() == 255
    assert logo_image(None) is None and logo_image(b"no es imagen") is None


def test_notification_brand_uses_logo_color(win):
    raw = bytes([240, 120, 10, 255]) * 64  # BGRA azul 8×8
    win.post_notification("Edge", "Descarga lista", logo=(8, 8, raw), aumid="MSEdge")
    _, n = win.pill_kind()
    img, accent = win.app_brand(n)
    assert img is not None and QColor(accent).blue() > QColor(accent).red()


def test_notification_without_logo_gets_initial_color(win):
    win.post_notification("Correo", "Hola")
    _, n = win.pill_kind()
    img, accent = win.app_brand(n)
    assert img is None and accent == fallback_color("Correo")


@pytest.mark.skipif(sys.platform != "win32", reason="solo Windows")
def test_shell_icon_for_unknown_app_is_none():
    assert shell_icon_bgra("no.existe.esta.app") is None
