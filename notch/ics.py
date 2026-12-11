"""Calendario por URL iCal (la "dirección secreta en formato iCal" de Google Calendar o cualquier .ics).

Sin OAuth: se descarga la URL en un hilo aparte cada 15 minutos y se guarda una copia local.
Parser propio y tolerante:
- VEVENT con DTSTART/DTEND (o DURATION), en UTC ("Z"), con TZID o flotantes; eventos de todo el día.
- RRULE básicas: DAILY, WEEKLY, MONTHLY y YEARLY con INTERVAL, COUNT, UNTIL, BYDAY y BYMONTHDAY.
- EXDATE, instancias movidas (RECURRENCE-ID) y canceladas.
- Zonas horarias: las VTIMEZONE del propio archivo; si falta, zoneinfo (si Windows tiene la base) o una
  tabla propia de las zonas más comunes; si no se conoce, hora local.

La URL es secreta (quien la tenga ve el calendario): nunca se escribe en registros ni en la caché.
"""

from __future__ import annotations

import calendar as _cal
import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

REFRESH_EVERY = 15 * 60
MAX_BYTES = 10_000_000
USER_AGENT = "mi-notch/1.0"
PAST_DAYS = 40  # ventana de eventos que se calculan alrededor de hoy
FUTURE_DAYS = 70
MAX_STEPS = 20000  # tope de vueltas al expandir una regla (reglas raras o infinitas)
WEEKDAYS = ["MO", "TU", "WE", "TH", "FR", "SA", "SU"]


# ---------------------------------------------------------------- líneas y componentes


def unfold(text: str) -> list[str]:
    """Une las líneas partidas (las que empiezan con espacio o tabulador continúan la anterior)."""
    out: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and out:
            out[-1] += raw[1:]
        elif raw.strip():
            out.append(raw)
    return out


def parse_line(line: str) -> tuple[str, dict[str, str], str]:
    """'DTSTART;TZID="America/X":2026…' → ('DTSTART', {'TZID': 'America/X'}, '2026…')."""
    i, quoted = 0, False
    while i < len(line):
        c = line[i]
        if c == '"':
            quoted = not quoted
        elif c == ":" and not quoted:
            break
        i += 1
    head, value = line[:i], line[i + 1:]
    parts, cur, quoted = [], "", False
    for c in head:
        if c == '"':
            quoted = not quoted
            continue
        if c == ";" and not quoted:
            parts.append(cur)
            cur = ""
        else:
            cur += c
    parts.append(cur)
    params = {}
    for p in parts[1:]:
        k, _, v = p.partition("=")
        params[k.strip().upper()] = v.strip()
    return parts[0].strip().upper(), params, value


def unescape(v: str) -> str:
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


@dataclass
class Component:
    name: str
    props: list[tuple[str, dict, str]] = field(default_factory=list)
    children: list["Component"] = field(default_factory=list)

    def get(self, name: str) -> tuple[dict, str] | None:
        for n, params, v in self.props:
            if n == name:
                return params, v
        return None

    def all(self, name: str) -> list[tuple[dict, str]]:
        return [(params, v) for n, params, v in self.props if n == name]


def parse_components(text: str) -> list[Component]:
    root = Component("ROOT")
    stack = [root]
    for line in unfold(text):
        name, params, value = parse_line(line)
        if name == "BEGIN":
            c = Component(value.strip().upper())
            stack[-1].children.append(c)
            stack.append(c)
        elif name == "END":
            if len(stack) > 1:
                stack.pop()
        else:
            stack[-1].props.append((name, params, value))
    return root.children


# ---------------------------------------------------------------- fechas y zonas


def parse_rrule(value: str) -> dict[str, str]:
    out = {}
    for part in value.split(";"):
        k, _, v = part.partition("=")
        if k:
            out[k.strip().upper()] = v.strip().upper()
    return out


