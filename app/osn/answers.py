"""Checking typed OSN answers: numbers (with Indonesian comma decimals), chemical formulas and B/S sets.

Nothing here raises on what a student types: an answer that can't be read is None (or False).

Numbers follow Indonesian style: the comma is the decimal point ("1,5" = 1.5) and dots group thousands
("1.000" = 1000, "1.234.567", "1.000,5" = 1000.5). With no comma, a dot is still a decimal point when a 0
comes before it or the digits after it aren't groups of exactly 3 ("0.25", "1.5", "0.125", "1.2345").
"""
from __future__ import annotations

import math
import re

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_SUBSCRIPTS = str.maketrans("₀₁₂₃₄₅₆₇₈₉₊₋", "0123456789+-")
_MINUSES = str.maketrans({"−": "-", "–": "-"})

_MANTISSA = r"[+-]?(?:\d[\d.,]*|[.,]\d+)"
_NUMBER = re.compile(
    rf"(?P<m>{_MANTISSA})?\s*"
    r"(?:(?<=\d)[eE](?P<e>[+-]?\d+)"                                   # 1,2e-3
    r"|(?:(?<=[\d\s])[×xX*·]\s*)?(?<![\d.,])10\s*(?:\^|\*\*)\s*(?P<p>[+-]?\d+))?"  # 1,2×10^-3, 10^-3
    r"\s*(?P<rest>(?![\s\d^*×·+\-.,]|[eE][+-]?(?:\d|$)).*)$",  # a unit, or nothing
    re.DOTALL,
)


_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:\.\d{3})+")


def _mantissa(text: str) -> float | None:
    sign = ""
    if text[0] in "+-":
        sign, text = text[0], text[1:]
    if "," in text and "." in text:  # 1.234,5: dots group thousands, the comma is the decimal point
        if text.count(",") != 1 or text.rindex(".") > text.index(","):
            return None
        text = text.replace(".", "")
    elif _THOUSANDS.fullmatch(text):  # 1.000, 12.500, 1.234.567 (but 0.125 and 1.25 are decimals)
        text = text.replace(".", "")
    if text.count(",") + text.count(".") > 1:
        return None
    try:
        return float(sign + text.replace(",", "."))
    except ValueError:
        return None


def parse_number(text: str) -> float | None:
    """The number a student typed ("0,25 M", "1,2×10^-3", "6.02e23"); a trailing unit is ignored. None
    when it can't be read."""
    if not isinstance(text, str):
        return None
    text = text.strip().translate(_MINUSES)
    # 10⁻³ -> 10^-3
    text = re.sub(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", lambda m: "^" + m.group().translate(_SUPERSCRIPTS), text)
    match = _NUMBER.match(text)
    if not match or (match["m"] is None and match["p"] is None):
        return None
    if match["m"] is None:
        value = 1.0
    else:
        value = _mantissa(match["m"])
        if value is None:
            return None
    exponent = match["e"] if match["e"] is not None else match["p"]
    if exponent is not None:
        if len(exponent.lstrip("+-")) > 4:
            return None
        try:
            value *= 10.0 ** int(exponent)
        except OverflowError:
            return None
    return value if math.isfinite(value) else None


def check_number(text: str, answer: float, tolerance: float) -> bool:
    """True when `text` reads as a number within `tolerance` of `answer`: relative (0.01 = 1%), or
    absolute when the answer is 0."""
    value = parse_number(text)
    if value is None:
        return False
    allowed = tolerance if answer == 0 else tolerance * abs(answer)
    return abs(value - answer) <= allowed * (1 + 1e-9)


def normalize_formula(text: str) -> str:
    """A chemical formula in one spelling: H₂SO₄ -> H2SO4, SO₄²⁻ -> SO42-. Case is kept (Co is not CO). "" for non-text."""
    if not isinstance(text, str):
        return ""
    text =text.translate(_SUBSCRIPTS).translate(_SUPERSCRIPTS).translate(_MINUSES)
    return re.sub(r"[\s_^]", "", text)


def check_bs(text: str, truths: list[bool]) -> list[bool] | None:
    """Which statements a B/S answer gets right ("BSSB", "b s s b", "T,F,F,T"). None when the answer has
    the wrong number of letters or a letter that isn't B/S/T/F, so the caller can ask again."""
    if not isinstance(text, str):
        return None
    letters = re.sub(r"[\s,;]", "", text).upper()
    if len(letters) != len(truths) or not letters:
        return None
    said = []
    for letter in letters:
        if letter in "BT":
            said.append(True)
        elif letter in "SF":
            said.append(False)
        else:
            return None
    return [s == t for s, t in zip(said, truths)]
