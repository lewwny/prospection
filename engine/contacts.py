"""Emails et sites web : validation, type d'adresse, nature du site (absent, réseau social, gratuit, pro)."""

from __future__ import annotations

import re
import urllib.parse

from . import config, http

EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@([a-z0-9-]+\.)+[a-z]{2,24}$", re.I)

GENERIC_PROVIDERS = {
    "gmail.com", "googlemail.com", "hotmail.fr", "hotmail.com", "live.fr", "live.com", "outlook.fr",
    "outlook.com", "msn.com", "yahoo.fr", "yahoo.com", "ymail.com", "orange.fr", "wanadoo.fr",
    "free.fr", "sfr.fr", "neuf.fr", "cegetel.net", "club-internet.fr", "aol.com", "aol.fr",
    "laposte.net", "bbox.fr", "numericable.fr", "numericable.com", "noos.fr", "icloud.com",
    "me.com", "mac.com", "gmx.fr", "gmx.com", "gmx.net", "protonmail.com", "proton.me",
    "yandex.com", "yandex.ru", "mail.com", "aliceadsl.fr", "libertysurf.fr", "tele2.fr",
    "9online.fr", "voila.fr", "nordnet.fr", "akeonet.com", "dbmail.com", "infonie.fr",
    "hotmail.be", "outlook.be", "skynet.be", "bluewin.ch", "orange.com", "posteo.net",
    "hotmail.co.uk", "yahoo.co.uk", "sfr.net", "red.fr", "estvideo.fr", "evc.net",
}

SOCIAL_HOSTS = (
    "facebook.com", "fb.com", "fb.me", "instagram.com", "linkedin.com", "tiktok.com",
    "twitter.com", "x.com", "youtube.com", "linktr.ee", "pinterest.com", "pinterest.fr",
    "snapchat.com", "whatsapp.com", "wa.me",
)
DIRECTORY_HOSTS = (
    "pagesjaunes.fr", "planity.com", "treatwell.fr", "doctolib.fr", "google.com", "google.fr",
    "g.page", "goo.gl", "maps.app.goo.gl", "mappy.com", "yelp.fr", "yelp.com", "tripadvisor.fr",
    "tripadvisor.com", "thefork.fr", "lafourchette.com", "ubereats.com", "deliveroo.fr",
    "houzz.fr", "habitatpresto.com", "travaux.com", "starofservice.com", "leboncoin.fr",
    "societe.com", "kompass.com", "allovoisins.com", "ootravaux.fr", "hellopro.fr", "118712.fr",
    "lemondedesartisans.fr", "france-renov.gouv.fr", "infogreffe.fr", "pappers.fr", "qualitel.org",
    "cerqual.fr", "certibat.fr", "opqibi.com",
    "annuaire-entreprises.data.gouv.fr", "qualibat.com", "qualit-enr.org", "qualifelec.fr",
    "quelleenergie.fr", "effy.fr", "hellowatt.fr", "kiute.com", "resalib.fr", "medoucine.com",
    "crenolib.fr", "therapeutes.com", "annuaire-therapeutes.com", "sortlist.fr", "justacote.com",
    "cylex-france.fr", "hoodspot.fr", "118000.fr", "annuaire.com", "fr.mappy.com",
)
FREE_BUILDER_HOSTS = (
    "wixsite.com", "wix.com", "jimdo.com", "jimdofree.com", "jimdosite.com", "e-monsite.com",
    "webnode.fr", "webnode.com", "webnode.page", "site123.me", "sitew.fr", "sitew.com",
    "over-blog.com", "blogspot.com", "blogspot.fr", "wordpress.com", "weebly.com",
    "godaddysites.com", "strikingly.com", "mystrikingly.com", "pagesperso-orange.fr",
    "monsite-orange.fr", "perso.free.fr", "business.site", "sites.google.com", "canva.site",
    "my.canva.site", "carrd.co", "simplesite.com", "webflow.io", "netlify.app", "vercel.app",
    "github.io", "framer.website", "framer.ai", "notion.site", "hubspotpagebuilder.com",
    "squarespace.com", "mozello.fr", "ueniweb.com", "hostinger-site.com", "zyrosite.com",
    "odoo.com", "kalisport.com", "emonsite.com", "pagesperso.orange.fr",
)

# Organismes de certification : leur fiche n'est pas un site de l'entreprise
CERT_HOSTS = {
    "qualit-enr.org": "Qualit'EnR", "qualibat.com": "Qualibat", "qualifelec.fr": "Qualifelec",
    "france-renov.gouv.fr": "France Rénov'", "qualitel.org": "Qualitel", "cerqual.fr": "Cerqual",
    "certibat.fr": "Certibat", "opqibi.com": "OPQIBI",
}


def cert_body(url: str) -> str:
    host = url_host(url) if url else ""
    for h, label in CERT_HOSTS.items():
        if host == h or host.endswith("." + h):
            return label
    return ""