def parse_dt(value: str) -> tuple[datetime | date, bool]:
    """'20261120T100000Z' → (datetime aware UTC, False); '20261120T100000' → (naive, False);
    '20261120' → (date, True). Lanza ValueError si no se entiende."""
    v = value.strip()
    if re.fullmatch(r"\d{8}", v):
        return date(int(v[:4]), int(v[4:6]), int(v[6:8])), True
    m = re.fullmatch(r"(\d{8})T(\d{2})(\d{2})(\d{2})?(Z?)", v, re.I)
    if not m:
        raise ValueError(v)
    d = m.group(1)
    dt = datetime(int(d[:4]), int(d[4:6]), int(d[6:8]), int(m.group(2)), int(m.group(3)), int(m.group(4) or 0))
    return (dt.replace(tzinfo=timezone.utc) if m.group(5) else dt), False


def parse_offset(v: str) -> timedelta:
    m = re.fullmatch(r"([+-])(\d{2})(\d{2})(\d{2})?", v.strip())
    if not m:
        raise ValueError(v)
    sign = -1 if m.group(1) == "-" else 1
    return sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3)), seconds=int(m.group(4) or 0))


def parse_duration(v: str) -> timedelta | None:
    m = re.fullmatch(r"([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", v.strip())
    if not m:
        return None
    w, d, h, mi, s = (int(x or 0) for x in m.groups()[1:])
    td = timedelta(weeks=w, days=d, hours=h, minutes=mi, seconds=s)
    return -td if m.group(1) == "-" else td


class Zone:
    """Zona horaria: hora de pared → desfase UTC."""

    def utcoffset(self, wall: datetime) -> timedelta:  # pragma: no cover - interfaz
        raise NotImplementedError

    def to_utc(self, wall: datetime) -> datetime:
        return (wall - self.utcoffset(wall)).replace(tzinfo=timezone.utc)


class FixedZone(Zone):
    def __init__(self, hours: float) -> None:
        self.off = timedelta(hours=hours)

    def utcoffset(self, wall: datetime) -> timedelta:
        return self.off


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date | None:
    """n-ésimo `weekday` (0 = lunes) del mes; n < 0 cuenta desde el final."""
    days = _cal.monthrange(year, month)[1]
    hits = [d for d in range(1, days + 1) if date(year, month, d).weekday() == weekday]
    if not hits or n == 0 or abs(n) > len(hits):
        return None
    return date(year, month, hits[n - 1] if n > 0 else hits[n])


class RuleZone(Zone):
    """Zona con horario de verano por reglas fijas (tabla propia, para cuando no hay VTIMEZONE)."""

    def __init__(self, std: float, dst: float, start: tuple, end: tuple, utc_switch: bool) -> None:
        # start/end: (mes, n-ésimo, día de la semana, hora)
        self.std, self.dst, self.start, self.end, self.utc_switch = std, dst, start, end, utc_switch

    def _edge(self, year: int, rule: tuple, before: float) -> datetime:
        month, n, wd, hour = rule
        d = _nth_weekday(year, month, wd, n)
        edge = datetime(d.year, d.month, d.day) + timedelta(hours=hour)
        return edge + timedelta(hours=before) if self.utc_switch else edge

    def utcoffset(self, wall: datetime) -> timedelta:
        on = self._edge(wall.year, self.start, self.std)
        off = self._edge(wall.year, self.end, self.dst)
        return timedelta(hours=self.dst if on <= wall < off else self.std)


