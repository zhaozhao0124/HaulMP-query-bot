"""Chinese country/city names for map locations."""

from __future__ import annotations

import json
import unicodedata
from pathlib import Path

_DATA = json.loads(Path(__file__).with_name("locations.json").read_text(encoding="utf-8"))
COUNTRIES: dict[str, str] = _DATA.get("countries", {})
CITIES: dict[str, str] = _DATA.get("cities", {})
ALIASES: dict[str, str] = _DATA.get("aliases", {})


def _norm(value: str) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().casefold())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    # Letters that NFKD does not decompose into an ASCII base.
    return text.replace("ł", "l").replace("ø", "o").replace("đ", "d").replace("ß", "ss")


def _prepare(data: dict[str, str]) -> dict[str, str]:
    return {_norm(key): value for key, value in data.items()}


_COUNTRY_NORM = _prepare(COUNTRIES)
_CITY_NORM = _prepare(CITIES)
_ALIAS_NORM = {_norm(key): value for key, value in ALIASES.items()}


def _lookup(table: dict[str, str], name: str) -> str:
    key = _norm(name)
    # Prefer an exact normalized match first.  This preserves accented keys
    # such as "Wrocław" which also has an ASCII alias.
    if key in table:
        return table[key]
    alias = _ALIAS_NORM.get(key)
    if alias:
        alias_key = _norm(alias)
        return table.get(alias_key, alias)
    return str(name).strip()


def country_zh(name: str) -> str:
    if not name:
        return ""
    return _lookup(_COUNTRY_NORM, name)


def city_zh(name: str) -> str:
    if not name:
        return ""
    return _lookup(_CITY_NORM, name)


def location_zh(country: str, city: str) -> str:
    c = country_zh(country)
    city_name = city_zh(city)
    if c and city_name:
        return f"{c}-{city_name}"
    return city_name or c
