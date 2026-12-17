"""Réglages du moteur (par variables d'environnement : rien de personnel dans le code)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get("PROSPECTION_OUT", ROOT / "out"))
CACHE = OUT / "cache"
EXPORTS = OUT / "exports"
# Fichier des prospects déjà envoyés dans l'app (évite les doublons d'une chasse à l'autre)
SEEN_FILE = OUT / "seen.json"
# Liste noire locale (copie de la liste « Ne plus contacter » de l'app)
BLACKLIST_FILE = OUT / "blacklist.json"

# Point de départ des tournées terrain (Fidelino) : PROSPECTION_HOME ou réglages de l'appli
def _home() -> dict | None:
    """Centre de la chasse locale : PROSPECTION_HOME="48.60,2.22,Nom de la commune" (rien dans le code)."""
    raw = os.environ.get("PROSPECTION_HOME", "").strip()
    if not raw:
        return None
    parts = [x.strip() for x in raw.split(",")]
    try:
        return {"lat": float(parts[0]), "lon": float(parts[1]), "name": ",".join(parts[2:]) or "chez moi"}
    except (ValueError, IndexError):
        return None


HOME = _home()
LOCAL_RADIUS_KM = 15

# APIs publiques, sans clé
SIRENE_API = "https://recherche-entreprises.api.gouv.fr"
RGE_API = "https://data.ademe.fr/data-fair/api/v1/datasets/eo1n335dwa-ul7glxa7lm1ho"
GEO_API = "https://geo.api.gouv.fr"
DNS_API = "https://dns.google/resolve"
# Overpass (OpenStreetMap) : on essaie les miroirs dans l'ordre
OVERPASS_URLS = [
    u.strip()
    for u in os.environ.get(
        "OVERPASS_URLS",
        "https://overpass.kumi.systems/api/interpreter,"
        "https://overpass.private.coffee/api/interpreter,"
        "https://overpass-api.de/api/interpreter",
    ).split(",")
    if u.strip()
]

# Optionnel : clé PageSpeed Insights (gratuite, sans carte bancaire) pour auditer les sites existants
PAGESPEED_KEY = os.environ.get("PAGESPEED_API_KEY", "")
# Ouvrir les pages des domaines trouvés pour confirmer qu'il s'agit bien du site du prospect
# (désactivable si le réseau sortant est filtré)
HTTP_VERIFY = os.environ.get("PROSPECTION_HTTP_VERIFY", "1").strip().lower() not in {"0", "false", "non", "no"}

# Politesse envers les APIs publiques
SIRENE_RATE = 5.0  # requêtes / seconde (limite officielle : 7)
USER_AGENT = "prospection-tpe/1.0 (outil de prospection B2B; contact via le site du projet)"

# Cache disque des réponses API (accélère les relances, ménage les serveurs)
CACHE_TTL_HOURS = float(os.environ.get("PROSPECTION_CACHE_HOURS", "72"))