_EU = ((3, -1, 6, 1), (10, -1, 6, 1))
_US = ((3, 2, 6, 2), (11, 1, 6, 2))
BUILTIN: dict[str, Zone] = {}
for _n, _h in {
    "UTC": 0, "Etc/UTC": 0, "GMT": 0, "Etc/GMT": 0, "America/Guayaquil": -5, "America/Bogota": -5,
    "America/Lima": -5, "America/Panama": -5, "America/Caracas": -4, "America/La_Paz": -4,
    "America/Argentina/Buenos_Aires": -3, "America/Buenos_Aires": -3, "America/Sao_Paulo": -3,
    "America/Montevideo": -3, "America/Mexico_City": -6, "America/Guatemala": -6, "America/Costa_Rica": -6,
    "America/El_Salvador": -6, "America/Tegucigalpa": -6, "America/Managua": -6, "America/Phoenix": -7,
    "Pacific/Galapagos": -6, "Asia/Jakarta": 7, "Asia/Pontianak": 7, "Asia/Makassar": 8, "Asia/Jayapura": 9,
    "Asia/Kuala_Lumpur": 8, "Asia/Singapore": 8, "Asia/Manila": 8, "Asia/Shanghai": 8, "Asia/Hong_Kong": 8,
    "Asia/Taipei": 8, "Asia/Tokyo": 9, "Asia/Seoul": 9, "Asia/Kolkata": 5.5, "Asia/Calcutta": 5.5,
    "Asia/Karachi": 5, "Asia/Dhaka": 6, "Asia/Bangkok": 7, "Asia/Ho_Chi_Minh": 7, "Asia/Dubai": 4,
    "Asia/Riyadh": 3, "Asia/Qatar": 3, "Asia/Kuwait": 3, "Europe/Istanbul": 3, "Europe/Moscow": 3,
    "Africa/Nairobi": 3, "Africa/Lagos": 1, "Africa/Johannesburg": 2, "Australia/Brisbane": 10,
}.items():
    BUILTIN[_n] = FixedZone(_h)
for _n, (_s, _d) in {"Europe/London": (0, 1), "Europe/Lisbon": (0, 1), "Europe/Dublin": (0, 1),
                     "Europe/Athens": (2, 3), "Europe/Helsinki": (2, 3), "Europe/Kiev": (2, 3),
                     "Europe/Kyiv": (2, 3), "Europe/Bucharest": (2, 3)}.items():
    BUILTIN[_n] = RuleZone(_s, _d, *_EU, utc_switch=True)
for _n in ("Madrid", "Paris", "Berlin", "Rome", "Amsterdam", "Brussels", "Vienna", "Stockholm", "Oslo",
           "Copenhagen", "Warsaw", "Prague", "Zurich", "Budapest", "Belgrade"):
    BUILTIN[f"Europe/{_n}"] = RuleZone(1, 2, *_EU, utc_switch=True)
for _n, (_s, _d) in {"America/New_York": (-5, -4), "America/Toronto": (-5, -4), "America/Chicago": (-6, -5),
                     "America/Denver": (-7, -6), "America/Los_Angeles": (-8, -7),
                     "America/Vancouver": (-8, -7)}.items():
    BUILTIN[_n] = RuleZone(_s, _d, *_US, utc_switch=False)


