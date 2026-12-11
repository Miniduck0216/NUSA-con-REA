"""Cálculo rápido y divisas, sin Gemini y sin eval.

- Aritmética: + - * / ^ % y paréntesis, decimales con coma o con punto. Se convierte el texto a una
  expresión de Python solo para que `ast` la trocee; después se recorre el árbol a mano y únicamente
  se aceptan números y esas operaciones. Nada se ejecuta: no hay nombres, llamadas ni atributos.
- Divisas: "100usd to idr", "100 usd a eur", "50€ en usd". Tasas de open.er-api.com (sin clave),
  guardadas en disco; como mucho una petición cada 12 h y, si falla, lo último guardado.
"""

from __future__ import annotations

import ast
import json
import math
import operator
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

MAX_LEN = 200
MAX_POW = 1000  # exponentes más grandes no tienen sentido aquí y podrían colgar el hilo
MAX_ABS = 1e300


class CalcError(ValueError):
    """Error con un mensaje corto en español para mostrar tal cual."""


# ---------------------------------------------------------------- números

_NUM = re.compile(r"\d[\d.,]*")


def _normalize_number(tok: str) -> str:
    """'1,5' → '1.5'; '1.234,5' → '1234.5'; '1,234.5' → '1234.5'; '1.000.000' → '1000000'."""
    tok = tok.rstrip(".,") if tok[-1] in ".," and len(tok) > 1 else tok
    has_dot, has_comma = "." in tok, "," in tok
    if has_dot and has_comma:
        dec = "." if tok.rfind(".") > tok.rfind(",") else ","
        grp = "," if dec == "." else "."
        tok = tok.replace(grp, "").replace(dec, ".")
    elif has_comma:
        tok = tok.replace(",", ".") if tok.count(",") == 1 else tok.replace(",", "")
    elif tok.count(".") > 1:
        tok = tok.replace(".", "")
    return tok


def uses_comma(text: str) -> bool:
    """¿Escribió el usuario decimales con coma? Así se le responde con el mismo estilo."""
    for tok in _NUM.findall(text):
        if "," in tok and ("." not in tok or tok.rfind(",") > tok.rfind(".")) and tok.count(",") == 1:
            return True
    return False


# ---------------------------------------------------------------- expresiones

_ALLOWED_CHARS = re.compile(r"^[\d\s.,+\-*/^%()×÷x·−]*$")
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod}


def _to_python(expr: str) -> str:
    s = expr.strip()
    s = s.replace("×", "*").replace("·", "*").replace("÷", "/").replace("−", "-")
    s = re.sub(r"(?<=[\d)\s])x(?=[\s\d(])", "*", s)  # "3 x 4" → 3 * 4
    if not _ALLOWED_CHARS.match(s) or "x" in s:
        raise CalcError("Solo números y + - * / ^ % ( )")
    s = _NUM.sub(lambda m: _normalize_number(m.group(0)), s)
    if "**" in s:
        raise CalcError("Usa ^ para potencias")
    s = s.replace("^", "**")
    # "%" al final de un número o paréntesis y sin nada detrás que opere: porcentaje (÷ 100).
    s = re.sub(r"%(?=\s*(?:$|[+\-*/)]))", "/100", s)
    return s


def _eval(node) -> float:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _eval(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, (ast.Div, ast.Mod)) and b == 0:
            raise CalcError("No se puede dividir entre 0")
        if isinstance(node.op, ast.Pow) and (abs(b) > MAX_POW or (a == 0 and b < 0)):
            raise CalcError("Potencia fuera de rango")
        try:
            v = _BIN[type(node.op)](a, b)
        except (OverflowError, ZeroDivisionError):
            raise CalcError("Resultado fuera de rango") from None
        if isinstance(v, complex):
            raise CalcError("Resultado no real")
        if math.isnan(v) or abs(v) > MAX_ABS:
            raise CalcError("Resultado fuera de rango")
        return v
    raise CalcError("Expresión no válida")


