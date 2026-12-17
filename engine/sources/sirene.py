"""Répertoire SIRENE via l'API Recherche d'entreprises (data.gouv.fr, sans clé, 7 requêtes/s max).

On s'en sert pour : trouver les entreprises d'un secteur (par département ou autour d'un point),
vérifier qu'elles sont actives, récupérer le nom du dirigeant, la date de création, l'effectif,
et surtout respecter l'opposition au démarchage (`opposition_diffusion_commerciale`).
"""

from __future__ import annotations

import sys
from collections.abc import Iterator

from .. import config, http
from ..geo import dept_from_cp
from ..text import clean_address, person_name, smart_title

TRANCHES = {
    "NN": "", "00": "0 salarié", "01": "1 à 2 salariés", "02": "3 à 5 salariés", "03": "6 à 9 salariés",
    "11": "10 à 19 salariés", "12": "20 à 49 salariés", "21": "50 à 99 salariés", "22": "100 à 199 salariés",
    "31": "200 à 249 salariés", "32": "250 à 499 salariés", "41": "500 à 999 salariés",
    "42": "1 000 à 1 999 salariés", "51": "2 000 à 4 999 salariés", "52": "5 000 à 9 999 salariés",
    "53": "10 000 salariés et plus",
}
SMALL_STAFF = {"01", "02", "03", "11"}
BIG_STAFF = {"21", "22", "31", "32", "41", "42", "51", "52", "53"}


PROTECTED = "[PROTÉGÉ]"