class VZone(Zone):
    """Zona definida por un VTIMEZONE del archivo (observancias STANDARD/DAYLIGHT)."""

    def __init__(self, comp: Component) -> None:
        self.obs: list[tuple[datetime, timedelta, dict]] = []  # (inicio, desfase, regla)
        for child in comp.children:
            if child.name not in ("STANDARD", "DAYLIGHT"):
                continue
            try:
                start = parse_dt(child.get("DTSTART")[1])[0]
                off = parse_offset(child.get("TZOFFSETTO")[1])
            except (TypeError, ValueError):
                continue
            if isinstance(start, datetime):
                start = start.replace(tzinfo=None)
            else:
                start = datetime(start.year, start.month, start.day)
            rule = parse_rrule(child.get("RRULE")[1]) if child.get("RRULE") else {}
            self.obs.append((start, off, rule))
            for params, v in child.all("RDATE"):
                for part in v.split(","):
                    try:
                        rd = parse_dt(part)[0]
                    except ValueError:
                        continue
                    if isinstance(rd, datetime):
                        self.obs.append((rd.replace(tzinfo=None), off, {}))

    def _onsets(self, year: int):
        for start, off, rule in self.obs:
            if not rule:
                if start.year <= year:
                    yield start, off
                continue
            if start.year > year:
                continue
            month = int(rule.get("BYMONTH", start.month).split(",")[0])
            day = None
            byday = rule.get("BYDAY", "")
            m = re.fullmatch(r"([+-]?\d+)?([A-Z]{2})", byday.split(",")[0]) if byday else None
            if m and m.group(2) in WEEKDAYS:
                n = int(m.group(1) or 1)
                day = _nth_weekday(year, month, WEEKDAYS.index(m.group(2)), n)
            elif rule.get("BYMONTHDAY"):
                try:
                    day = date(year, month, int(rule["BYMONTHDAY"].split(",")[0]))
                except ValueError:
                    day = None
            else:
                try:
                    day = date(year, month, start.day)
                except ValueError:
                    day = None
            until = rule.get("UNTIL")
            if day is None:
                continue
            onset = datetime(day.year, day.month, day.day, start.hour, start.minute, start.second)
            if until:
                try:
                    u = parse_dt(until)[0]
                    u = u.replace(tzinfo=None) if isinstance(u, datetime) else datetime(u.year, u.month, u.day, 23, 59)
                    if onset > u:
                        continue
                except ValueError:
                    pass
            yield onset, off

    def utcoffset(self, wall: datetime) -> timedelta:
        best = None
        for year in (wall.year - 1, wall.year):
            for onset, off in self._onsets(year):
                if onset <= wall and (best is None or onset > best[0]):
                    best = (onset, off)
        if best is None:
            return min(self.obs, key=lambda o: o[0])[1] if self.obs else timedelta(0)
        return best[1]


class LocalZone(Zone):
    """Hora flotante o zona desconocida: la del PC."""

    def to_utc(self, wall: datetime) -> datetime:
        return wall.astimezone().astimezone(timezone.utc)

    def utcoffset(self, wall: datetime) -> timedelta:
        return wall.astimezone().utcoffset() or timedelta(0)


def zone_for(tzid: str | None, vzones: dict[str, Zone]) -> Zone:
    if not tzid:
        return LocalZone()
    tzid = tzid.strip().strip('"')
    if tzid in vzones:
        return vzones[tzid]
    if tzid in BUILTIN:
        return BUILTIN[tzid]
    try:
        from zoneinfo import ZoneInfo

        zi = ZoneInfo(tzid)

        class _ZI(Zone):
            def utcoffset(self, wall: datetime) -> timedelta:
                return wall.replace(tzinfo=zi).utcoffset() or timedelta(0)

        return _ZI()
    except Exception:
        return LocalZone()


# ---------------------------------------------------------------- eventos


@dataclass(frozen=True)
class CalEvent:
    title: str
    start: datetime  # hora local del PC, sin zona (como las tareas)
    end: datetime
    all_day: bool = False
    location: str = ""
    uid: str = ""

    def on(self, d: date) -> bool:
        """¿Ocupa algo del día `d`?"""
        day0 = datetime(d.year, d.month, d.day)
        day1 = day0 + timedelta(days=1)
        return self.start < day1 and (self.end > day0 or (self.end == self.start and self.start >= day0))


@dataclass
class _Raw:
    uid: str
    title: str
    location: str
    start: datetime | date
    all_day: bool
    zone: Zone
    duration: timedelta
    rule: dict
    exdates: list
    recurrence_id: object = None
    cancelled: bool = False


def _wall(v: datetime | date) -> datetime:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None)
    return datetime(v.year, v.month, v.day)


def _instant(v: datetime | date, all_day: bool, zone: Zone):
    """Clave para comparar ocurrencias: fecha (todo el día) o instante UTC."""
    if all_day or not isinstance(v, datetime):
        return v if not isinstance(v, datetime) else v.date()
    if v.tzinfo is not None:
        return v.astimezone(timezone.utc)
    return zone.to_utc(v)


