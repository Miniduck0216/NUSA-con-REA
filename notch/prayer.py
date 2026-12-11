"""Horarios de oración calculados en el PC, sin red.

Por defecto, método tipo Kemenag RI: Subuh con el sol a 20° bajo el horizonte, Isya a 18°,
Ashar con sombra = 1 × objeto (Shafi'i). Hay más métodos (MWL, ISNA, Egipto, Umm al-Qura, Karachi,
Singapur, Turquía…) y se elige uno según el país. Cálculo astronómico estándar (posición solar
aproximada), precisión de ±1–2 minutos.

Decisión: zona horaria fija por ciudad (sin horario de verano), porque Windows no trae base tz para
Python sin instalar paquetes extra. Con "Usar mi ubicación" se usa la zona del PC (con su horario de
verano, si lo tiene).
"""

from __future__ import annotations

import math
import sys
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


# ---------------------------------------------------------------- métodos de cálculo


@dataclass(frozen=True)
class Method:
    key: str
    name: str
    fajr: float  # grados bajo el horizonte
    isha: float  # grados bajo el horizonte; si isha_min > 0, minutos tras Maghrib
    isha_min: int = 0
    asr_factor: float = 1.0  # 1 Shafi'i, 2 Hanafi


METHODS = [
    Method("kemenag", "Kemenag (Indonesia)", 20.0, 18.0),
    Method("mwl", "Liga Musulmana Mundial", 18.0, 17.0),
    Method("isna", "ISNA (Norteamérica)", 15.0, 15.0),
    Method("egypt", "Egipto", 19.5, 17.5),
    Method("umm_al_qura", "Umm al-Qura (La Meca)", 18.5, 0.0, isha_min=90),
    Method("karachi", "Karachi", 18.0, 18.0, asr_factor=2.0),
    Method("singapore", "Singapur (MUIS)", 20.0, 18.0),
    Method("jakim", "Malasia (JAKIM)", 20.0, 18.0),
    Method("turkey", "Turquía (Diyanet)", 18.0, 17.0),
    Method("gulf", "Golfo", 19.5, 0.0, isha_min=90),
    Method("kuwait", "Kuwait", 18.0, 17.5),
    Method("qatar", "Catar", 18.0, 0.0, isha_min=90),
    Method("dubai", "Dubái", 18.2, 18.2),
    Method("france", "Francia (UOIF)", 12.0, 12.0),
    Method("russia", "Rusia", 16.0, 15.0),
    Method("morocco", "Marruecos", 19.0, 17.0),
]
METHOD_KEYS = [m.key for m in METHODS]
METHOD_SHORT = {  # nombre corto (página de Oración)
    "kemenag": "Kemenag", "mwl": "MWL", "isna": "ISNA", "egypt": "Egipto", "umm_al_qura": "Umm al-Qura",
    "karachi": "Karachi", "singapore": "MUIS", "jakim": "JAKIM", "turkey": "Diyanet", "gulf": "Golfo",
    "kuwait": "Kuwait", "qatar": "Catar", "dubai": "Dubái", "france": "UOIF", "russia": "Rusia", "morocco": "Marruecos",
}
DEFAULT_METHOD = "kemenag"
# País (ISO 3166 de dos letras) → método. El resto, Liga Musulmana Mundial.
COUNTRY_METHOD = {
    "ID": "kemenag", "MY": "jakim", "SG": "singapore", "BN": "singapore", "SA": "umm_al_qura", "YE": "umm_al_qura",
    "EG": "egypt", "SY": "egypt", "LB": "egypt", "IQ": "egypt", "JO": "egypt", "PS": "egypt", "SD": "egypt",
    "LY": "egypt", "DZ": "egypt", "TN": "egypt", "PK": "karachi", "IN": "karachi", "BD": "karachi",
    "AF": "karachi", "TR": "turkey", "US": "isna", "CA": "isna", "AE": "dubai", "KW": "kuwait", "QA": "qatar",
    "BH": "gulf", "OM": "gulf", "FR": "france", "RU": "russia", "MA": "morocco",
}
CITY_COUNTRY = {
    "Jakarta": "ID", "Bandung": "ID", "Surabaya": "ID", "Yogyakarta": "ID", "Medan": "ID", "Makassar": "ID",
    "Denpasar": "ID", "Kuala Lumpur": "MY", "Madrid": "ES", "Ciudad de México": "MX", "Bogotá": "CO",
    "Quito": "EC", "Guayaquil": "EC", "Lima": "PE", "Buenos Aires": "AR",
}
COUNTRY_NAMES = {
    "ID": "Indonesia", "MY": "Malasia", "SG": "Singapur", "BN": "Brunéi", "SA": "Arabia Saudí", "YE": "Yemen",
    "EG": "Egipto", "SY": "Siria", "LB": "Líbano", "IQ": "Irak", "JO": "Jordania", "PS": "Palestina",
    "SD": "Sudán", "LY": "Libia", "DZ": "Argelia", "TN": "Túnez", "PK": "Pakistán", "IN": "India",
    "BD": "Bangladés", "AF": "Afganistán", "TR": "Turquía", "US": "Estados Unidos", "CA": "Canadá",
    "AE": "Emiratos Árabes", "KW": "Kuwait", "QA": "Catar", "BH": "Baréin", "OM": "Omán", "FR": "Francia",
    "RU": "Rusia", "MA": "Marruecos", "ES": "España", "MX": "México", "CO": "Colombia", "EC": "Ecuador",
    "PE": "Perú", "AR": "Argentina",
}


