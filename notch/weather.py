"""Clima de MET Norway (locationforecast 2.0 compact), con caché en disco y en un hilo aparte.

Condiciones de uso de api.met.no que se respetan:
- User-Agent identificable y genérico ("mi-notch/1.0"), sin datos personales.
- Coordenadas con 2 decimales (≈1 km): suficiente para el clima y no delata la casa.
- Se respeta `Expires` y se pregunta con `If-Modified-Since` (304 = sigue valiendo lo guardado).
- Como mucho una petición cada 30 minutos para el mismo sitio, también entre reinicios (la hora de la
  última petición se guarda en el disco). Decisión: si cambias de ciudad se puede pedir la nueva ya,
  pero nunca dos peticiones con menos de 60 s entre ellas.
- Sin red se muestra lo guardado; si no hay nada, un mensaje discreto.

Ubicación: Windows Geolocator (winrt) si está instalado y Windows lo permite; si no, la ciudad o las
coordenadas de Ajustes → Widgets. Nada de esto toca la interfaz: el hilo deja el resultado en
atributos que la interfaz lee cuando pinta.
"""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Callable

from . import prayer

API = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
USER_AGENT = "mi-notch/1.0"
MIN_INTERVAL = 30 * 60  # segundos entre peticiones para el mismo sitio
MIN_GAP = 60  # segundos entre dos peticiones cualesquiera
GEO_EVERY = 6 * 3600  # la ubicación de Windows se vuelve a preguntar cada 6 h

# fetch(url, headers) -> (código HTTP, cabeceras en minúsculas, cuerpo)
Fetch = Callable[[str, dict], tuple[int, dict, bytes]]
Locate = Callable[[], "tuple[float, float] | None"]


def round_coords(lat: float, lon: float) -> tuple[float, float]:
    return round(float(lat), 2), round(float(lon), 2)


def build_url(lat: float, lon: float) -> str:
    lat, lon = round_coords(lat, lon)
    return f"{API}?lat={lat:.2f}&lon={lon:.2f}"


# ---------------------------------------------------------------- datos


@dataclass(frozen=True)
class Point:
    time: datetime  # UTC
    temp: float | None
    symbol: str | None  # símbolo de la próxima hora (o de las próximas 6 h si no hay)
    t_max: float | None = None  # máx./mín. de las próximas 6 h (si la API las da)
    t_min: float | None = None