def _read_dt(prop, vzones) -> tuple[datetime | date, bool, Zone]:
    params, value = prop
    v, is_date = parse_dt(value)
    if params.get("VALUE", "").upper() == "DATE" and isinstance(v, datetime):
        v, is_date = v.date(), True
    zone = BUILTIN["UTC"] if isinstance(v, datetime) and v.tzinfo else zone_for(params.get("TZID"), vzones)
    return v, is_date, zone


def _raw_events(comps: list[Component]) -> list[_Raw]:
    cals = [c for c in comps if c.name == "VCALENDAR"] or [Component("VCALENDAR", children=comps)]
    out: list[_Raw] = []
    for cal in cals:
        vzones: dict[str, Zone] = {}
        for c in cal.children:
            if c.name == "VTIMEZONE" and c.get("TZID"):
                vz = VZone(c)
                if vz.obs:
                    vzones[c.get("TZID")[1].strip()] = vz
        default_tz = cal.get("X-WR-TIMEZONE")
        for c in cal.children:
            if c.name != "VEVENT" or c.get("DTSTART") is None:
                continue
            try:
                params, value = c.get("DTSTART")
                if not params.get("TZID") and default_tz and not value.strip().upper().endswith("Z") \
                        and "T" in value.upper():
                    params = {**params, "TZID": default_tz[1]}  # flotante: la zona del calendario
                start, all_day, zone = _read_dt((params, value), vzones)
                end_prop = c.get("DTEND")
                if end_prop is not None:
                    end, _, end_zone = _read_dt(end_prop, vzones)
                    if all_day:
                        dur = timedelta(days=max(1, (_wall(end) - _wall(start)).days))
                    else:
                        dur = _instant(end, False, end_zone) - _instant(start, False, zone) \
                            if isinstance(end, datetime) else _wall(end) - _wall(start)
                elif c.get("DURATION") is not None:
                    dur = parse_duration(c.get("DURATION")[1]) or timedelta(0)
                else:
                    dur = timedelta(days=1) if all_day else timedelta(0)
                if dur < timedelta(0):
                    dur = timedelta(0)
                exdates = []
                for ep, ev in c.all("EXDATE"):
                    for part in ev.split(","):
                        try:
                            x, x_date, xz = _read_dt((ep, part), vzones)
                        except ValueError:
                            continue
                        exdates.append(_instant(x, all_day or x_date, xz))
                rid = None
                if c.get("RECURRENCE-ID") is not None:
                    r, r_date, rz = _read_dt(c.get("RECURRENCE-ID"), vzones)
                    rid = _instant(r, all_day or r_date, rz)
                rule = parse_rrule(c.get("RRULE")[1]) if c.get("RRULE") else {}
                status = (c.get("STATUS") or ({}, ""))[1].strip().upper()
                out.append(_Raw(
                    uid=(c.get("UID") or ({}, ""))[1].strip(),
                    title=unescape((c.get("SUMMARY") or ({}, ""))[1]).strip() or "(Sin título)",
                    location=unescape((c.get("LOCATION") or ({}, ""))[1]).strip(),
                    start=start, all_day=all_day, zone=zone, duration=dur, rule=rule, exdates=exdates,
                    recurrence_id=rid, cancelled=status == "CANCELLED"))
            except (ValueError, TypeError, IndexError, OverflowError):
                continue
    return out


def _byday(rule: dict) -> list[tuple[int, int]]:
    """'MO,2TU,-1FR' → [(0, 0), (1, 2), (4, -1)] (día, n-ésimo; 0 = todos)."""
    out = []
    for part in rule.get("BYDAY", "").split(","):
        m = re.fullmatch(r"([+-]?\d+)?([A-Z]{2})", part.strip())
        if m and m.group(2) in WEEKDAYS:
            out.append((WEEKDAYS.index(m.group(2)), int(m.group(1) or 0)))
    return out


