"""Les chasses : on assemble les sources, on exclut, on enrichit, on note.

- sites_rge   : artisans RGE sans vrai site (toute la France) -> campagne « site »
- sites_osm   : artisans / praticiens / coachs repérés sur OpenStreetMap sans site -> « site »
- sites_sirene: praticiens et coachs récemment installés (contacts à trouver avec l'IA) -> « site »
- local       : commerces autour de chez toi pour Fidelino -> « fidelino »
"""

from __future__ import annotations

import sys
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from . import chains, config, contacts, websites
from .geo import dept_from_cp, km, meters, official_city
from .phones import parse_one
from .score import score_fid, score_site
from .sectors import BY_KEY, NAF_JOB, RGE_DOMAIN_JOB, RGE_LOW_INTEREST, camp_sectors, sector_for_naf
from .sources import osm, rge, sirene
from .text import same_words, similarity, smart_title

GOOD_WEB = {"none", "domain", "social", "directory", "free"}


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


class Filters:
    """Ce qu'on ne veut plus voir : déjà envoyés dans l'app, liste « ne plus contacter »."""

    def __init__(self, seen: Iterable[str] = (), blacklist: Iterable[str] = ()):
        self.seen = set(seen)
        self.black = {k.strip().lower() for k in blacklist if k}

    def blocked(self, rec: dict) -> str:
        if rec.get("id") in self.seen:
            return "déjà dans l'app"
        keys = {rec.get("id"), rec.get("siret"), (rec.get("siret") or "")[:9], rec.get("email"), rec.get("telE164")}
        for k in keys:
            if k and str(k).lower() in self.black:
                return "liste « ne plus contacter »"
        return ""


def _phone_fields(raw_list: list[str]) -> dict:
    """Choisit le meilleur numéro (mobile d'abord) et garde le second."""
    phones = []
    for r in raw_list:
        p = parse_one(r)
        if p and p.e164 not in {x.e164 for x in phones}:
            phones.append(p)
    order = {"mobile": 0, "fixe": 1, "voip": 2, "special": 3}
    phones.sort(key=lambda x: order[x.kind])
    out = {"tel": "", "telE164": "", "telKind": "", "mob": False, "tel2": ""}
    if phones:
        out.update(tel=phones[0].national, telE164=phones[0].e164, telKind=phones[0].kind,
                   mob=phones[0].is_mobile)
    if len(phones) > 1:
        out["tel2"] = phones[1].national
    return out


def _email_fields(emails: list[str]) -> dict:
    # préfère une adresse sur domaine propre (plus fiable), sinon la générique
    emails = [e for e in emails if e]
    if not emails:
        return {"email": "", "emailKind": ""}
    own = [e for e in emails if not contacts.is_generic(e)]
    e = own[0] if own else emails[0]
    return {"email": e, "emailKind": "pro" if e in own else "perso"}


def _web_fields(urls: list[str]) -> dict:
    kinds = {}
    for u in urls:
        kinds.setdefault(contacts.classify_url(u), u)
    for k in ("site", "free", "social", "directory"):
        if k in kinds:
            out = {"web": kinds[k], "webKind": k}
            if "social" in kinds:
                host = contacts.url_host(kinds["social"])
                out["fb" if "facebook" in host or host.startswith("fb.") else "ig"] = kinds["social"]
            return out
    return {"web": "", "webKind": "none"}


def polish(recs: list[dict]) -> None:
    """Noms de communes officiels (accents) et nom d'affichage naturel pour les entrepreneurs individuels."""
    with ThreadPoolExecutor(max_workers=8) as ex:
        cities = list(ex.map(lambda r: official_city(r.get("cp"), r.get("city")), recs))
    for r, c in zip(recs, cities):
        if c:
            r["city"] = c
        if r.get("legal") and same_words(r.get("name"), r.get("legal")):
            r["name"] = r["legal"]


