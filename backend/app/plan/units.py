"""Parsing of dimension strings printed on Taiwanese floor plans.

Handles ``3,600``, ``３，６００`` (full-width), ``3600``, ``360cm``, ``360 公分``,
``3.6M``, ``3.6 m``, ``3600mm``. Decimals are preserved (``3.6M`` is 3600 mm,
not 36 m). An unsuffixed number is returned with ``unit=None``: whether it is
mm or cm is decided later from plausibility of the whole plan.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

Unit = Literal["mm", "cm", "m"]

_UNIT_WORDS: dict[str, Unit] = {
    "mm": "mm",
    "公釐": "mm",
    "毫米": "mm",
    "cm": "cm",
    "公分": "cm",
    "釐米": "cm",
    "厘米": "cm",
    "m": "m",
    "公尺": "m",
    "米": "m",
}

_NUMBER = re.compile(r"^(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<frac>\d+))?(?P<unit>[a-z一-鿿]*)$")

_FACTOR: dict[Unit, float] = {"mm": 1.0, "cm": 10.0, "m": 1000.0}


@dataclass(frozen=True)
class ParsedNumber:
    value: float
    unit: Unit | None


def normalize_text(text: str) -> str:
    """NFKC (full-width → ASCII), lower-case, drop whitespace and common noise."""
    t = unicodedata.normalize("NFKC", text).lower()
    t = re.sub(r"\s+", "", t)
    t = t.replace("、", ",").replace("'", ",")
    return t.strip("()[]約~±")


def parse_dimension(text: str) -> ParsedNumber | None:
    t = normalize_text(text)
    m = _NUMBER.match(t)
    if not m:
        return None
    integer = m.group("int").replace(",", "")
    frac = m.group("frac")
    value = float(f"{integer}.{frac}" if frac else integer)
    unit_word = m.group("unit")
    if unit_word:
        unit = _UNIT_WORDS.get(unit_word)
        if unit is None:
            return None
    else:
        unit = None
    if value <= 0:
        return None
    return ParsedNumber(value=value, unit=unit)


def to_mm(value: float, unit: Unit) -> float:
    return value * _FACTOR[unit]