def _ints(rule: dict, key: str) -> list[int]:
    out = []
    for part in rule.get(key, "").split(","):
        try:
            out.append(int(part))
        except ValueError:
            pass
    return out


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    m = month - 1 + n
    return year + m // 12, m % 12 + 1


def _month_days(year: int, month: int, rule: dict, dtstart: datetime) -> list[int]:
    days_in = _cal.monthrange(year, month)[1]
    if rule.get("BYMONTHDAY"):
        out = []
        for d in _ints(rule, "BYMONTHDAY"):
            d = d if d > 0 else days_in + 1 + d
            if 1 <= d <= days_in:
                out.append(d)
        return sorted(set(out))
    byday = _byday(rule)
    if byday:
        out = []
        for wd, n in byday:
            if n == 0:
                out += [d for d in range(1, days_in + 1) if date(year, month, d).weekday() == wd]
            else:
                hit = _nth_weekday(year, month, wd, n)
                if hit:
                    out.append(hit.day)
        days = sorted(set(out))
        pos = _ints(rule, "BYSETPOS")
        if pos and days:
            days = sorted({days[p - 1 if p > 0 else p] for p in pos if -len(days) <= p <= len(days) and p != 0})
        return days
    return [dtstart.day] if dtstart.day <= days_in else []


def _walls(dtstart: datetime, rule: dict):
    """Ocurrencias (hora de pared) de la regla, en orden, empezando por DTSTART."""
    freq = rule.get("FREQ", "")
    interval = max(1, int(rule.get("INTERVAL", "1") or 1)) if rule.get("INTERVAL", "1").isdigit() else 1
    t = dtstart.time()
    if freq == "DAILY":
        allowed = {wd for wd, _ in _byday(rule)}
        months = set(_ints(rule, "BYMONTH"))
        d = dtstart
        for _ in range(MAX_STEPS):
            if (not allowed or d.weekday() in allowed) and (not months or d.month in months):
                yield d
            d += timedelta(days=interval)
    elif freq == "WEEKLY":
        wkst = WEEKDAYS.index(rule.get("WKST", "MO")) if rule.get("WKST", "MO") in WEEKDAYS else 0
        days = sorted({wd for wd, _ in _byday(rule)} or {dtstart.weekday()}, key=lambda wd: (wd - wkst) % 7)
        week0 = dtstart.date() - timedelta(days=(dtstart.weekday() - wkst) % 7)
        for n in range(MAX_STEPS):
            base = week0 + timedelta(weeks=n * interval)
            for wd in days:
                d = base + timedelta(days=(wd - wkst) % 7)
                if d >= dtstart.date():
                    yield datetime.combine(d, t)
    elif freq == "MONTHLY":
        for n in range(MAX_STEPS // 10):
            y, m = _add_months(dtstart.year, dtstart.month, n * interval)
            if y > 9000:
                return
            for day in _month_days(y, m, rule, dtstart):
                d = datetime(y, m, day, t.hour, t.minute, t.second)
                if d >= dtstart:
                    yield d
    elif freq == "YEARLY":
        months = _ints(rule, "BYMONTH") or [dtstart.month]
        for n in range(MAX_STEPS // 10):
            y = dtstart.year + n * interval
            if y > 9000:
                return
            for m in sorted(months):
                sub = dict(rule)
                if not rule.get("BYDAY") and not rule.get("BYMONTHDAY"):
                    sub["BYMONTHDAY"] = str(dtstart.day)
                for day in _month_days(y, m, sub, dtstart):
                    d = datetime(y, m, day, t.hour, t.minute, t.second)
                    if d >= dtstart:
                        yield d
    else:
        yield dtstart


def _to_local(utc: datetime) -> datetime:
    return utc.astimezone().replace(tzinfo=None)


def expand(raws: list[_Raw], start: datetime, end: datetime) -> list[CalEvent]:
    """Eventos (con repeticiones) que tocan [start, end) en hora local del PC."""
    overrides = {(r.uid, r.recurrence_id) for r in raws if r.recurrence_id is not None}
    out: list[CalEvent] = []
    for r in raws:
        if r.cancelled:
            continue

        def add(wall: datetime) -> bool:
            """Añade la ocurrencia que empieza en `wall`. False si ya pasó del final de la ventana."""
            if r.all_day:
                s = wall
                e = wall + r.duration
            else:
                s = _to_local(r.zone.to_utc(wall) if wall.tzinfo is None else wall.astimezone(timezone.utc))
                e = s + r.duration
            if s >= end:
                return False
            if e > start or (e == s and s >= start):
                out.append(CalEvent(r.title, s, e, r.all_day, r.location, r.uid))
            return True

        first = r.start if isinstance(r.start, datetime) else _wall(r.start)
        if not r.rule or r.recurrence_id is not None:
            add(first)
            continue
        wall0 = first.replace(tzinfo=None) if first.tzinfo else first
        utc_rule = first.tzinfo is not None
        count = int(r.rule["COUNT"]) if r.rule.get("COUNT", "").isdigit() else None
        until = None
        if r.rule.get("UNTIL"):
            try:
                until = parse_dt(r.rule["UNTIL"])[0]
            except ValueError:
                until = None
        n = 0
        for wall in _walls(wall0, r.rule):
            n += 1
            if count is not None and n > count:
                break
            occ = wall.replace(tzinfo=timezone.utc) if utc_rule else wall
            key = _instant(occ if not r.all_day else wall.date(), r.all_day, r.zone)
            if until is not None:
                if isinstance(until, datetime) and until.tzinfo is not None and not r.all_day:
                    if key > until:
                        break
                elif isinstance(until, datetime):
                    if wall > until.replace(tzinfo=None):
                        break
                elif wall.date() > until:
                    break
            if key in r.exdates or (r.uid, key) in overrides:
                continue
            if not add(occ):
                break
    out.sort(key=lambda e: (e.start, not e.all_day, e.title))
    return out


def parse_ics(text: str, now: datetime | None = None, past_days: int = PAST_DAYS,
              future_days: int = FUTURE_DAYS) -> list[CalEvent]:
    """Texto .ics → eventos alrededor de `now` (hora local)."""
    now = now or datetime.now()
    day0 = datetime(now.year, now.month, now.day)
    return expand(_raw_events(parse_components(text)), day0 - timedelta(days=past_days),
                  day0 + timedelta(days=future_days))


# ---------------------------------------------------------------- consultas para la interfaz


def events_on(events: list[CalEvent], d: date) -> list[CalEvent]:
    return [e for e in events if e.on(d)]


def event_days(events: list[CalEvent]) -> dict[date, int]:
    out: dict[date, int] = {}
    for e in events:
        d = e.start.date()
        last = (e.end - timedelta(seconds=1)).date() if e.end > e.start else d
        while d <= last:
            out[d] = out.get(d, 0) + 1
            d += timedelta(days=1)
    return out


def next_event(events: list[CalEvent], now: datetime) -> CalEvent | None:
    upcoming = [e for e in events if not e.all_day and e.start >= now]
    return min(upcoming, key=lambda e: e.start) if upcoming else None


def due_reminders(events: list[CalEvent], now: datetime, minutes: int, sent: set) -> list[CalEvent]:
    """Eventos con hora que empiezan dentro de `minutes`. Cada uno avisa una sola vez."""
    if minutes <= 0:
        return []
    out = []
    for e in events:
        if e.all_day or not (e.start - timedelta(minutes=minutes) <= now < e.start):
            continue
        key = (e.uid or e.title, e.start)
        if key not in sent:
            sent.add(key)
            out.append(e)
    return out


# ---------------------------------------------------------------- descarga y caché

Fetch = Callable[[str], tuple[int, bytes]]


def normalize_url(url: str) -> str:
    u = url.strip()
    if u.lower().startswith("webcal://"):
        u = "https://" + u[9:]
    return u


def valid_url(url: str) -> bool:
    return bool(re.match(r"^https?://[^\s/]+/\S*$", normalize_url(url), re.I))


def http_get(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/calendar, */*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, r.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        return e.code, b""


def url_hash(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode("utf-8")).hexdigest()[:16]


class CalendarService:
    """Descarga la URL iCal cada 15 min en un hilo y calcula los eventos también en un hilo.
    La interfaz solo lee `events`, `error` y `fetched`. En la caché se guarda el .ics y un resumen
    de la URL (hash), nunca la URL."""

    def __init__(self, path: Path, fetch: Fetch | None = http_get, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self.busy = False
        self.error: str | None = None
        self.events: list[CalEvent] = []
        self._expanded_day: date | None = None
        self._cache = self._load()
        self._url_key = self._cache.get("url_hash")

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

    @property
    def fetched(self) -> float:
        return float(self._cache.get("fetched", 0) or 0)

    def forget(self) -> None:
        """Sin URL: se borran la caché y los eventos."""
        with self._lock:
            self._cache = {}
            self.events = []
            self.error = None
            self._expanded_day = None
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass

    def tick(self, url: str, today: date | None = None, sync: bool = False) -> None:
        """Llamar a menudo (barato). Descarga si toca y recalcula los eventos al cambiar de día."""
        url = normalize_url(url or "")
        if not url:
            if self._cache or self.events:
                self.forget()
            return
        key = url_hash(url)
        if self._cache.get("url_hash") not in (None, key):
            self.forget()  # otra URL: lo guardado era de otro calendario
        today = today or date.today()
        if self._cache.get("ics") and self._expanded_day != today and not self.busy:
            self._expanded_day = today
            self._start(lambda: self._expand(self._cache.get("ics", "")), sync)
        last = float(self._cache.get("requested", -1e18) or -1e18)
        if self._fetch is not None and not self.busy and self._clock() - last >= REFRESH_EVERY:
            with self._lock:
                self._cache["requested"] = self._clock()
                self._cache["url_hash"] = key
            self._start(lambda: self._download(url, key), sync)

    def refresh_now(self, url: str, sync: bool = False) -> None:
        with self._lock:
            self._cache["requested"] = -1e18
        self.tick(url, sync=sync)

    def _start(self, job, sync: bool) -> None:
        self.busy = True

        def run():
            try:
                job()
            finally:
                self.busy = False

        if sync:
            run()
        else:
            threading.Thread(target=run, name="mi-notch-calendario", daemon=True).start()

    def _expand(self, text: str) -> None:
        try:
            events = parse_ics(text)
        except Exception:  # noqa: BLE001 — un archivo raro no debe tumbar la app
            events = []
        with self._lock:
            self.events = events

    def _download(self, url: str, key: str) -> None:
        try:
            status, body = self._fetch(url)
        except (urllib.error.URLError, OSError, ValueError):
            status, body = 0, b""
        if status == 200 and len(body) <= MAX_BYTES:
            text = body.decode("utf-8", errors="replace")
            if "BEGIN:VCALENDAR" not in text.upper():
                self.error = "No es un calendario iCal"
            else:
                self._expand(text)
                with self._lock:
                    self._cache.update(ics=text, fetched=self._clock(), url_hash=key)
                    self._expanded_day = date.today()
                    self.error = None
        elif status in (401, 403, 404):
            self.error = f"La URL no da acceso al calendario ({status})"
        elif status:
            self.error = f"El servidor respondió {status}"
        else:
            self.error = "Sin conexión"
        with self._lock:
            self._save()