def finalize(rec: dict, camp: str, batch: str, today: date | None = None) -> dict:
    if camp == "site":
        sc, g, why, warn = score_site(rec, today)
    else:
        sc, g, why, warn = score_fid(rec, today)
    rec.update(score=sc, grade=g, why=why, warn=warn, batch=batch, camp="site" if camp == "site" else "fid")
    sec = BY_KEY.get(rec.get("sec") or "")
    if not rec.get("job") and sec:
        rec["job"] = sec.label
    # nettoyage : on ne publie que ce qui sert dans l'app
    keep = ("id", "camp", "sec", "job", "name", "legal", "boss", "bossRole", "addr", "cp", "city", "dept", "lat",
            "lon", "dist", "tel", "tel2", "telE164", "telKind", "mob", "email", "emailKind", "web", "webKind", "fb",
            "ig", "hours", "siret", "naf", "created", "etabCreated", "staff", "staffCode", "individual", "nbEtab",
            "hasSign", "osm", "rge", "rgeSince", "rgeUntil", "org", "cert", "maybeSite", "domainFound", "siteCheck",
            "score", "grade", "why", "warn", "src", "batch")
    out = {k: rec[k] for k in keep if rec.get(k) not in (None, "", [], False)}
    if out.get("lat") is not None:
        out["lat"] = round(out["lat"], 5)
        out["lon"] = round(out["lon"], 5)
    if out.get("legal") and contacts.clean_email(out.get("legal")):
        out.pop("legal")
    if out.get("legal", "").lower() == out.get("name", "").lower():
        out.pop("legal", None)
    return out


# --------------------------------------------------------------------------------------------
# Sites vitrines : artisans RGE
# --------------------------------------------------------------------------------------------

def _rge_job(domaines: set[str]) -> tuple[str, str, list[str]]:
    useful = sorted(d for d in domaines if d not in RGE_LOW_INTEREST)
    votes: dict[str, int] = {}
    job = ""
    for d in useful:
        sec, label = RGE_DOMAIN_JOB.get(d, ("renovation", ""))
        votes[sec] = votes.get(sec, 0) + 1
        job = job or label
    sec = max(votes, key=votes.get) if votes else "renovation"
    jobs = [RGE_DOMAIN_JOB[d][1] for d in useful if d in RGE_DOMAIN_JOB and RGE_DOMAIN_JOB[d][0] == sec]
    return sec, (jobs[0] if jobs else job or BY_KEY[sec].label), useful