def evaluate(expr: str) -> float:
    """Valor de una expresión aritmética. Lanza CalcError con un mensaje legible."""
    if not expr.strip():
        raise CalcError("Escribe una operación")
    if len(expr) > MAX_LEN:
        raise CalcError("Operación demasiado larga")
    src = _to_python(expr)
    try:
        tree = ast.parse(src, mode="eval")
    except (SyntaxError, ValueError):
        raise CalcError("Revisa la operación") from None
    return _eval(tree)


def format_number(v: float, comma: bool = False, group: bool = True) -> str:
    """Hasta 10 cifras significativas tras la coma, sin ceros de más. Miles con espacio fino."""
    if v == 0:
        v = 0.0  # sin "-0"
    if abs(v) >= 1e15 or (v != 0 and abs(v) < 1e-6):
        s = f"{v:.6g}"
        return s.replace(".", ",") if comma else s
    decimals = max(0, 10 - len(str(int(abs(v)))))
    s = f"{v:.{decimals}f}".rstrip("0").rstrip(".")
    whole, _, frac = s.partition(".")
    if group:
        sign = "-" if whole.startswith("-") else ""
        digits = whole.lstrip("-")
        parts = []
        while len(digits) > 3:
            parts.insert(0, digits[-3:])
            digits = digits[:-3]
        whole = sign + " ".join([digits] + parts)
    sep = "," if comma else "."
    return whole + (sep + frac if frac else "")


# ---------------------------------------------------------------- divisas

SYMBOLS = {"$": "USD", "us$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY", "₹": "INR", "₩": "KRW", "₽": "RUB",
           "₺": "TRY", "₱": "PHP", "r$": "BRL", "rp": "IDR", "s/": "PEN", "₫": "VND", "฿": "THB", "₪": "ILS"}
NAMES = {
    "dolar": "USD", "dolares": "USD", "dólar": "USD", "dólares": "USD", "dollar": "USD", "dollars": "USD",
    "euro": "EUR", "euros": "EUR", "libra": "GBP", "libras": "GBP", "yen": "JPY", "yenes": "JPY",
    "rupia": "IDR", "rupias": "IDR", "rupiah": "IDR", "ringgit": "MYR", "won": "KRW", "yuan": "CNY",
    "real": "BRL", "reales": "BRL", "sol": "PEN", "soles": "PEN",
}
_CUR = r"(?:[a-zA-Z]{3}|[a-zA-Záéó]{3,8}|[$€£¥₹₩₽₺₱₫฿₪]|us\$|r\$|rp|s/)"
_CONV = re.compile(
    rf"^\s*(?P<pre>{_CUR})?\s*(?P<amount>[\d][\d.,]*)\s*(?P<post>{_CUR})?\s*"
    rf"(?:to|a|en|in|->|=>|→)\s*(?P<to>{_CUR})\s*$",
    re.IGNORECASE,
)


def currency_code(token: str | None, known: set[str] | None = None) -> str | None:
    if not token:
        return None
    t = token.strip().lower()
    if t in SYMBOLS:
        return SYMBOLS[t]
    if t in NAMES:
        return NAMES[t]
    code = t.upper()
    if len(code) == 3 and code.isalpha() and (known is None or code in known):
        return code
    return None


@dataclass(frozen=True)
class Conversion:
    amount: float
    src: str
    dst: str


def parse_conversion(text: str, known: set[str] | None = None) -> Conversion | None:
    """'100usd to idr' → Conversion(100, 'USD', 'IDR'). None si no parece una conversión."""
    m = _CONV.match(text)
    if not m:
        return None
    pre, post = m.group("pre"), m.group("post")
    if pre and post:
        return None
    src = currency_code(pre or post, known)
    dst = currency_code(m.group("to"), known)
    if not src or not dst:
        return None
    return Conversion(float(_normalize_number(m.group("amount"))), src, dst)


def convert(c: Conversion, rates: dict[str, float]) -> float:
    """Tasas con base USD: cantidad / tasa(origen) × tasa(destino)."""
    try:
        a, b = float(rates[c.src]), float(rates[c.dst])
    except (KeyError, TypeError, ValueError):
        missing = c.src if c.src not in rates else c.dst
        raise CalcError(f"No tengo la tasa de {missing}") from None
    if a <= 0:
        raise CalcError(f"Tasa no válida para {c.src}")
    return c.amount / a * b