def _num(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _protected(*objs: dict | None) -> bool:
    """Fiche en diffusion partielle : l'INSEE masque les données personnelles par '[PROTÉGÉ]'."""
    for o in objs:
        if not o:
            continue
        for k in ("adresse", "latitude", "nom_complet", "libelle_commune"):
            if PROTECTED in str(o.get(k) or ""):
                return True
    return False


def _pages(path: str, params: dict, max_pages: int, label: str, quiet: bool = False) -> Iterator[dict]:
    page = 1
    total_pages = None
    while page <= max_pages and (total_pages is None or page <= total_pages):
        p = dict(params, page=page, per_page=25)
        try:
            d = http.get_json(config.SIRENE_API + path, p, timeout=60)
        except http.HttpError as e:
            if e.status in (400, 404):  # au-delà de la dernière page autorisée
                break
            raise
        total_pages = d.get("total_pages") or 0
        if page == 1 and not quiet:
            print(f"  SIRENE {label} : {d.get('total_results')} entreprises", file=sys.stderr)
        yield from d.get("results", [])
        page += 1


def search(naf: list[str], departement: str | None = None, max_pages: int = 400, **extra) -> Iterator[dict]:
    params = {"activite_principale": ",".join(naf), "etat_administratif": "A",
              "limite_matching_etablissements": 20, **extra}
    if departement:
        params["departement"] = departement
    yield from _pages("/search", params, max_pages, f"{','.join(naf)} {departement or 'France'}")


def near(lat: float, lon: float, radius_km: float, naf: list[str], max_pages: int = 400) -> Iterator[dict]:
    params = {"lat": lat, "long": lon, "radius": min(radius_km, 50), "activite_principale": ",".join(naf),
              "limite_matching_etablissements": 20}
    yield from _pages("/near_point", params, max_pages, f"{len(naf)} codes NAF à {radius_km} km")


def lookup(siret: str) -> tuple[dict | None, dict | None]:
    """Fiche entreprise + établissement correspondant à un SIRET."""
    try:
        d = http.get_json(config.SIRENE_API + "/search", {"q": siret, "limite_matching_etablissements": 5},
                          timeout=60, ttl_hours=24 * 7)
    except Exception as e:  # noqa: BLE001
        print(f"  ! SIRENE {siret} : {e}", file=sys.stderr)
        return None, None
    for r in d.get("results", []):
        for e in (r.get("matching_etablissements") or []) + [r.get("siege") or {}]:
            if e.get("siret") == siret:
                return r, e
        if r.get("siren") == siret[:9]:
            return r, None
    return None, None


ALL_DEPTS = [f"{i:02d}" for i in range(1, 96) if i != 20] + ["2A", "2B", "971", "972", "973", "974", "976"]


def rge_index(depts: list[str] | None = None, workers: int = 4) -> dict[str, tuple[str, dict]]:
    """SIRET -> (raison d'exclusion, champs utiles) pour toutes les entreprises RGE actives.

    ~2 500 requêtes pour toute la France (≈ 8 min la première fois, puis cache disque 3 jours) :
    bien plus rapide que des milliers de recherches une par une, et permet de classer TOUS les candidats.
    Chaque fiche est réduite dès sa lecture à ce dont la chasse se sert : l'index tient en peu de mémoire.
    """
    from concurrent.futures import ThreadPoolExecutor

    def one(dept: str) -> list[tuple[str, str, dict]]:
        rows: list[tuple[str, str, dict]] = []
        try:
            for r in _pages("/search", {"est_rge": "true", "departement": dept, "etat_administratif": "A",
                                        "limite_matching_etablissements": 20}, 400, f"RGE {dept}", quiet=True):
                small = slim(r)
                for e in (r.get("matching_etablissements") or []) + [r.get("siege") or {}]:
                    if not e.get("siret"):
                        continue
                    e = _pick(e, E_KEYS)
                    why = exclusion(small, e)
                    rows.append((e["siret"], why, {} if why else _pick(to_fields(small, e), INDEX_FIELDS)))
        except Exception as ex:  # noqa: BLE001
            print(f"  ! SIRENE RGE {dept} : {ex}", file=sys.stderr)
        return rows

    out: dict[str, tuple[str, dict]] = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for rows in ex.map(one, depts or ALL_DEPTS):
            for siret, why, fields in rows:
                out.setdefault(siret, (why, fields))
    return out


# Champs SIRENE recopiés sur un prospect de la chasse RGE (le reste vient déjà de l'ADEME)
INDEX_FIELDS = ("boss", "bossRole", "legal", "created", "staff", "staffCode", "individual", "nbEtab", "naf")
R_KEYS = ("siren", "nom_complet", "nom_raison_sociale", "etat_administratif", "opposition_diffusion_commerciale",
          "statut_diffusion", "tranche_effectif_salarie", "categorie_entreprise", "nombre_etablissements_ouverts",
          "nature_juridique", "date_creation", "activite_principale")
E_KEYS = ("siret", "etat_administratif", "activite_principale", "statut_diffusion_etablissement", "liste_enseignes",
          "nom_commercial", "adresse", "code_postal", "libelle_commune", "latitude", "longitude", "date_creation")
BOSS_KEYS = ("type_dirigeant", "nom", "prenoms", "qualite")


def _pick(d: dict | None, keys: tuple[str, ...]) -> dict:
    return {k: d[k] for k in keys if d and d.get(k) not in (None, "", [])}


def slim(r: dict) -> dict:
    """Copie réduite d'une fiche entreprise : seulement les champs dont le moteur se sert."""
    out = _pick(r, R_KEYS)
    out["siege"] = _pick(r.get("siege"), E_KEYS)
    out["dirigeants"] = [_pick(d, BOSS_KEYS) for d in (r.get("dirigeants") or [])[:4]]
    c = r.get("complements") or {}
    out["complements"] = {k: c[k] for k in ("est_entrepreneur_individuel", "est_rge") if c.get(k)}
    return out


def establishments(r: dict, naf: set[str] | None = None) -> list[dict]:
    """Établissements actifs (et du bon secteur) d'un résultat."""
    etabs = r.get("matching_etablissements") or []
    if not etabs and r.get("siege"):
        etabs = [r["siege"]]
    out = []
    for e in etabs:
        if e.get("etat_administratif") != "A":
            continue
        if naf and e.get("activite_principale") not in naf:
            continue
        out.append(e)
    return out


def is_individual(r: dict) -> bool:
    return str(r.get("nature_juridique") or "").startswith("1") or bool(
        (r.get("complements") or {}).get("est_entrepreneur_individuel"))


def exclusion(r: dict, e: dict | None = None, max_etab: int = 3) -> str:
    """Raison d'écarter l'entreprise ('' si elle est prospectable)."""
    if r.get("etat_administratif") != "A":
        return "entreprise fermée"
    if e is not None and e.get("etat_administratif") != "A":
        return "établissement fermé"
    if r.get("opposition_diffusion_commerciale"):
        return "s'oppose à la prospection commerciale (registre SIRENE)"
    if (r.get("statut_diffusion") == "P" or (e is not None and e.get("statut_diffusion_etablissement") == "P")
            or _protected(r, e)):
        return "données protégées (diffusion partielle)"
    if (r.get("tranche_effectif_salarie") or "") in BIG_STAFF:
        return "trop grande entreprise"
    if r.get("categorie_entreprise") in ("ETI", "GE"):
        return "trop grande entreprise"
    n = r.get("nombre_etablissements_ouverts") or 0
    if not is_individual(r) and n > max_etab:
        return f"réseau de {n} établissements"
    return ""


def display_name(r: dict, e: dict | None) -> str:
    """Nom commercial (enseigne) en priorité, sinon raison sociale, proprement capitalisé."""
    cands = []
    if e:
        cands += list(e.get("liste_enseignes") or []) + [e.get("nom_commercial")]
    cands += [(r.get("siege") or {}).get("nom_commercial"), r.get("nom_raison_sociale")]
    for c in cands:
        if c and c.strip() and c.strip().upper() not in {"NON RENSEIGNE", "NEANT", "-"}:
            return smart_title(c)
    full = r.get("nom_complet") or ""
    return smart_title(full.split(" (")[0])


def boss(r: dict) -> tuple[str, str]:
    for d in r.get("dirigeants") or []:
        if d.get("type_dirigeant") == "personne physique" and (d.get("nom") or d.get("prenoms")):
            return person_name(d.get("prenoms"), d.get("nom")), smart_title(d.get("qualite") or "")
    return "", ""


def street(e: dict) -> str:
    """Adresse sans le code postal et la ville (ils ont leurs propres champs)."""
    adr = (e.get("adresse") or "").strip()
    cp = e.get("code_postal") or ""
    if cp and cp in adr:
        adr = adr[: adr.rfind(cp)].strip()
    return clean_address(adr)


def to_fields(r: dict, e: dict | None) -> dict:
    """Champs normalisés communs à toutes les campagnes."""
    e = e or r.get("siege") or {}
    b, role = boss(r)
    legal = smart_title((r.get("nom_complet") or "").split(" (")[0])
    return {
        "siret": e.get("siret") or "",
        "naf": e.get("activite_principale") or r.get("activite_principale") or "",
        "name": display_name(r, e),
        "legal": legal,
        "boss": b,
        "bossRole": role,
        "addr": street(e),
        "cp": e.get("code_postal") or "",
        "city": smart_title(e.get("libelle_commune") or ""),
        "dept": dept_from_cp(e.get("code_postal")),
        "lat": _num(e.get("latitude")),
        "lon": _num(e.get("longitude")),
        "created": r.get("date_creation") or "",
        "etabCreated": e.get("date_creation") or "",
        "staffCode": r.get("tranche_effectif_salarie") or "",
        "staff": TRANCHES.get(r.get("tranche_effectif_salarie") or "", ""),
        "individual": is_individual(r),
        "nbEtab": r.get("nombre_etablissements_ouverts") or 0,
        "rgeFlag": bool((r.get("complements") or {}).get("est_rge")),
    }
