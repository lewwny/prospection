"""Secteurs ciblés : codes NAF (SIRENE), étiquettes OpenStreetMap, valeur commerciale.

Deux campagnes :
- "site"     : sites vitrines vendus à distance, toute la France (artisans du bâtiment, santé libérale, coachs)
- "fidelino" : cartes de fidélité Fidelino, démarchage terrain autour de chez toi (commerces, restos, beauté)
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Sector:
    key: str
    camp: str  # "site" | "fidelino"
    label: str  # métier lisible
    naf: tuple[str, ...] = ()
    osm: tuple[tuple[str, str], ...] = ()  # (clé, valeur regex) OpenStreetMap
    value: int = 0  # bonus de score : intérêt commercial du métier (0 à 10)
    freq: int = 0  # Fidelino : fréquence de visite des clients (0 à 3)
    notes: str = ""
    tags: tuple[str, ...] = field(default=())


SECTORS: list[Sector] = [
    # ---------------- Sites vitrines : artisans du bâtiment ----------------
    Sector("plombier", "site", "Plombier / chauffagiste", ("43.22A", "43.22B"),
           (("craft", "plumber|hvac|heating_engineer"),), value=10),
    Sector("electricien", "site", "Électricien", ("43.21A",), (("craft", "electrician"),), value=9),
    Sector("couvreur", "site", "Couvreur / charpentier", ("43.91A", "43.91B"),
           (("craft", "roofer|carpenter"),), value=10),
    Sector("menuisier", "site", "Menuisier / serrurier", ("43.32A", "43.32B"),
           (("craft", "carpenter|joiner|window_construction|locksmith|metal_construction"),), value=8),
    Sector("macon", "site", "Maçon", ("43.99C", "41.20A"), (("craft", "builder|stonemason"),), value=9),
    Sector("peintre", "site", "Peintre / plaquiste", ("43.34Z", "43.31Z"),
           (("craft", "painter|plasterer"),), value=6),
    Sector("carreleur", "site", "Carreleur / solier", ("43.33Z",), (("craft", "tiler|floorer"),), value=6),
    Sector("isolation", "site", "Isolation", ("43.29A",), (("craft", "insulation"),), value=5),
    Sector("renovation", "site", "Rénovation / finitions", ("43.39Z",), (), value=6),
    Sector("paysagiste", "site", "Paysagiste", ("81.30Z",), (("craft", "gardener|landscaper"),), value=7),
    # ---------------- Sites vitrines : santé libérale & coachs ----------------
    Sector("therapeute", "site", "Thérapeute (ostéo, naturo, sophro, psy…)", ("86.90F",),
           (("healthcare", "alternative|psychotherapist|counselling|osteopath"),), value=8),
    Sector("reeducation", "site", "Kiné, podologue, orthophoniste…", ("86.90E",),
           (("healthcare", "physiotherapist|podiatrist|speech_therapist|occupational_therapist"),), value=5),
    Sector("coach", "site", "Coach sportif / prof (yoga, danse, arts martiaux…)", ("85.51Z",),
           (("leisure", "fitness_centre|sports_centre"),), value=8),
    Sector("salle-sport", "site", "Salle de sport / studio", ("93.13Z",), (), value=5),
    # ---------------- Fidelino : commerces de proximité ----------------
    Sector("boulangerie", "fidelino", "Boulangerie / pâtisserie", ("10.71C", "10.71D", "47.24Z"),
           (("shop", "bakery|pastry|confectionery|chocolate"),), freq=3),
    Sector("cafe-bar", "fidelino", "Café / bar / tabac", ("56.30Z", "47.26Z"),
           (("amenity", "cafe|bar|pub"), ("shop", "tobacco|e-cigarette")), freq=3),
    Sector("snack", "fidelino", "Restauration rapide (kebab, pizza, burger…)", ("56.10C",),
           (("amenity", "fast_food|ice_cream"),), freq=3),
    Sector("restaurant", "fidelino", "Restaurant", ("56.10A", "56.10B"), (("amenity", "restaurant"),), freq=2),
    Sector("boucherie", "fidelino", "Boucherie / charcuterie / poissonnerie", ("47.22Z", "10.13B", "47.23Z"),
           (("shop", "butcher|seafood"),), freq=3),
    Sector("epicerie", "fidelino", "Primeur / épicerie / fromagerie", ("47.21Z", "47.29Z", "47.11B", "47.11C"),
           (("shop", "greengrocer|convenience|deli|cheese|farm|organic|coffee|tea"),), freq=3),
    Sector("caviste", "fidelino", "Caviste", ("47.25Z",), (("shop", "wine|alcohol|beverages"),), freq=1),
    Sector("presse", "fidelino", "Presse / librairie / papeterie", ("47.62Z", "47.61Z"),
           (("shop", "newsagent|books|stationery"),), freq=2),
    Sector("coiffeur", "fidelino", "Coiffeur / barbier", ("96.02A",), (("shop", "hairdresser|barber"),), freq=3),
    Sector("beaute", "fidelino", "Institut de beauté / onglerie", ("96.02B",),
           (("shop", "beauty|cosmetics|nails"),), freq=2),
    Sector("bien-etre", "fidelino", "Spa / massage / bien-être", ("96.04Z",), (("shop", "massage"),), freq=2),
    Sector("fleuriste", "fidelino", "Fleuriste / animalerie", ("47.76Z",), (("shop", "florist|pet"),), freq=1),
    Sector("pressing", "fidelino", "Pressing / laverie / cordonnerie", ("96.01B", "96.01A", "95.23Z"),
           (("shop", "dry_cleaning|laundry|shoe_repair"), ("craft", "shoemaker|key_cutter")), freq=2),
    Sector("toilettage", "fidelino", "Toiletteur / tatoueur / services", ("96.09Z",),
           (("shop", "pet_grooming|tattoo"),), freq=1),
    Sector("mode", "fidelino", "Vêtements / chaussures / accessoires", ("47.71Z", "47.72A", "47.77Z"),
           (("shop", "clothes|shoes|boutique|jewelry|bag"),), freq=1),
]

BY_KEY = {s.key: s for s in SECTORS}
NAF_TO_SECTOR: dict[str, Sector] = {}
for _s in SECTORS:
    for _n in _s.naf:
        NAF_TO_SECTOR.setdefault(_n, _s)


def camp_sectors(camp: str, keys: list[str] | None = None) -> list[Sector]:
    out = [s for s in SECTORS if s.camp == camp]
    if keys:
        wanted = set(keys)
        out = [s for s in out if s.key in wanted]
    return out


def sector_for_naf(naf: str | None, camp: str | None = None) -> Sector | None:
    s = NAF_TO_SECTOR.get(naf or "")
    if s and camp and s.camp != camp:
        return None
    return s


# Métier précis d'après le code NAF (campagne « site », bâtiment) : (secteur, libellé).
# Un code absent de cette liste = activité hors cible (holding, négoce, bureau d'études…).
NAF_JOB: dict[str, tuple[str, str]] = {
    "41.20A": ("macon", "Constructeur de maisons"),
    "41.20B": ("macon", "Entreprise de construction"),
    "43.12A": ("macon", "Terrassier"),
    "43.12B": ("macon", "Terrassier"),
    "43.21A": ("electricien", "Électricien"),
    "43.22A": ("plombier", "Plombier"),
    "43.22B": ("plombier", "Chauffagiste / climaticien"),
    "43.29A": ("isolation", "Isolation"),
    "43.29B": ("renovation", "Installateur"),
    "43.31Z": ("peintre", "Plâtrier / plaquiste"),
    "43.32A": ("menuisier", "Menuisier"),
    "43.32B": ("menuisier", "Serrurier / métallier"),
    "43.32C": ("menuisier", "Agenceur"),
    "43.33Z": ("carreleur", "Carreleur / solier"),
    "43.34Z": ("peintre", "Peintre"),
    "43.39Z": ("renovation", "Rénovation / finitions"),
    "43.91A": ("couvreur", "Charpentier"),
    "43.91B": ("couvreur", "Couvreur"),
    "43.99A": ("couvreur", "Étancheur"),
    "43.99B": ("menuisier", "Métallier"),
    "43.99C": ("macon", "Maçon"),
    "43.99D": ("renovation", "Ravalement / travaux spécialisés"),
    "81.30Z": ("paysagiste", "Paysagiste"),
    "71.11Z": ("renovation", "Architecte"),
}

# RGE : domaine de travaux -> (secteur, métier lisible)
RGE_DOMAIN_JOB = {
    "Pompe à chaleur : chauffage": ("plombier", "Chauffagiste (pompes à chaleur)"),
    "Chaudière condensation ou micro-cogénération gaz ou fioul": ("plombier", "Chauffagiste"),
    "Chauffe-Eau Thermodynamique": ("plombier", "Plombier chauffagiste"),
    "Chaudière bois": ("plombier", "Chauffagiste (bois)"),
    "Poêle ou insert bois": ("plombier", "Installateur poêles à bois"),
    "Chauffage et/ou eau chaude solaire": ("plombier", "Installateur chauffage solaire"),
    "Radiateurs électriques, dont régulation.": ("electricien", "Électricien"),
    "Panneaux solaires photovoltaïques": ("electricien", "Installateur panneaux solaires"),
    "Ventilation mécanique": ("electricien", "Électricien (ventilation)"),
    "Fenêtres, volets, portes donnant sur l'extérieur": ("menuisier", "Menuisier (fenêtres, portes)"),
    "Fenêtres de toit": ("couvreur", "Couvreur (fenêtres de toit)"),
    "Isolation des toitures terrasses ou des toitures par l'extérieur": ("couvreur", "Couvreur isolation"),
    "Isolation des murs par l'extérieur": ("isolation", "Façadier / isolation extérieure"),
    "Isolation par l'intérieur des murs ou rampants de toitures  ou plafonds": ("isolation", "Isolation intérieure"),
    "Isolation des combles perdus": ("isolation", "Isolation des combles"),
    "Isolation des planchers bas": ("isolation", "Isolation"),
    "Projet complet de rénovation": ("renovation", "Rénovation globale"),
    "Architecte": ("renovation", "Architecte"),
    "Audit énergétique Maison individuelle": ("renovation", "Auditeur énergétique"),
    "Audit énergétique Logement collectif": ("renovation", "Auditeur énergétique"),
}
# Domaines purement "bureau d'études" : peu intéressants pour un site vitrine grand public
RGE_LOW_INTEREST = {
    "Etude thermique reglementaire", "Etude ACV", "Etude solaire photovoltaïque", "Etude forage géothermique",
    "Etude bois énergie", "Etude eclairage", "Commisionnement", "Etude solaire thermique",
    "Etude système technique bâtiment", "Etude enveloppe du bâtiment",
}
