"""Petits calculs géographiques."""

from __future__ import annotations

import threading
from math import asin, cos, radians, sin, sqrt

from . import config, http
from .text import norm, smart_title

_lock = threading.Lock()
_cp_cache: dict[str, list[str]] = {}


def km(lat1: float | None, lon1: float | None, lat2: float | None, lon2: float | None) -> float | None:
    """Distance à vol d'oiseau en kilomètres (None si une coordonnée manque)."""
    if None in (lat1, lon1, lat2, lon2):
        return None
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = p2 - p1, radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


def meters(lat1, lon1, lat2, lon2) -> float | None:
    d = km(lat1, lon1, lat2, lon2)
    return None if d is None else d * 1000


def dept_from_cp(cp: str | None) -> str:
    """Code département depuis le code postal (Corse 2A/2B, outre-mer sur 3 chiffres)."""
    cp = (cp or "").strip()
    if len(cp) != 5 or not cp.isdigit():
        return ""
    if cp.startswith("97") or cp.startswith("98"):
        return cp[:3]
    if cp.startswith("20"):
        return "2A" if int(cp) < 20200 else "2B"
    return cp[:2]


def communes_for_cp(cp: str) -> list[str]:
    """Noms officiels (avec accents) des communes d'un code postal, via geo.api.gouv.fr."""
    if not cp or len(cp) != 5:
        return []
    with _lock:
        if cp in _cp_cache:
            return _cp_cache[cp]
    try:
        d = http.get_json(config.GEO_API + "/communes", {"codePostal": cp, "fields": "nom", "format": "json"},
                          ttl_hours=24 * 60, retries=2, timeout=20)
        names = [c.get("nom", "") for c in d if c.get("nom")]
    except Exception:  # noqa: BLE001 - un nom sans accent vaut mieux qu'une chasse plantée
        names = []
    with _lock:
        _cp_cache[cp] = names
    return names


def official_city(cp: str | None, city: str | None) -> str:
    """'SAINT-ANDRE-DE-CUBZAC' + '33240' -> 'Saint-André-de-Cubzac'."""
    names = communes_for_cp(cp or "")
    target = norm(city)
    if names and target:
        for n in names:
            if norm(n) == target:
                return n
        for n in names:
            if norm(n) and (norm(n) in target or target in norm(n)):
                return n
    if names and not target and len(names) == 1:
        return names[0]
    return smart_title(city or "")


def geocode_commune(query: str) -> dict | None:
    """'Arpajon', '91290' ou 'Arpajon 91290' -> {'name', 'cp', 'dept', 'lat', 'lon'} (geo.api.gouv.fr)."""
    import re

    q = (query or "").strip()
    if not q:
        return None
    m = re.search(r"\b(\d{5})\b", q)
    name = re.sub(r"\b\d{5}\b", " ", q).strip(" ,-")
    params = {"fields": "nom,centre,codesPostaux,codeDepartement", "format": "json", "limit": 5,
              "boost": "population"}
    if m:
        params["codePostal"] = m.group(1)
    if name:
        params["nom"] = name
    try:
        found = http.get_json(config.GEO_API + "/communes", params, ttl_hours=24 * 30, retries=2, timeout=20)
    except Exception:  # noqa: BLE001
        return None
    if not found:
        return None
    exact = [c for c in found if norm(c.get("nom")) == norm(name)] if name else []
    c = (exact or found)[0]
    coords = (c.get("centre") or {}).get("coordinates") or [None, None]
    if coords[1] is None:
        return None
    cps = c.get("codesPostaux") or [""]
    cp = m.group(1) if m and m.group(1) in cps else cps[0]
    return {"name": c.get("nom", name), "cp": cp, "dept": c.get("codeDepartement", ""), "lat": coords[1],
            "lon": coords[0]}