def sites_rge(limit: int = 300, filters: Filters | None = None, depts: list[str] | None = None,
              batch: str = "", workers: int = 4, max_share: float = 0.3,
              http_verify: bool = config.HTTP_VERIFY) -> list[dict]:
    """Artisans RGE (toute la France) sans vrai site, joignables, vérifiés dans SIRENE, classés.

    Toutes les fiches SIRENE des entreprises RGE sont téléchargées d'un coup, pour classer TOUS les
    candidats (et pas seulement un échantillon) : on garde les meilleurs, avec au plus `max_share`
    du lot dans un même métier pour garder de la variété.
    """
    filters = filters or Filters()
    batch = batch or f"{date.today().isoformat()}-sites-rge"
    today = date.today().isoformat()
    log("1/5 Téléchargement de la liste RGE de l'ADEME…")
    comps = rge.group(rge.fetch_rows("*"))
    n_net = rge.mark_networks(comps)
    log(f"   {len(comps)} entreprises RGE, {n_net} écartées car en réseau / franchise")

    cands = []
    skipped: dict[str, int] = {}

    def skip(why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1

    for c in comps.values():
        if c.network:
            skip("réseau / franchise")
            continue
        if not c.particulier:
            skip("ne travaille pas pour les particuliers")
            continue
        if not (c.domaines - RGE_LOW_INTEREST):
            skip("bureau d'études uniquement")
            continue
        dept = dept_from_cp(c.cp)
        if depts and dept not in depts:
            continue
        if chains.is_chain(c.name):
            skip("chaîne / franchise")
            continue
        if c.until and c.until < today:
            skip("certification RGE expirée")
            continue
        sec, job, useful = _rge_job(c.domaines)
        rec = {"id": "s" + c.siret, "siret": c.siret, "name": smart_title(c.name), "sec": sec, "job": job,
               "addr": smart_title(c.address), "cp": c.cp, "city": smart_title(c.city), "dept": dept,
               "lat": c.lat, "lon": c.lon, "rge": useful, "rgeSince": c.since, "rgeUntil": c.until,
               "org": sorted(c.organismes), "cert": c.cert_url, "src": ["rge"]}
        rec.update(_phone_fields(c.phones))
        rec.update(_email_fields([e for e in c.emails if not contacts.email_problem(e, check_dns=False)]))
        rec.update(_web_fields(c.sites))
        if rec["webKind"] == "none" and rec.get("emailKind") == "pro":
            rec["webKind"] = "probable"
        if rec["webKind"] == "site":
            skip("a déjà un site")
            continue
        if not rec.get("tel"):
            skip("pas de téléphone")
            continue
        b = filters.blocked(rec)
        if b:
            skip(b)
            continue
        rec["_pre"] = score_site(rec)[0]
        cands.append(rec)
    log(f"   {len(cands)} candidats sans vrai site. Écartés : " + ", ".join(f"{k} {v}" for k, v in skipped.items()))

    log("2/5 Fiches SIRENE de toutes les entreprises RGE (≈ 8 min la première fois, ensuite en cache)…")
    index = sirene.rge_index(sorted({r["dept"] for r in cands}) if depts else None, workers)
    log(f"   {len(index)} établissements RGE actifs dans SIRENE")
    kept: list[dict] = []
    unresolved: list[dict] = []
    excluded: dict[str, int] = {}
    for rec in cands:
        hit = index.get(rec["siret"])
        if hit is None:
            unresolved.append(rec)
            continue
        why, fields = hit
        if why:
            excluded[why] = excluded.get(why, 0) + 1
        else:
            _add_sirene(rec, fields)
            kept.append(rec)
    # Les absents de l'index (fermés, ou pas encore marqués RGE chez SIRENE) : on vérifie les meilleurs un par un
    unresolved.sort(key=lambda r: r["_pre"], reverse=True)
    if unresolved:
        log(f"   {len(unresolved)} absents de l'index SIRENE : vérification des {min(150, len(unresolved))} meilleurs")
        kept += _sirene_check(unresolved[:150], "site", workers)
    if excluded:
        log("   Écartés par SIRENE : " + ", ".join(f"{k} {v}" for k, v in sorted(excluded.items(), key=lambda x: -x[1])))

    log("3/5 Métier précis (code NAF) et score…")
    off = 0
    final = []
    for rec in kept:
        naf = rec.get("naf")
        if naf:
            if naf not in NAF_JOB:
                off += 1
                continue
            rec["sec"], rec["job"] = NAF_JOB[naf]
        rec["_s"] = score_site(rec)[0]
        final.append(rec)
    log(f"   {off} écartés car hors bâtiment (holding, négoce, bureau d'études…)")
    final.sort(key=lambda r: r["_s"], reverse=True)

    # 4/5 Site non déclaré ? (domaine de l'email pro, puis domaines devinés à partir du nom)
    pool = diversify(final, int(limit * 1.4) + 40, max_share)
    log(f"4/5 Recherche de sites non déclarés pour les {len(pool)} meilleurs (DNS"
        f"{' + ouverture des pages' if http_verify else ''})…")

    def check_site(rec: dict) -> None:
        if rec["webKind"] == "probable" and rec.get("email"):
            dom = contacts.email_domain(rec["email"])
            if not contacts.domain_has_site(dom):
                rec["webKind"] = "domain"
            else:
                v = websites.verify(dom, rec["name"], rec.get("telE164", ""), rec.get("city", "")) \
                    if http_verify else "unreachable"
                rec["webKind"] = {"site": "site", "parked": "domain", "other": "none"}.get(v, "probable")
                if rec["webKind"] in ("site", "probable"):
                    rec["web"] = f"https://{dom}"
        if rec["webKind"] != "site":
            websites.check(rec, http_verify)
        rec["siteCheck"] = date.today().isoformat()
        rec["_s"] = score_site(rec)[0]

    with ThreadPoolExecutor(max_workers=16) as ex:
        list(ex.map(check_site, pool))
    found = {k: sum(1 for r in pool if r.get("webKind") == k or (k == "maybe" and r.get("maybeSite")))
             for k in ("site", "probable", "maybe", "domain")}
    log(f"   site trouvé et confirmé : {found['site']}, site probable : {found['probable']}, "
        f"domaine à vérifier : {found['maybe']}, domaine réservé sans site : {found['domain']}")
    pool = [r for r in pool if r["webKind"] != "site"]
    pool.sort(key=lambda r: r["_s"], reverse=True)

    picked = diversify(pool, limit + 40, max_share)
    polish(picked)
    out = [finalize(r, "site", batch) for r in picked]
    out.sort(key=lambda r: r["score"], reverse=True)
    out = [r for r in out if r["grade"] in ("A", "B")][:limit]
    log(f"5/5 {len(out)} prospects retenus (A : {sum(r['grade'] == 'A' for r in out)}, "
        f"B : {sum(r['grade'] == 'B' for r in out)}) sur {len(final)} candidats vérifiés")
    return out


def diversify(recs: list[dict], n: int, max_share: float, key: str = "sec") -> list[dict]:
    """Prend les meilleurs (liste déjà triée) en limitant la part d'un même métier."""
    cap = max(1, int(n * max_share))
    counts: dict[str, int] = {}
    picked, rest = [], []
    for r in recs:
        k = r.get(key) or ""
        if counts.get(k, 0) < cap:
            counts[k] = counts.get(k, 0) + 1
            picked.append(r)
        else:
            rest.append(r)
        if len(picked) >= n:
            return picked
    return picked + rest[: n - len(picked)]


def _add_sirene(rec: dict, fields: dict) -> None:
    """Recopie sur un prospect les champs utiles de sa fiche SIRENE."""
    for k in sirene.INDEX_FIELDS:
        if fields.get(k) not in (None, ""):
            rec[k] = fields[k]
    rec["src"] = list(dict.fromkeys(rec.get("src", []) + ["sirene"]))


def _apply_sirene(rec: dict, r: dict, e: dict | None) -> str:
    """Complète un prospect avec sa fiche SIRENE. Renvoie la raison d'exclusion ('' si on garde)."""
    why = sirene.exclusion(r, e)
    if not why:
        _add_sirene(rec, sirene.to_fields(r, e))
    return why


def _sirene_check(pool: list[dict], camp: str, workers: int) -> list[dict]:
    """Vérifie une liste de prospects un par un dans SIRENE (recherche par SIRET)."""
    excluded: dict[str, int] = {}
    kept: list[dict] = []

    def one(rec: dict) -> tuple[dict, str]:
        r, e = sirene.lookup(rec["siret"])
        if r is None:
            return rec, ""  # introuvable : on garde, sans infos légales
        return rec, _apply_sirene(rec, r, e)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for rec, why in ex.map(one, pool):
            if why:
                excluded[why] = excluded.get(why, 0) + 1
                continue
            rec["_s"] = (score_site if camp == "site" else score_fid)(rec)[0]
            kept.append(rec)
    if excluded:
        log("   Écartés par SIRENE : " + ", ".join(f"{k} {v}" for k, v in excluded.items()))
    return kept


# --------------------------------------------------------------------------------------------
# Sites vitrines : praticiens et coachs (SIRENE, contacts à trouver)
# --------------------------------------------------------------------------------------------

def sites_sirene(depts: list[str], sector_keys: list[str], limit: int = 150, max_months: int = 18,
                 filters: Filters | None = None, batch: str = "") -> list[dict]:
    """Praticiens / coachs installés depuis moins de `max_months` mois : ils construisent leur clientèle.
    Les registres ne donnent pas leurs contacts : Claude les cherche (bouton « Vérifier site et contacts »)."""
    from .score import months_since

    filters = filters or Filters()
    batch = batch or f"{date.today().isoformat()}-sites-sirene"
    secs = camp_sectors("site", sector_keys)
    naf = sorted({n for s in secs for n in s.naf})
    out: dict[str, dict] = {}
    for dept in depts:
        for r in sirene.search(naf, dept, max_pages=60):
            ms = months_since(r.get("date_creation"))
            if ms is None or ms > max_months:
                continue
            for e in sirene.establishments(r, set(naf)):
                if sirene.exclusion(r, e, max_etab=3):
                    continue
                f = sirene.to_fields(r, e)
                if chains.is_chain(f["name"], f["legal"]):
                    continue
                sec = sector_for_naf(f["naf"], "site")
                rec = {"id": "s" + f["siret"], **f, "sec": sec.key if sec else "therapeute", "webKind": "unknown",
                       "src": ["sirene"]}
                if filters.blocked(rec):
                    continue
                out.setdefault(rec["id"], rec)
                break
    polish(list(out.values()))
    recs = [finalize(r, "site", batch) for r in out.values()]
    recs.sort(key=lambda r: r["score"], reverse=True)
    log(f"   {len(recs)} praticiens / coachs récents trouvés, {min(limit, len(recs))} retenus")
    return recs[:limit]


# --------------------------------------------------------------------------------------------
# Fidelino : commerces autour de chez toi (centre réglé dans l'appli)
# --------------------------------------------------------------------------------------------

def local(center: dict | None = None, radius_km: float = config.LOCAL_RADIUS_KM, filters: Filters | None = None,
          batch: str = "", use_osm: bool = True, sector_keys: list[str] | None = None) -> list[dict]:
    """Commerces indépendants autour de `center` = {"lat", "lon", "name"} (réglages de l'appli)."""
    filters = filters or Filters()
    batch = batch or f"{date.today().isoformat()}-fidelino"
    home = center or config.HOME
    if not home:
        raise ValueError("Centre de la chasse locale inconnu : renseigne ta commune dans les réglages.")
    secs = camp_sectors("fidelino", sector_keys)
    naf = sorted({n for s in secs for n in s.naf})
    nafset = set(naf)

    log(f"1/3 Commerces SIRENE dans un rayon de {radius_km} km autour de {home['name']}…")
    cands: dict[str, dict] = {}
    skipped: dict[str, int] = {}
    for r in sirene.near(home["lat"], home["lon"], radius_km, naf):
        for e in sirene.establishments(r, nafset):
            why = sirene.exclusion(r, e)
            f = sirene.to_fields(r, e)
            d = km(home["lat"], home["lon"], f["lat"], f["lon"])
            if d is None or d > radius_km:
                continue
            if not why and chains.is_chain(f["name"], f["legal"]):
                why = "chaîne / franchise"
            if why:
                skipped[why] = skipped.get(why, 0) + 1
                continue
            sec = sector_for_naf(f["naf"], "fidelino")
            rec = {"id": "s" + f["siret"], **f, "sec": sec.key if sec else "", "dist": round(d, 1),
                   "hasSign": bool(e.get("liste_enseignes") or e.get("nom_commercial")), "src": ["sirene"]}
            cands[rec["id"]] = rec
    log(f"   {len(cands)} commerces indépendants actifs. Écartés : "
        + ", ".join(f"{k} {v}" for k, v in sorted(skipped.items(), key=lambda x: -x[1])))

    pois: list[osm.Poi] = []
    if use_osm:
        log("2/3 Vitrines OpenStreetMap (téléphone, horaires)…")
        try:
            pois = osm.around(home["lat"], home["lon"], radius_km, secs)
        except Exception as e:  # noqa: BLE001
            log(f"   ! OpenStreetMap indisponible ({e}) : on continue sans")
    merged = _merge_osm(cands, pois, home)
    log(f"   {merged} vitrines rapprochées des fiches SIRENE")

    log("3/3 Score et tri…")
    polish(list(cands.values()))
    out = []
    for rec in cands.values():
        if filters.blocked(rec):
            continue
        out.append(finalize(rec, "fidelino", batch))
    out.sort(key=lambda r: r["score"], reverse=True)
    log(f"   {len(out)} commerces (A : {sum(r['grade'] == 'A' for r in out)}, B : {sum(r['grade'] == 'B' for r in out)})")
    return out


def _merge_osm(cands: dict[str, dict], pois: list[osm.Poi], home: dict) -> int:
    """Rapproche chaque vitrine OSM de la bonne fiche SIRENE (nom proche + quelques dizaines de mètres)."""
    by_siret = {r["siret"]: r for r in cands.values()}
    matched = 0
    for poi in pois:
        if poi.is_brand or chains.is_chain(poi.name, poi.tag("brand", "operator")):
            continue
        target = by_siret.get(poi.siret) if poi.siret else None
        if target is None:
            best_sc, best_rec = 0.0, None
            for rec in cands.values():
                if rec.get("osm"):
                    continue
                dm = meters(poi.lat, poi.lon, rec.get("lat"), rec.get("lon"))
                if dm is None or dm > 250:
                    continue
                sim = max(similarity(poi.name, rec["name"]), similarity(poi.name, rec.get("legal")))
                same_sec = rec.get("sec") == poi.sector
                sc = sim + (0.15 if same_sec else 0) - dm / 2000
                ok = sim >= 0.6 or (same_sec and dm <= 60 and sim >= 0.35)
                if ok and sc > best_sc:
                    best_sc, best_rec = sc, rec
            target = best_rec
        if target is None:
            # Vitrine connue d'OSM mais absente de SIRENE (ou mal géolocalisée) : on la garde quand même
            d = km(home["lat"], home["lon"], poi.lat, poi.lon)
            target = {"id": poi.id, "name": poi.name, "sec": poi.sector, "lat": poi.lat, "lon": poi.lon,
                      "dist": round(d or 0, 1), "addr": poi.address, "cp": poi.cp, "city": poi.city,
                      "dept": poi.cp[:2], "src": ["osm"]}
            cands[poi.id] = target
        else:
            matched += 1
            target["src"] = list(dict.fromkeys(target.get("src", []) + ["osm"]))
        target["osm"] = poi.id
        target.update({k: v for k, v in _phone_fields([poi.phone] if poi.phone else []).items() if v})
        if poi.email:
            target.update(_email_fields([contacts.clean_email(poi.email)]))
        urls = [u for u in (contacts.clean_url(poi.website),) if u]
        if urls:
            target.update(_web_fields(urls))
        else:
            target.setdefault("webKind", "none")
        if poi.facebook:
            target["fb"] = contacts.clean_url(poi.facebook) if "." in poi.facebook else "https://www.facebook.com/" + poi.facebook
        if poi.instagram:
            target["ig"] = contacts.clean_url(poi.instagram) if "." in poi.instagram else "https://www.instagram.com/" + poi.instagram.lstrip("@")
        if poi.hours:
            target["hours"] = poi.hours
        if not target.get("addr") and poi.address:
            target["addr"] = poi.address
    return matched


# --------------------------------------------------------------------------------------------
# Sites vitrines : artisans / praticiens visibles sur OpenStreetMap
# --------------------------------------------------------------------------------------------

def sites_osm(depts: list[str], sector_keys: list[str] | None = None, limit: int = 200,
              filters: Filters | None = None, batch: str = "", workers: int = 4) -> list[dict]:
    """Pros de la campagne « site » visibles sur la carte, avec téléphone mais sans site."""
    filters = filters or Filters()
    batch = batch or f"{date.today().isoformat()}-sites-osm"
    secs = [s for s in camp_sectors("site", sector_keys) if s.osm]
    pool = []
    for dept in depts:
        try:
            pois = osm.in_departement(dept, secs)
        except Exception as e:  # noqa: BLE001
            log(f"   ! OSM {dept} : {e}")
            continue
        for poi in pois:
            if poi.is_brand or chains.is_chain(poi.name):
                continue
            web = contacts.clean_url(poi.website)
            wk = contacts.classify_url(web) if web else "none"
            if wk == "site" or not poi.phone:
                continue
            rec = {"id": "s" + poi.siret if poi.siret else poi.id, "siret": poi.siret, "name": poi.name,
                   "sec": poi.sector, "lat": poi.lat, "lon": poi.lon, "addr": poi.address, "cp": poi.cp,
                   "city": poi.city, "dept": dept, "web": web, "webKind": wk, "osm": poi.id, "src": ["osm"]}
            rec.update(_phone_fields([poi.phone]))
            if poi.email:
                rec.update(_email_fields([contacts.clean_email(poi.email)]))
            if filters.blocked(rec):
                continue
            pool.append(rec)
    log(f"   {len(pool)} pros sans site avec téléphone sur la carte")
    with_siret = [r for r in pool if r.get("siret")]
    kept = _sirene_check(with_siret, "site", workers) if with_siret else []
    final = kept + [r for r in pool if not r.get("siret")]
    polish(final)
    out = [finalize(r, "site", batch) for r in final]
    out.sort(key=lambda r: r["score"], reverse=True)
    return out[:limit]


__all__ = ["Filters", "sites_rge", "sites_sirene", "sites_osm", "local", "finalize"]