def method_by_key(key: str) -> Method:
    return next((m for m in METHODS if m.key == key), METHODS[0])


def method_for_country(country: str | None) -> Method:
    """Método habitual en el país; si no se conoce, Liga Musulmana Mundial."""
    return method_by_key(COUNTRY_METHOD.get((country or "").upper(), "mwl"))


# Cajas aproximadas (lat. mín., lat. máx., lon. mín., lon. máx.) de los países con método propio y de
# algunos vecinos. Van de la más pequeña a la más grande: la primera que contiene el punto gana.
# Es una aproximación sin red; el método se puede cambiar a mano en Ajustes.
_BOXES = [
    ("SG", 1.15, 1.48, 103.6, 104.1), ("BN", 4.0, 5.1, 114.0, 115.4), ("BH", 25.5, 26.4, 50.3, 50.9),
    ("QA", 24.4, 26.2, 50.7, 51.7), ("KW", 28.5, 30.1, 46.5, 48.5), ("LB", 33.0, 34.7, 35.1, 36.7),
    ("PS", 31.2, 32.6, 34.2, 35.6), ("AE", 22.6, 26.1, 51.5, 56.4), ("JO", 29.2, 33.4, 34.9, 39.3),
    ("SY", 32.3, 37.3, 35.7, 42.4), ("OM", 16.6, 26.4, 52.0, 59.9), ("TN", 30.2, 37.6, 7.5, 11.6),
    ("YE", 12.1, 19.0, 42.5, 54.0), ("MY", 0.8, 7.4, 99.6, 119.3), ("MA", 27.6, 35.95, -13.2, -1.0),
    ("IQ", 29.0, 37.4, 38.8, 48.6), ("TR", 35.8, 42.1, 25.6, 44.8), ("EG", 22.0, 31.7, 24.7, 36.9),
    ("BD", 20.6, 26.7, 88.0, 92.7), ("FR", 41.3, 51.1, -5.2, 9.6), ("ES", 36.0, 43.8, -9.4, 3.4),
    ("PK", 23.6, 37.1, 60.9, 77.8), ("AF", 29.4, 38.5, 60.5, 74.9), ("SA", 16.3, 32.2, 34.5, 55.7),
    ("LY", 19.5, 33.2, 9.3, 25.2), ("SD", 8.7, 22.3, 21.8, 38.6), ("DZ", 19.0, 37.1, -8.7, 12.0),
    ("EC", -5.0, 1.5, -81.1, -75.2), ("CO", -4.2, 12.5, -79.0, -66.9), ("PE", -18.4, -0.04, -81.4, -68.7),
    ("ID", -11.0, 6.1, 95.0, 141.1), ("IN", 6.7, 35.5, 68.1, 97.4), ("MX", 14.5, 32.7, -118.4, -86.7),
    ("US", 24.5, 49.4, -125.0, -66.9), ("CA", 41.7, 83.1, -141.0, -52.6), ("RU", 41.2, 81.9, 27.3, 180.0),
]


def windows_region() -> str | None:
    """País configurado en Windows (Configuración → Hora e idioma → Región). None si no se sabe."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(10)
        if ctypes.windll.kernel32.GetUserDefaultGeoName(buf, 10) > 0 and len(buf.value) == 2:
            return buf.value.upper()
    except (OSError, AttributeError):
        pass
    return None


def country_at(lat: float, lon: float, fallback: str | None = None) -> str | None:
    """País aproximado de unas coordenadas (cajas propias, sin red); si no cae en ninguna, `fallback`."""
    for cc, la0, la1, lo0, lo1 in _BOXES:
        if la0 <= lat <= la1 and lo0 <= lon <= lo1:
            return cc
    return fallback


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


def prayer_times(city: City, d: date, shifts: dict[str, int] | None = None,
                 method: Method | None = None) -> dict[str, datetime]:
    """Horarios del día en la hora local de la ciudad. `shifts` ajusta minutos por oración.
    Sin `method`, el de siempre (Kemenag: 20° / 18°)."""
    m = method or method_by_key(DEFAULT_METHOD)
    decl, eqt = _sun(d)
    noon = (12 + city.tz - city.lng / 15 - eqt) % 24  # zona del PC muy distinta del sitio: mismo día local
    maghrib = noon + _hour_angle(SUN_ALTITUDE, city.lat, decl)
    hours = {
        "Subuh": noon - _hour_angle(m.fajr, city.lat, decl),
        "Dzuhur": noon,
        "Ashar": noon + _asr_angle(city.lat, decl, m.asr_factor),
        "Maghrib": maghrib,
        "Isya": maghrib + m.isha_min / 60 if m.isha_min else noon + _hour_angle(m.isha, city.lat, decl),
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
