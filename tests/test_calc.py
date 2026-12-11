"""Cálculo rápido y divisas: parser propio (sin eval) y tasas con caché de 12 h. Sin red."""

import builtins
import inspect
import json
import re
from pathlib import Path

import pytest

from notch import calc
from notch.calc import CalcError, Conversion, RatesService, evaluate, parse_conversion, quick_answer

FIXTURE = Path(__file__).parent / "fixtures" / "rates_usd.json"


@pytest.mark.parametrize("expr,expected", [
    ("2+3*4", 14), ("(2+3)*4", 20), ("2^3^2", 512), ("10-4-3", 3), ("8/4/2", 1), ("-3+5", 2),
    ("2*-3", -6), ("10%3", 1), ("50%", 0.5), ("200*10%", 20), ("(1+1)%", 0.02), ("3 x 4", 12),
    ("6÷4", 1.5), ("2^-1", 0.5), ("  7 ", 7),
])
def test_precedence_and_operators(expr, expected):
    assert evaluate(expr) == pytest.approx(expected)


@pytest.mark.parametrize("expr,expected", [
    ("1,5+1,5", 3), ("0,1+0,2", 0.3), ("1.234,5*2", 2469), ("1,234.5", 1234.5), ("1.000.000/4", 250000),
    ("2,5^2", 6.25),
])
def test_decimal_comma_or_point(expr, expected):
    assert evaluate(expr) == pytest.approx(expected)


@pytest.mark.parametrize("expr,msg", [
    ("5/0", "dividir entre 0"), ("5%0", "dividir entre 0"), ("2**3", "^"), ("abc", "Solo números"),
    ("__import__('os').system('x')", "Solo números"), ("2^99999", "fuera de rango"), ("(1+2", "Revisa"),
    ("", "Escribe"), ("1+" * 150 + "1", "larga"), ("0^-1", "fuera de rango"),
])
def test_errors_are_clear(expr, msg):
    with pytest.raises(CalcError, match=msg):
        evaluate(expr)


def test_never_uses_eval(monkeypatch):
    src = inspect.getsource(calc)
    assert not re.search(r"(?<![\w.])(eval|exec|compile)\(", src)

    def boom(*_a, **_k):
        raise AssertionError("eval no debe usarse")

    monkeypatch.setattr(builtins, "eval", boom)
    monkeypatch.setattr(builtins, "exec", boom)
    assert evaluate("(2+3)*4") == 20


def test_quick_answer_only_with_trailing_equals_and_keeps_style():
    assert quick_answer("2+2", None) is None
    r = quick_answer("1,5*2 =", None)
    assert (r.value, r.shown, r.error) == ("3", "3", "")
    assert quick_answer("0,1+0,2=", None).value == "0,3"
    assert quick_answer("1234567.5=", None).shown == "1 234 567.5"  # miles con espacio fino
    assert quick_answer("1234567.5=", None).value == "1234567.5"  # para copiar, sin separadores
    assert "dividir" in quick_answer("1/0=", None).error


@pytest.mark.parametrize("text,amount,src,dst", [
    ("100usd to idr", 100, "USD", "IDR"), ("100 usd a eur", 100, "USD", "EUR"), ("50€ en usd", 50, "EUR", "USD"),
    ("$20 to eur", 20, "USD", "EUR"), ("10 dólares a euros", 10, "USD", "EUR"), ("1,5 EUR in GBP", 1.5, "EUR", "GBP"),
    ("2500 jpy -> usd", 2500, "JPY", "USD"),
])
def test_parse_conversion(text, amount, src, dst):
    assert parse_conversion(text) == Conversion(amount, src, dst)


def test_parse_conversion_rejects_unknown_codes_and_math():
    known = {"USD", "EUR"}
    assert parse_conversion("100 xyz to usd", known) is None
    assert parse_conversion("2+2") is None
    assert parse_conversion("100 usd") is None


def rates():
    return calc.parse_rates(FIXTURE.read_bytes())


def test_convert_with_fixture_rates():
    r = rates()
    assert calc.convert(Conversion(100, "USD", "IDR"), r) == pytest.approx(1_585_000)
    assert calc.convert(Conversion(92, "EUR", "USD"), r) == pytest.approx(100)
    assert calc.convert(Conversion(10, "EUR", "GBP"), r) == pytest.approx(10 / 0.92 * 0.79)
    with pytest.raises(CalcError, match="ZZZ"):
        calc.convert(Conversion(1, "USD", "ZZZ"), r)


def test_parse_rates_rejects_errors():
    assert calc.parse_rates(b'{"result": "error", "error-type": "unsupported-code"}') is None
    assert calc.parse_rates(b"no es json") is None


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_rates_cache_at_most_every_12_hours(tmp_path):
    calls = []
    body = FIXTURE.read_bytes()

    def fetch(url):
        calls.append(url)
        return 200, body

    clock = Clock()
    svc = RatesService(tmp_path / "rates.json", fetch, clock)
    assert svc.rates is None
    assert svc.refresh(sync=True) and svc.rates["IDR"] == 15850
    assert calls == [calc.RATES_URL]
    clock.t += 11 * 3600
    assert not svc.refresh(sync=True)  # antes de 12 h, nada
    # Otro arranque: la caché y la hora de la última petición vienen del disco
    svc2 = RatesService(tmp_path / "rates.json", fetch, clock)
    assert svc2.rates["EUR"] == 0.92 and not svc2.refresh(sync=True)
    clock.t += 3600 + 1
    assert svc2.refresh(sync=True) and len(calls) == 2
    saved = json.loads((tmp_path / "rates.json").read_text(encoding="utf-8"))
    assert saved["rates"]["USD"] == 1


def test_rates_fall_back_to_cache_when_offline(tmp_path):
    clock = Clock()
    ok = RatesService(tmp_path / "rates.json", lambda u: (200, FIXTURE.read_bytes()), clock)
    ok.refresh(sync=True)

    def offline(url):
        raise OSError("sin red")

    clock.t += 13 * 3600
    svc = RatesService(tmp_path / "rates.json", offline, clock)
    assert svc.refresh(sync=True)
    assert svc.error == "offline" and svc.rates["IDR"] == 15850  # sigue con lo guardado
    res = quick_answer("100usd to idr=", svc)
    assert res.value == "1585000" and res.shown == "1 585 000 IDR" and "1 USD = 15 850 IDR" in res.detail


def test_quick_answer_without_rates_asks_once_and_waits(tmp_path):
    pending = []
    svc = RatesService(tmp_path / "rates.json", lambda u: pending.append(u) or (0, b""), Clock())
    svc._fetch = None  # sin red: no hay tasas ni forma de pedirlas
    res = quick_answer("100 usd a eur=", svc)
    assert res.error and not res.pending
    assert quick_answer("100 usd a eur=", None).error
