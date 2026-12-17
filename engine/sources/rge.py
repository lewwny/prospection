"""Liste officielle des entreprises RGE (ADEME, Licence Ouverte).

~58 000 entreprises du bâtiment avec téléphone, email et site internet déclarés.
Une ligne par qualification : on regroupe par SIRET.
"""

from __future__ import annotations

import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

from .. import config, http
from ..contacts import classify_url, clean_email, clean_url, email_domain, is_generic, registrable, url_host
from ..phones import parse_many

FIELDS = (
    "siret,nom_entreprise,adresse,code_postal,commune,latitude,longitude,telephone,email,"
    "site_internet,domaine,particulier,lien_date_debut,lien_date_fin,organisme,url_qualification"
)


@dataclass
class RgeCompany:
    siret: str
    name: str
    address: str = ""
    cp: str = ""
    city: str = ""
    lat: float | None = None
    lon: float | None = None
    phones: list[str] = field(default_factory=list)  # e164 uniques
    emails: list[str] = field(default_factory=list)
    sites: list[str] = field(default_factory=list)
    domaines: set[str] = field(default_factory=set)
    particulier: bool = False
    since: str = ""  # première date de qualification
    until: str = ""  # date de fin de la qualification la plus longue
    organismes: set[str] = field(default_factory=set)  # Qualibat, Qualit'EnR, Qualifelec…
    cert_url: str = ""  # lien vers un certificat (preuve à citer au téléphone)
    network: str = ""  # raison si l'entreprise fait partie d'un réseau / d'une franchise


def fetch_rows(query: str = "*", progress: bool = True) -> Iterator[dict]:
    """Toutes les lignes RGE correspondant à `query` (syntaxe Lucene data-fair), page par page :
    on ne garde jamais les 150 000 lignes en mémoire en même temps."""
    url: str | None = config.RGE_API + "/lines"
    params: dict | None = {"size": 10000, "select": FIELDS, "qs": query}
    page = seen = 0
    total = None
    while url:
        d = http.get_json(url, params, timeout=120, ttl_hours=72)
        page += 1
        total = d.get("total") or total
        results = d.get("results", [])
        seen += len(results)
        if progress:
            print(f"  RGE : {seen}/{total or '?'} lignes", file=sys.stderr)
        url = d.get("next")
        params = None  # le lien `next` contient déjà tout
        del d
        yield from results
        if page > 40:  # garde-fou
            break


def group(rows: Iterable[dict]) -> dict[str, RgeCompany]:
    comps: dict[str, RgeCompany] = {}
    for r in rows:
        siret = (r.get("siret") or "").replace(" ", "")
        if len(siret) != 14 or not siret.isdigit():
            continue
        c = comps.get(siret)
        if c is None:
            c = comps[siret] = RgeCompany(siret=siret, name=(r.get("nom_entreprise") or "").strip())
        if not c.address and r.get("adresse"):
            c.address = r["adresse"].strip()
            c.cp = (r.get("code_postal") or "").strip()
            c.city = (r.get("commune") or "").strip()
        if c.lat is None and r.get("latitude") is not None:
            c.lat, c.lon = r.get("latitude"), r.get("longitude")
        for p in parse_many(r.get("telephone")):
            if p.e164 not in c.phones:
                c.phones.append(p.e164)
        e = clean_email(r.get("email"))
        if e and e not in c.emails:
            c.emails.append(e)
        u = clean_url(r.get("site_internet"))
        if u and u not in c.sites:
            c.sites.append(u)
        if r.get("domaine"):
            c.domaines.add(r["domaine"])
        c.particulier = c.particulier or bool(r.get("particulier"))
        d = (r.get("lien_date_debut") or "")[:10]
        if d and (not c.since or d < c.since):
            c.since = d
        f = (r.get("lien_date_fin") or "")[:10]
        if f and f > c.until:
            c.until = f
        if r.get("organisme"):
            c.organismes.add(r["organisme"].strip())
        u = (r.get("url_qualification") or "").strip()
        if not c.cert_url and u.startswith("https://"):
            c.cert_url = u
    return comps


def mark_networks(comps: dict[str, RgeCompany], min_shared: int = 3) -> int:
    """Repère les réseaux : même domaine d'email/site ou même téléphone pour >= 3 SIRET différents.
    Ce sont des franchises ou des plateformes d'apporteurs d'affaires, pas des artisans indépendants."""
    by_key: dict[str, set[str]] = defaultdict(set)
    for c in comps.values():
        for e in c.emails:
            d = email_domain(e)
            if d and not is_generic(d):
                by_key["mail:" + registrable(d)].add(c.siret)
        for u in c.sites:
            if classify_url(u) == "site":
                by_key["web:" + registrable(url_host(u))].add(c.siret)
        for p in c.phones:
            by_key["tel:" + p].add(c.siret)
    flagged = 0
    for key, sirets in by_key.items():
        if len({s[:9] for s in sirets}) < min_shared:  # même SIREN = même entreprise, pas un réseau
            continue
        kind, val = key.split(":", 1)
        label = {"mail": f"adresse email partagée ({val}) par {len(sirets)} entreprises",
                 "web": f"site partagé ({val}) par {len(sirets)} entreprises",
                 "tel": f"téléphone partagé par {len(sirets)} entreprises"}[kind]
        for s in sirets:
            if not comps[s].network:
                comps[s].network = label
                flagged += 1
    return flagged