RATES_URL = "https://open.er-api.com/v6/latest/USD"
RATES_EVERY = 12 * 3600
USER_AGENT = "mi-notch/1.0"
Fetch = Callable[[str], tuple[int, bytes]]


def http_get(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, b""


def parse_rates(body: bytes) -> dict[str, float] | None:
    try:
        raw = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(raw, dict) or raw.get("result") != "success":
        return None
    rates = raw.get("rates")
    if not isinstance(rates, dict):
        return None
    out = {str(k).upper(): float(v) for k, v in rates.items()
           if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0}
    return out if "USD" in out else None


class RatesService:
    """Tasas de cambio con caché en disco. Nunca más de una petición cada 12 h (también entre
    reinicios: la hora del último intento se guarda). La red va en un hilo aparte."""

    def __init__(self, path: Path, fetch: Fetch | None = http_get, clock: Callable[[], float] = time.time) -> None:
        self.path = path
        self._fetch = fetch
        self._clock = clock
        self._lock = threading.Lock()
        self.busy = False
        self.error: str | None = None
        self._cache = self._load()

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
            tmp.write_text(json.dumps(self._cache), encoding="utf-8")
            tmp.replace(self.path)
        except OSError:
            pass

    @property
    def rates(self) -> dict[str, float] | None:
        r = self._cache.get("rates")
        return r if isinstance(r, dict) and r else None

    @property
    def fetched(self) -> float:
        return float(self._cache.get("fetched", 0) or 0)

    def should_fetch(self) -> bool:
        if self._fetch is None or self.busy:
            return False
        last = float(self._cache.get("requested", -1e18) or -1e18)
        return self._clock() - last >= RATES_EVERY

    def refresh(self, sync: bool = False) -> bool:
        """Pide las tasas si toca. True si se lanzó la petición."""
        if not self.should_fetch():
            return False
        self.busy = True
        with self._lock:
            self._cache["requested"] = self._clock()
            self._save()
        if sync:
            self._do()
        else:
            threading.Thread(target=self._do, name="mi-notch-tasas", daemon=True).start()
        return True

    def _do(self) -> None:
        try:
            status, body = self._fetch(RATES_URL)
        except (urllib.error.URLError, OSError, ValueError):
            status, body = 0, b""
        rates = parse_rates(body) if status == 200 else None
        with self._lock:
            if rates:
                self._cache.update(rates=rates, fetched=self._clock())
                self.error = None
                self._save()
            else:
                self.error = "offline"
            self.busy = False


@dataclass(frozen=True)
class CalcResult:
    """Lo que se muestra: `value` para copiar, `shown` con miles, `detail` (p. ej. la tasa)."""

    value: str
    shown: str
    detail: str = ""
    pending: bool = False  # faltan las tasas: se están descargando
    error: str = ""


def quick_answer(text: str, rates: RatesService | None) -> CalcResult | None:
    """Respuesta para un texto que termina en '='. None si no termina en '='."""
    t = text.strip()
    if not t.endswith("="):
        return None
    body = t[:-1].strip()
    comma = uses_comma(body)
    known = set(rates.rates) if rates is not None and rates.rates else None
    conv = parse_conversion(body, known)
    if conv is not None:
        table = rates.rates if rates is not None else None
        if not table:
            if rates is not None:
                rates.refresh()
            busy = rates is not None and rates.busy
            return CalcResult("", "", pending=busy, error="" if busy else "Sin tasas de cambio: revisa la conexión")
        try:
            v = convert(conv, table)
        except CalcError as e:
            return CalcResult("", "", error=str(e))
        one = convert(Conversion(1.0, conv.src, conv.dst), table)
        detail = f"1 {conv.src} = {format_number(one, comma)} {conv.dst}"
        if rates is not None and rates.fetched:
            detail += time.strftime(" · tasas del %d/%m %H:%M", time.localtime(rates.fetched))
        return CalcResult(format_number(v, comma, group=False), f"{format_number(v, comma)} {conv.dst}", detail)
    try:
        v = evaluate(body)
    except CalcError as e:
        return CalcResult("", "", error=str(e))
    return CalcResult(format_number(v, comma, group=False), format_number(v, comma))