# Libellés lisibles pour l'app
WEB_LABELS = {
    "none": "Aucun site",
    "domain": "Nom de domaine sans site",
    "social": "Seulement les réseaux sociaux",
    "directory": "Seulement une fiche annuaire",
    "free": "Site gratuit (pas professionnel)",
    "probable": "Site probable (à vérifier)",
    "site": "A un site",
    "unknown": "À vérifier",
}


def clean_email(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw).strip().strip("<>").replace("mailto:", "").lower()
    s = s.split("?")[0].split(";")[0].split(",")[0].split(" ")[0]
    return s if EMAIL_RE.match(s) else ""


def email_domain(email: str) -> str:
    return email.rsplit("@", 1)[1] if "@" in email else ""


def is_generic(email_or_domain: str) -> bool:
    d = email_domain(email_or_domain) if "@" in email_or_domain else email_or_domain
    return d in GENERIC_PROVIDERS


# Fautes de frappe fréquentes dans les adresses déclarées : l'email partirait dans le vide
TYPO_DOMAINS = {
    "gmial.com", "gmal.com", "gamil.com", "gmaill.com", "gmai.com", "gmail.fr", "gmail.co", "gmail.con",
    "gmail.cm", "gmail.om", "gnail.com", "hotmial.com", "hotmal.com", "homail.com", "hotmail.con", "hotmai.fr",
    "hotmial.fr", "hotamil.fr", "hotmail.f", "outlok.fr", "outloo.fr", "outlook.con", "yahou.fr", "yaho.fr",
    "yahoo.con", "orage.fr", "ornage.fr", "oange.fr", "wanado.fr", "wandoo.fr", "wanadoo.com", "laposte.fr",
    "lapost.net", "free.com", "sfr.com", "icloud.fr", "iclou.com",
}
EMAIL_RE = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}$")


def email_problem(email: str, check_dns: bool = True) -> str:
    """'' si l'adresse semble bonne, sinon la raison (faute de frappe, domaine sans boîte mail…)."""
    e = (email or "").strip().lower()
    if not EMAIL_RE.match(e) or ".." in e:
        return "adresse mal formée"
    dom = email_domain(e)
    if dom in TYPO_DOMAINS:
        return f"faute de frappe probable ({dom})"
    if check_dns and not is_generic(dom) and not (dns(dom, "MX") or dns(dom, "A")):
        return f"le domaine {dom} ne reçoit pas d'emails"
    return ""


def clean_url(raw: str | None) -> str:
    if not raw:
        return ""
    s = str(raw).strip().split(" ")[0]
    if not s or s.lower() in {"-", "n/a", "na", "aucun", "none", "null", "http://", "https://"}:
        return ""
    if not re.match(r"^https?://", s, re.I):
        s = "https://" + s.lstrip("/")
    try:
        parts = urllib.parse.urlsplit(s)
    except ValueError:
        return ""
    if not parts.hostname or "." not in parts.hostname:
        return ""
    return s


def url_host(url: str) -> str:
    try:
        h = urllib.parse.urlsplit(url).hostname or ""
    except ValueError:
        return ""
    return h.lower().removeprefix("www.")


def registrable(host: str) -> str:
    """Domaine 'racine' approximatif : plombier.dupont.fr -> dupont.fr (suffisant pour .fr/.com)."""
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "gouv", "asso"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _host_in(host: str, hosts: tuple[str, ...]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def classify_url(url: str) -> str:
    """none | social | directory | free | site"""
    if not url:
        return "none"
    host = url_host(url)
    if not host:
        return "none"
    if _host_in(host, SOCIAL_HOSTS):
        return "social"
    if "perso.free.fr" in host or "pagesperso" in host:
        return "free"
    if _host_in(host, FREE_BUILDER_HOSTS):
        return "free"
    if _host_in(host, DIRECTORY_HOSTS):
        return "directory"
    return "site"


# --- DNS (via DNS-over-HTTPS de Google, pas besoin de port 53) -------------------------------

def dns(name: str, rtype: str) -> list[str]:
    try:
        d = http.get_json(config.DNS_API, {"name": name, "type": rtype}, ttl_hours=24 * 14, retries=2, timeout=15)
    except Exception:  # noqa: BLE001 - un DNS en panne ne doit pas casser une chasse
        return []
    want = {"A": 1, "CNAME": 5, "MX": 15, "TXT": 16, "AAAA": 28}[rtype]
    return [a.get("data", "") for a in d.get("Answer", []) or [] if a.get("type") == want]


def has_mx(domain: str) -> bool:
    if domain in GENERIC_PROVIDERS:
        return True
    return bool(dns(domain, "MX")) or bool(dns(domain, "A"))


def domain_has_site(domain: str) -> bool:
    """Le domaine répond-il à une adresse web (A/CNAME sur le domaine ou www) ?"""
    return bool(dns(domain, "A") or dns("www." + domain, "A") or dns("www." + domain, "CNAME"))
