"""Chaînes, franchises et réseaux : ils ont déjà un site et une carte de fidélité du siège.
On les écarte, ce ne sont pas des prospects pour un indépendant.

Deux garde-fous complémentaires :
1. le nom (enseigne ou raison sociale) contient une marque connue de la liste ci-dessous ;
2. côté SIRENE, une société (hors entrepreneur individuel) qui a plus de 3 établissements ouverts
   (voir sources/sirene.py).
La liste évite volontairement les marques qui sont aussi des prénoms ou des noms de famille
(Nicolas, Jules, Brice, Picard, Leclerc, Paul…) pour ne pas exclure un artisan qui s'appelle ainsi.
"""

from __future__ import annotations

import re

from .text import norm

_PHRASES = [
    # Restauration rapide / chaînes de restaurants
    "mcdonald", "mc donald", "burger king", "kfc", "subway", "domino s pizza", "dominos pizza", "pizza hut",
    "speed rabbit", "o tacos", "otacos", "five guys", "pitaya", "pokawa", "sushi shop", "planet sushi",
    "sumo sushi", "sushi daily", "class croute", "brioche doree", "mie caline", "marie blachere",
    "boulangerie ange", "feuillette", "boulangeries louise", "boulangerie louise", "maison kayser",
    "eric kayser", "pat a pain", "fournil de pierre", "del arte", "flunch", "leon de bruxelles",
    "buffalo grill", "courtepaille", "hippopotamus", "memphis coffee", "bistro regent", "3 brasseurs",
    "poivre rouge", "pataterie", "starbucks", "columbus cafe", "cafe cosy", "jeff de bruges", "leonidas",
    "bagelstein", "big fernand", "black and white burger", "black white burger", "kiosque a pizzas", "pizza cosy",
    "boite a pizza", "allo pizza", "tutti pizza", "pizza sprint", "rapid pizza", "pomme de pain",
    "la croissanterie", "dunkin", "tim hortons", "krispy kreme", "popeyes", "taco bell", "wok and grill",
    "volfoni", "vapiano", "la tagliatelle", "pizza pai", "nabab kebab", "kebab king", "cojean", "exki",
    "pret a manger", "o 25 degres", "bchef",
    # Coiffure / beauté
    "franck provost", "jean louis david", "saint algue", "dessange", "camille albane", "tchip",
    "coiff and co", "coiff co", "shampoo coiffure", "fabio salsa", "coiffirst", "maniatis", "vog coiffure",
    "mod s hair", "biguine", "pascal coste", "interfaces coiffure", "yves rocher", "body minute",
    "esthetic center", "marionnaud", "sephora", "nocibe", "occitane", "beauty success", "passion beaute",
    "atelier du sourcil", "nails factory", "point soleil", "sun city", "lush", "rituals", "kiko",
    # Alimentation / supérettes
    "carrefour city", "carrefour express", "carrefour market", "carrefour contact", "intermarche", "auchan",
    "franprix", "monoprix", "super u", "systeme u", "hyper u", "utile", "biocoop", "naturalia",
    "la vie claire", "grand frais", "vival", "coccinelle express", "spar", "g20", "leader price",
    "petit casino", "casino shop", "8 a huit", "cavavin", "v and b", "repaire de bacchus",
    # Fleurs / services / mode / animaux
    "monceau fleurs", "rapid flore", "au nom de la rose", "bergamotte", "5 a sec", "5asec", "mister minit",
    "la halle aux vetements", "la halle aux chaussures", "camaieu", "kiabi", "celio", "promod", "etam",
    "undiz", "pimkie", "armand thiery", "devred", "bonobo", "gemo", "eram", "minelli", "san marina",
    "maxi zoo", "animalis", "jardiland", "truffaut", "relay",
    # Sport
    "basic fit", "fitness park", "orange bleue", "keep cool", "neoness", "magic form", "movida",
    # Bâtiment (réseaux et franchises)
    "illico travaux", "daniel moquet", "maison des travaux", "avenir renovations", "hellio",
    "cocorico isolation", "leroy merlin", "castorama", "brico depot", "bricomarche", "mr bricolage",
    "weldom", "point p", "gedimat", "bigmat",
]
_PHRASE_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in sorted(set(_PHRASES), key=len, reverse=True)) + r")\b")


def chain_match(*names: str | None) -> str:
    """Renvoie la marque de chaîne détectée ('' si aucune)."""
    for n in names:
        if not n:
            continue
        # norm() : "Domino's Pizza" -> "domino s pizza", "Coiff&Co" -> "coiff co"
        m = _PHRASE_RE.search(" " + norm(n) + " ")
        if m:
            return m.group(1)
    return ""


def is_chain(*names: str | None) -> bool:
    return bool(chain_match(*names))