def _num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def parse_forecast(payload) -> list[Point]:
    """Serie de la respuesta compact. Ignora lo que no entiende; nunca lanza por datos raros."""
    out: list[Point] = []
    try:
        series = payload["properties"]["timeseries"]
    except (KeyError, TypeError):
        return out
    for item in series if isinstance(series, list) else []:
        try:
            t = datetime.fromisoformat(str(item["time"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        data = item.get("data") or {}
        details = ((data.get("instant") or {}).get("details") or {})
        symbol = None
        t_max = t_min = None
        for block in ("next_1_hours", "next_6_hours", "next_12_hours"):
            b = data.get(block) or {}
            if symbol is None:
                symbol = (b.get("summary") or {}).get("symbol_code")
            if block == "next_6_hours":
                d6 = b.get("details") or {}
                t_max, t_min = _num(d6.get("air_temperature_max")), _num(d6.get("air_temperature_min"))
        out.append(Point(t.astimezone(timezone.utc), _num(details.get("air_temperature")), symbol, t_max, t_min))
    out.sort(key=lambda p: p.time)
    return out


def condition(symbol: str | None) -> str:
    """Símbolo de MET (p. ej. "lightrainshowers_day") → icono propio:
    clear, clear-night, partly, partly-night, cloudy, rain, snow, storm, fog."""
    if not symbol:
        return "cloudy"
    s = symbol.lower()
    night = s.endswith("_night") or s.endswith("_polartwilight")
    if "thunder" in s:
        return "storm"
    if "snow" in s and "sleet" not in s and "rain" not in s:
        return "snow"
    if "rain" in s or "sleet" in s or "drizzle" in s:
        return "rain"
    if s.startswith("fog"):
        return "fog"
    if s.startswith("clearsky"):
        return "clear-night" if night else "clear"
    if s.startswith(("fair", "partlycloudy")):
        return "partly-night" if night else "partly"
    return "cloudy"


CONDITION_LABEL = {
    "clear": "Despejado", "clear-night": "Despejado", "partly": "Intervalos",
    "partly-night": "Intervalos", "cloudy": "Nublado", "rain": "Lluvia", "snow": "Nieve",
    "storm": "Tormenta", "fog": "Niebla",
}


@dataclass(frozen=True)
class Forecast:
    lat: float
    lon: float
    points: tuple[Point, ...]
    fetched: float  # time.time() de los datos

    def current(self, now: datetime) -> Point | None:
        """El punto de la hora en curso (el último que ya empezó); si todos son futuros, el primero."""
        now = now.astimezone(timezone.utc)
        past = [p for p in self.points if p.time <= now]
        if past and now - past[-1].time <= timedelta(hours=3):
            return past[-1]
        future = [p for p in self.points if p.time > now]
        return future[0] if future and future[0].time - now <= timedelta(hours=3) else None

    def day_range(self, now: datetime) -> tuple[float, float] | None:
        """(máx., mín.) del día local de `now`, con lo que queda de día (la API no da horas pasadas)."""
        local_day = now.astimezone().date()
        temps: list[float] = []
        for p in self.points:
            if p.time.astimezone().date() != local_day:
                continue
            if p.temp is not None:
                temps.append(p.temp)
            for v in (p.t_max, p.t_min):
                if v is not None and (p.time + timedelta(hours=3)).astimezone().date() == local_day:
                    temps.append(v)
        cur = self.current(now)
        if cur is not None and cur.temp is not None:
            temps.append(cur.temp)
        return (max(temps), min(temps)) if temps else None

    def hours(self, now: datetime, count: int = 4, step: int = 1) -> list[Point]:
        """Las próximas `count` horas en punto (cada `step` horas), sin la actual."""
        now = now.astimezone(timezone.utc)
        future = [p for p in self.points if p.time > now and p.temp is not None]
        out: list[Point] = []
        for p in future:
            if not out or (p.time - out[-1].time) >= timedelta(hours=step) - timedelta(minutes=1):
                out.append(p)
            if len(out) == count:
                break
        return out


# ---------------------------------------------------------------- color del cielo

SKY = {
    "night": (18, 32, 82),
    "dawn": (255, 138, 61),
    "day": (52, 140, 255),
    "dusk": (214, 92, 190),
    "gray": (128, 132, 142),
    "gray-night": (56, 60, 72),
}
CLOUD_MIX = {"clear": 0.0, "clear-night": 0.0, "partly": 0.3, "partly-night": 0.3, "cloudy": 0.75,
             "fog": 0.8, "rain": 0.7, "snow": 0.6, "storm": 0.65}


def _mix(a: tuple, b: tuple, t: float) -> tuple[float, float, float]:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return tuple(x + (y - x) * t for x, y in zip(a, b))  # type: ignore[return-value]


def _smooth(t: float) -> float:
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    return t * t * (3 - 2 * t)


def sun_hours(lat: float, lon: float, day: date, tz_hours: float) -> tuple[float, float]:
    """(salida, puesta) del sol en horas locales. Reutiliza el cálculo solar de prayer.py.
    Cerca de los polos (sol de medianoche o noche polar) el ángulo se recorta: día de 24 h o de 0 h."""
    decl, eqt = prayer._sun(day)
    noon = 12 + tz_hours - lon / 15 - eqt
    half = prayer._hour_angle(prayer.SUN_ALTITUDE, lat, decl)
    return noon - half, noon + half


def sky_color(hour: float, cond: str, sunrise: float = 6.0, sunset: float = 18.0) -> tuple[float, float, float]:
    """Color del cielo (RGB 0–255) para la hora local `hour` (decimal) y el estado del tiempo.

    Noche azul oscuro; amanecer naranja (±50 min de la salida); día azul; atardecer rosa/violeta
    (±50 min de la puesta). Nublado, lluvia o niebla lo llevan hacia el gris. Todo con transiciones
    continuas: el color nunca salta de golpe."""
    w = 50 / 60
    if hour < sunrise - w or hour > sunset + w:
        base = SKY["night"]
    elif hour < sunrise:  # noche → amanecer
        base = _mix(SKY["night"], SKY["dawn"], _smooth((hour - (sunrise - w)) / w))
    elif hour < sunrise + w:  # amanecer → día
        base = _mix(SKY["dawn"], SKY["day"], _smooth((hour - sunrise) / w))
    elif hour < sunset - w:
        base = SKY["day"]
    elif hour < sunset:  # día → atardecer
        base = _mix(SKY["day"], SKY["dusk"], _smooth((hour - (sunset - w)) / w))
    else:  # atardecer → noche
        base = _mix(SKY["dusk"], SKY["night"], _smooth((hour - sunset) / w))
    dark = _smooth((sunrise - hour) / w) if hour < sunrise else _smooth((hour - sunset) / w) if hour > sunset else 0.0
    gray = _mix(SKY["gray"], SKY["gray-night"], dark)
    return _mix(base, gray, CLOUD_MIX.get(cond, 0.5))


# ---------------------------------------------------------------- red y ubicación


def http_fetch(url: str, headers: dict) -> tuple[int, dict, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **headers})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:  # 304, 429, 5xx…: llegan como excepción
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, b""


def windows_location(timeout: float = 15.0) -> tuple[float, float] | None:
    """Ubicación de Windows (Geolocator de WinRT). None si falta el paquete, si Windows no da permiso
    o si tarda demasiado. Bloquea: llamar desde un hilo aparte."""
    try:
        import asyncio

        from winrt.windows.devices.geolocation import GeolocationAccessStatus, Geolocator
    except Exception:
        return None

    async def go():
        status = await Geolocator.request_access_async()
        if status != GeolocationAccessStatus.ALLOWED:
            return None
        loc = Geolocator()
        pos = await asyncio.wait_for(loc.get_geoposition_async(), timeout)
        p = pos.coordinate.point.position
        return float(p.latitude), float(p.longitude)

    try:
        return asyncio.run(go())
    except Exception:
        return None


def _http_date(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError, IndexError):
        return None


class WeatherService:
    """Guarda el último pronóstico en `cache_path` y lo renueva en segundo plano cuando toca.

    `fetch=None` (tests, sin sistema real): nunca se usa la red, solo la caché."""

    def __init__(self, cache_path: Path, fetch: Fetch | None = http_fetch, locate: Locate | None = windows_location,
                 clock: Callable[[], float] = time.time) -> None:
        self.path = cache_path
        self._fetch = fetch
        self._locate = locate
        self._clock = clock
        self._lock = threading.Lock()
        self._busy = False
        self._geo_busy = False
        self.error: str | None = None  # "offline" si la última petición falló
        self._cache = self._load()
        self.forecast: Forecast | None = self._forecast_from_cache()

    # ---- disco

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._cache, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    def _forecast_from_cache(self) -> Forecast | None:
        c = self._cache
        if "payload" not in c or "lat" not in c:
            return None
        points = parse_forecast(c["payload"])
        if not points:
            return None
        return Forecast(c["lat"], c["lon"], tuple(points), float(c.get("fetched", 0)))

    # ---- ubicación

    def geo(self) -> tuple[float, float] | None:
        g = self._cache.get("geo")
        return (g[0], g[1]) if isinstance(g, list) and len(g) >= 2 else None

    def locate_async(self) -> None:
        """Pide la ubicación de Windows en un hilo, como mucho cada GEO_EVERY."""
        if self._locate is None or self._geo_busy:
            return
        g = self._cache.get("geo")
        now = self._clock()
        last = float(self._cache.get("geo_tried", 0))
        if now - last < (GEO_EVERY if g else 30 * 60):
            return
        with self._lock:  # el hilo del clima puede estar guardando la caché a la vez
            self._cache["geo_tried"] = now
        self._geo_busy = True

        def job():
            try:
                pos = self._locate()
            except Exception:
                pos = None
            with self._lock:
                if pos is not None:
                    self._cache["geo"] = list(round_coords(*pos)) + [now]
                self._save()
                self._geo_busy = False

        threading.Thread(target=job, name="mi-notch-ubicacion", daemon=True).start()

    # ---- pronóstico

    def next_allowed(self, lat: float, lon: float) -> float:
        """Momento (time.time) a partir del cual se puede pedir el pronóstico de (lat, lon)."""
        lat, lon = round_coords(lat, lon)
        c = self._cache
        last = float(c.get("requested", -1e18))
        if (c.get("lat"), c.get("lon")) == (lat, lon) and "payload" in c:
            return max(last + MIN_INTERVAL, float(c.get("expires", 0)))
        if (c.get("req_lat"), c.get("req_lon")) == (lat, lon):
            return last + MIN_INTERVAL  # mismo sitio, la última vez falló: también 30 min
        return last + MIN_GAP

    def should_fetch(self, lat: float, lon: float) -> bool:
        return self._fetch is not None and not self._busy and self._clock() >= self.next_allowed(lat, lon)

    def refresh(self, lat: float, lon: float, sync: bool = False) -> bool:
        """Lanza la petición si toca. Devuelve True si se lanzó."""
        if not self.should_fetch(lat, lon):
            return False
        lat, lon = round_coords(lat, lon)
        self._busy = True
        same = (self._cache.get("lat"), self._cache.get("lon")) == (lat, lon) and "payload" in self._cache
        headers = {}
        if same and self._cache.get("last_modified"):
            headers["If-Modified-Since"] = self._cache["last_modified"]
        with self._lock:
            self._cache.update(requested=self._clock(), req_lat=lat, req_lon=lon)
        job = lambda: self._do(lat, lon, headers, same)  # noqa: E731
        if sync:
            job()
        else:
            threading.Thread(target=job, name="mi-notch-clima", daemon=True).start()
        return True

    def _do(self, lat: float, lon: float, headers: dict, same: bool) -> None:
        try:
            status, hdrs, body = self._fetch(build_url(lat, lon), headers)
        except (urllib.error.URLError, OSError, ValueError):
            status, hdrs, body = 0, {}, b""
        now = self._clock()
        with self._lock:
            expires = _http_date(hdrs.get("expires"))
            if status == 200:
                try:
                    payload = json.loads(body.decode("utf-8"))
                except ValueError:
                    payload = None
                if payload is not None and parse_forecast(payload):
                    self._cache.update(lat=lat, lon=lon, payload=payload, fetched=now,
                                       last_modified=hdrs.get("last-modified") or format_datetime(
                                           datetime.fromtimestamp(now, timezone.utc), usegmt=True))
                    self._cache["expires"] = expires or now + MIN_INTERVAL
                    self.forecast = self._forecast_from_cache()
                    self.error = None
                else:
                    self.error = "offline"
            elif status == 304 and same:  # sin cambios: lo guardado sigue valiendo
                self._cache["expires"] = expires or now + MIN_INTERVAL
                self._cache["fetched"] = now
                self.forecast = self._forecast_from_cache()
                self.error = None
            else:
                self.error = "offline"
            self._save()
            self._busy = False


def resolve_location(settings, service: WeatherService | None) -> tuple[float, float, str] | None:
    """(lat, lon, nombre) según los ajustes. "auto": Windows; si no hay, las coordenadas propias."""
    city = settings.weather_city
    custom = (settings.weather_lat, settings.weather_lon)
    has_custom = custom != (0.0, 0.0)
    if city == "auto":
        g = service.geo() if service is not None else None
        if g is not None:
            return g[0], g[1], "Tu ubicación"
        return (*custom, "Coordenadas") if has_custom else None
    if city == "custom":
        return (*custom, "Coordenadas") if has_custom else None
    c = next((c for c in prayer.CITIES if c.name == city), None)
    if c is None:
        return None
    return c.lat, c.lng, c.name


def local_tz_hours(now: datetime | None = None) -> float:
    off = (now or datetime.now()).astimezone().utcoffset()
    return off.total_seconds() / 3600 if off else 0.0


def fmt_temp(v: float | None) -> str:
    if v is None or math.isnan(v):
        return "–"
    r = round(v)
    return f"{0 if r == 0 else r}°"  # sin "-0°"
