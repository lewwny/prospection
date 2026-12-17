"""OpenStreetMap via Overpass (ODbL, sans clé) : boutiques réelles avec téléphone, horaires, site.

Indispensable pour le terrain : un point OSM = une vitrine qui existe vraiment, avec ses horaires.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field

from .. import config, http
from ..sectors import Sector

ESSENTIAL = ("name",)


@dataclass
class Poi:
    id: str
    name: str
    lat: float
    lon: float
    sector: str
    tags: dict = field(default_factory=dict)

    def tag(self, *keys: str) -> str:
        for k in keys:
            v = self.tags.get(k)
            if v:
                return str(v).strip()
        return ""

    @property
    def phone(self) -> str:
        return self.tag("contact:phone", "phone", "contact:mobile", "mobile")

    @property
    def email(self) -> str:
        return self.tag("contact:email", "email")

    @property
    def website(self) -> str:
        return self.tag("contact:website", "website", "url")

    @property
    def facebook(self) -> str:
        return self.tag("contact:facebook", "facebook")

    @property
    def instagram(self) -> str:
        return self.tag("contact:instagram", "instagram")

    @property
    def hours(self) -> str:
        return self.tag("opening_hours")

    @property
    def siret(self) -> str:
        s = re.sub(r"\D", "", self.tag("ref:FR:SIRET"))
        return s if len(s) == 14 else ""

    @property
    def is_brand(self) -> bool:
        return bool(self.tag("brand", "brand:wikidata", "brand:wikipedia"))

    @property
    def address(self) -> str:
        num = self.tag("addr:housenumber")
        street = self.tag("addr:street")
        return f"{num} {street}".strip()

    @property
    def cp(self) -> str:
        return self.tag("addr:postcode")

    @property
    def city(self) -> str:
        return self.tag("addr:city")


def _filters(sectors: list[Sector]) -> list[tuple[str, str, str]]:
    out = []
    for s in sectors:
        for key, rx in s.osm:
            out.append((s.key, key, rx))
    return out


def _query(selector: str, sectors: list[Sector], area: str = "") -> str:
    parts = []
    for _, key, rx in _filters(sectors):
        parts.append(f'  nwr["{key}"~"^({rx})$"]["name"]{selector};')
    body = "\n".join(parts)
    return f"[out:json][timeout:180];\n{area}(\n{body}\n);\nout center tags;"


def _run(q: str) -> list[dict]:
    last: Exception | None = None
    for url in config.OVERPASS_URLS:
        try:
            d = http.get_json(url, data=("data=" + _urlenc(q)).encode(), timeout=200, retries=2, ttl_hours=72,
                              headers={"Content-Type": "application/x-www-form-urlencoded"})
            return d.get("elements", [])
        except Exception as e:  # noqa: BLE001 - on essaie le miroir suivant
            print(f"  ! Overpass {url} : {e}", file=sys.stderr)
            last = e
    raise RuntimeError(f"Aucun serveur Overpass n'a répondu : {last}")


def _urlenc(s: str) -> str:
    import urllib.parse

    return urllib.parse.quote(s, safe="")


def _sector_of(tags: dict, sectors: list[Sector]) -> str:
    for skey, key, rx in _filters(sectors):
        v = tags.get(key)
        if v and re.fullmatch(f"({rx})", v):
            return skey
    return ""


def _parse(elements: list[dict], sectors: list[Sector]) -> list[Poi]:
    pois = []
    for el in elements:
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        lat = el.get("lat") or (el.get("center") or {}).get("lat")
        lon = el.get("lon") or (el.get("center") or {}).get("lon")
        if lat is None or lon is None:
            continue
        sec = _sector_of(tags, sectors)
        if not sec:
            continue
        pois.append(Poi(id=f"o{el['type'][0]}{el['id']}", name=name, lat=float(lat), lon=float(lon), sector=sec,
                        tags=tags))
    return pois


def around(lat: float, lon: float, radius_km: float, sectors: list[Sector]) -> list[Poi]:
    q = _query(f"(around:{int(radius_km * 1000)},{lat},{lon})", sectors)
    els = _run(q)
    pois = _parse(els, sectors)
    print(f"  OSM : {len(pois)} lieux dans {radius_km} km", file=sys.stderr)
    return pois


def in_departement(dept: str, sectors: list[Sector]) -> list[Poi]:
    area = f'area["ref:INSEE"="{dept}"]["boundary"="administrative"]["admin_level"="6"]->.a;\n'
    q = _query("(area.a)", sectors, area)
    els = _run(q)
    pois = _parse(els, sectors)
    print(f"  OSM : {len(pois)} lieux dans le {dept}", file=sys.stderr)
    return pois
