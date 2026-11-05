"""Horarios de oración calculados en el PC, sin red.

Método tipo Kemenag RI: Subuh con el sol a 20° bajo el horizonte, Isya a 18°,
Ashar con sombra = 1 × objeto (Shafi'i). Cálculo astronómico estándar
(posición solar aproximada), precisión de ±1–2 minutos.

Decisión: zona horaria fija por ciudad (sin horario de verano), porque
Windows no trae base tz para Python sin instalar paquetes extra.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

FAJR_ANGLE = 20.0
ISHA_ANGLE = 18.0
SUN_ALTITUDE = 0.833  # refracción + radio solar, para salida y puesta


@dataclass(frozen=True)
class City:
    name: str
    lat: float
    lng: float
    tz: float  # horas respecto a UTC


CITIES = [
    City("Jakarta", -6.2088, 106.8456, 7),
    City("Bandung", -6.9175, 107.6191, 7),
    City("Surabaya", -7.2575, 112.7521, 7),
    City("Yogyakarta", -7.7956, 110.3695, 7),
    City("Medan", 3.5952, 98.6722, 7),
    City("Makassar", -5.1477, 119.4327, 8),
    City("Denpasar", -8.6705, 115.2126, 8),
    City("Kuala Lumpur", 3.1390, 101.6869, 8),
    City("Madrid", 40.4168, -3.7038, 1),
    City("Ciudad de México", 19.4326, -99.1332, -6),
    City("Bogotá", 4.7110, -74.0721, -5),
    City("Quito", -0.1807, -78.4678, -5),
    City("Guayaquil", -2.1709, -79.9224, -5),
    City("Lima", -12.0464, -77.0428, -5),
    City("Buenos Aires", -34.6037, -58.3816, -3),
]


def city_by_name(name: str) -> City:
    return next((c for c in CITIES if c.name == name), CITIES[0])


def _sun(d: date) -> tuple[float, float]:
    """(declinación en grados, ecuación del tiempo en horas) para el mediodía del día."""
    jd = d.toordinal() + 1721424.5 + 0.5  # día juliano a mediodía UTC
    n = jd - 2451545.0
    g = math.radians((357.529 + 0.98560028 * n) % 360)
    q = (280.459 + 0.98564736 * n) % 360
    lam = math.radians((q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360)
    eps = math.radians(23.439 - 0.00000036 * n)
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) / 15
    decl = math.degrees(math.asin(math.sin(eps) * math.sin(lam)))
    eqt = q / 15 - (ra % 24)
    eqt = (eqt + 12) % 24 - 12
    return decl, eqt


def _hour_angle(angle_below: float, lat: float, decl: float) -> float:
    """Horas desde el mediodía hasta que el sol está `angle_below` grados bajo el horizonte."""
    la, de = math.radians(lat), math.radians(decl)
    cos_h = (-math.sin(math.radians(angle_below)) - math.sin(la) * math.sin(de)) / (
        math.cos(la) * math.cos(de)
    )
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_h)))) / 15


def _asr_angle(lat: float, decl: float, factor: float = 1.0) -> float:
    la, de = math.radians(lat), math.radians(decl)
    alt = math.atan(1 / (factor + math.tan(abs(la - de))))
    cos_h = (math.sin(alt) - math.sin(la) * math.sin(de)) / (math.cos(la) * math.cos(de))
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_h)))) / 15


def prayer_times(city: City, d: date, shifts: dict[str, int] | None = None) -> dict[str, datetime]:
    """Horarios del día en la hora local de la ciudad. `shifts` ajusta minutos por oración."""
    decl, eqt = _sun(d)
    noon = 12 + city.tz - city.lng / 15 - eqt
    hours = {
        "Subuh": noon - _hour_angle(FAJR_ANGLE, city.lat, decl),
        "Dzuhur": noon,
        "Ashar": noon + _asr_angle(city.lat, decl),
        "Maghrib": noon + _hour_angle(SUN_ALTITUDE, city.lat, decl),
        "Isya": noon + _hour_angle(ISHA_ANGLE, city.lat, decl),
    }
    base = datetime(d.year, d.month, d.day)
    shifts = shifts or {}
    return {
        name: base + timedelta(minutes=round(h * 60) + shifts.get(name, 0))
        for name, h in hours.items()
    }


def next_prayer(times: dict[str, datetime], now: datetime) -> tuple[str, datetime] | None:
    upcoming = [(n, t) for n, t in times.items() if t > now]
    return min(upcoming, key=lambda x: x[1]) if upcoming else None


class PrayerReminder:
    """Avisa una vez a la hora exacta y, si se pide, 10 minutos antes."""

    def __init__(self) -> None:
        self._sent: set[tuple[str, str, date]] = set()

    def check(
        self, times: dict[str, datetime], now: datetime, at_time: bool, before10: bool
    ) -> list[tuple[str, str]]:
        out = []
        for name, t in times.items():
            if at_time and t <= now < t + timedelta(minutes=5):
                key = (name, "now", t.date())
                if key not in self._sent:
                    self._sent.add(key)
                    out.append((name, "now"))
            if before10 and t - timedelta(minutes=10) <= now < t:
                key = (name, "soon", t.date())
                if key not in self._sent:
                    self._sent.add(key)
                    out.append((name, "soon"))
        return out
