"""Le prospect a-t-il déjà un site, même s'il ne l'a déclaré nulle part ?

Les listes officielles (RGE…) ne contiennent que le site que l'artisan a bien voulu déclarer.
Vérifié à la main sur un échantillon : environ 1 prospect « sans site » sur 7 en avait un.
On rattrape la plupart des cas en trois étapes :

1. on devine les noms de domaine probables à partir du nom (« Les Toits en Provence » -> lestoitsenprovence.fr) ;
2. on regarde dans le DNS public s'ils existent (dns.google) ;
3. si le réseau le permet (appli en ligne), on ouvre la page : son nom, sa ville ou son numéro y figurent
   -> c'est son site (prospect écarté) ; page de parking -> domaine réservé sans site (bon prospect).

Ce qui reste (site sous une autre marque…) se vérifie en 10 secondes au moment d'appeler,
ou par Claude via le connecteur (« vérifie les prospects du jour »).
"""

from __future__ import annotations

import html as htmllib
import re
import ssl
import urllib.error
import urllib.request

from . import config, contacts
from .text import LEGAL_FORMS, SMALL_WORDS, norm

# Mots trop banals pour qu'un domaine qui les contient seul soit forcément celui du prospect
GENERIC_WORDS = {
    "entreprise", "ets", "etablissements", "renovation", "renov", "batiment", "bat", "services", "service",
    "travaux", "multi", "pro", "pros", "france", "habitat", "energie", "energies", "elec", "electricite",
    "electricien", "plomberie", "plombier", "chauffage", "toiture", "toitures", "couverture", "couvreur",
    "maconnerie", "macon", "menuiserie", "menuisier", "peinture", "peintre", "construction", "constructions",
    "isolation", "charpente", "artisan", "artisans", "solution", "solutions", "groupe", "home", "maison",
    "deco", "design", "concept", "tech", "eco", "climatisation", "clim", "solaire", "general", "generale",
}

PARKED_HINTS = (
    "domaine est en vente", "domain is for sale", "buy this domain", "acheter ce domaine", "ce nom de domaine",
    "nom de domaine a ete reserve", "domaine reserve", "parked", "parking", "site en construction",
    "en cours de construction", "under construction", "coming soon", "bientot disponible", "bientot en ligne",
    "welcome to nginx", "apache2 default page", "it works", "index of", "default web page", "plesk",
    "hostinger", "ovhcloud", "votre site est en cours", "this site can t be reached", "godaddy",
)


def is_person_name(name: str | None, boss: str | None = "") -> bool:
    """« Anthony Richard » ou « Richard Anthony » quand le dirigeant s'appelle ainsi."""
    n = {w for w in norm(name).split() if w not in LEGAL_FORMS and w not in SMALL_WORDS}
    b = {w for w in norm(boss).split() if len(w) >= 2}
    return bool(n) and len(n) <= 3 and bool(b) and n <= b


def candidates(name: str | None, legal: str | None = "") -> list[tuple[str, bool]]:
    """Domaines probables, avec un drapeau « fort » : nom assez distinctif pour qu'un domaine identique
    soit très probablement le sien (au moins deux mots dont un vrai nom propre)."""
    out: dict[str, bool] = {}
    for n in (name, legal):
        words = [w for w in norm(n).split() if w not in LEGAL_FORMS]
        core = [w for w in words if w not in SMALL_WORDS]
        if not core or (len(core) == 1 and core[0] in GENERIC_WORDS):
            continue
        strong = len(core) >= 2 and any(len(w) >= 5 and w not in GENERIC_WORDS for w in core)
        for ws in (words, core):
            joined = "".join(ws)
            if len(joined) < 6:
                continue
            for base in dict.fromkeys(["".join(ws), "-".join(ws)]):
                for tld in ("fr", "com"):
                    d = f"{base}.{tld}"
                    if len(d) <= 63 + 4 and d not in out:
                        out[d] = strong
    return list(out.items())[:6]


def _fetch(url: str, timeout: float = 8.0) -> str | None:
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context()) as r:
            if "html" not in (r.headers.get("Content-Type") or "html"):
                return None
            return r.read(400_000).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", html)
    return norm(htmllib.unescape(re.sub(r"(?s)<[^>]+>", " ", html)))


def verify(domain: str, name: str, tel_e164: str = "", city: str = "", strict: bool = False) -> str:
    """'site' (c'est le sien) | 'parked' (réservé, pas de site) | 'other' (quelqu'un d'autre) | 'unreachable'.

    strict : le nom est celui d'une personne (« Anthony Richard ») ; un homonyme peut avoir un site à ce nom,
    donc il faut aussi son numéro ou sa ville sur la page."""
    for url in (f"https://{domain}/", f"https://www.{domain}/", f"http://{domain}/"):
        page = _fetch(url)
        if page is None:
            continue
        text = _text(page)
        digits = re.sub(r"\D", "", page)
        tail = (tel_e164 or "")[-9:]
        if tail and (tail in digits or ("0" + tail) in digits):
            return "site"
        core = [w for w in norm(name).split() if w not in LEGAL_FORMS and w not in SMALL_WORDS and len(w) >= 4]
        hits = sum(1 for w in core if f" {w} " in f" {text} ")
        if core and hits >= min(2, len(core)) and not strict:
            return "site"
        if hits and city and f" {norm(city)} " in f" {text} ":
            return "site"
        if len(text) < 400 or any(h in text for h in PARKED_HINTS):
            return "parked"
        return "other"
    return "unreachable"


def check(rec: dict, http_verify: bool = True) -> str:
    """Complète un prospect « sans site » si un site non déclaré apparaît. Renvoie ce qui a été trouvé :
    '' (rien), 'site', 'domain', 'probable' ou 'maybe'."""
    if rec.get("webKind") not in {"none", "directory", "social", "free", "unknown", None}:
        return ""
    person = is_person_name(rec.get("name"), rec.get("boss"))
    for dom, strong in candidates(rec.get("name"), rec.get("legal")):
        if person:
            strong = False  # un homonyme peut très bien avoir ce domaine
        if not contacts.domain_has_site(dom):
            continue
        v = verify(dom, rec.get("name", ""), rec.get("telE164", ""), rec.get("city", ""), strict=person) \
            if http_verify else "unreachable"
        if v == "site":
            rec.update(web=f"https://{dom}", webKind="site", siteFound=dom)
            return "site"
        if v == "other":
            continue
        if v == "parked":
            if strong:
                rec.update(webKind="domain", domainFound=dom)
                return "domain"
            continue
        # Pas pu ouvrir la page (réseau limité) : on se fie au DNS
        if strong:
            rec.update(webKind="probable", web=f"https://{dom}", siteFound=dom)
            return "probable"
        rec["maybeSite"] = dom
        return "maybe"
    return ""
