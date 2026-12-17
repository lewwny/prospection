"""Ligne de commande. Exemples :

  python -m engine check
  python -m engine sites-rge --limit 300
  python -m engine sites-osm --depts 33,69,31 --sectors therapeute,coach
  python -m engine sites-sirene --depts 75,69,13 --sectors therapeute,coach --months 12
  python -m engine local --center "48.60,2.22,Ma commune" --radius 15
  python -m engine pack out/batches/2026-12-17-sites-rge.json --index index_actuel.json
  python -m engine stats out/batches/2026-12-17-fidelino.json
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from . import config, export, hunts


def _filters(a) -> hunts.Filters:
    seen = export.load_ids(Path(a.seen)) if a.seen else set()
    black = export.load_ids(Path(a.blacklist)) if a.blacklist else set()
    if seen or black:
        print(f"Filtres : {len(seen)} déjà dans l'app, {len(black)} en liste « ne plus contacter »", file=sys.stderr)
    return hunts.Filters(seen, black)


def _list(s: str | None) -> list[str] | None:
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


def _save(records: list[dict], batch: str) -> None:
    path = export.write_batch(records, batch)
    csv_path = export.to_csv(records, path.with_suffix(".csv"))
    print(json.dumps({"batch": batch, "file": str(path), "csv": str(csv_path), "count": len(records),
                      "grades": dict(Counter(r.get("grade") for r in records))}, ensure_ascii=False))


def cmd_check(_a) -> int:
    from . import contacts, http
    from .sectors import BY_KEY
    from .sources import osm, sirene

    ok = True
    tests = [
        ("SIRENE", lambda: sirene.lookup("81303900500323")[0] is not None),
        ("RGE ADEME", lambda: http.get_json(config.RGE_API + "/lines", {"size": 1}, ttl_hours=0).get("total", 0) > 0),
        ("DNS", lambda: contacts.has_mx("gmail.com") and bool(contacts.dns("google.com", "MX"))),
        ("OpenStreetMap", lambda: osm.around(48.8566, 2.3522, 1,
                                             [BY_KEY["boulangerie"]]) is not None),
    ]
    for name, fn in tests:
        try:
            res = fn()
            print(f"{'OK ' if res else 'KO '} {name}")
            ok &= bool(res)
        except Exception as e:  # noqa: BLE001
            print(f"KO  {name} : {e}")
            ok = False
    return 0 if ok else 1


def cmd_sites_rge(a) -> int:
    batch = a.batch or f"{date.today().isoformat()}-sites-rge"
    recs = hunts.sites_rge(limit=a.limit, filters=_filters(a), depts=_list(a.depts), batch=batch)
    _save(recs, batch)
    return 0


def cmd_sites_osm(a) -> int:
    batch = a.batch or f"{date.today().isoformat()}-sites-osm"
    recs = hunts.sites_osm(_list(a.depts) or [], _list(a.sectors), limit=a.limit, filters=_filters(a), batch=batch)
    _save(recs, batch)
    return 0


def cmd_sites_sirene(a) -> int:
    batch = a.batch or f"{date.today().isoformat()}-sites-sirene"
    recs = hunts.sites_sirene(_list(a.depts) or [], _list(a.sectors) or ["therapeute", "coach"], limit=a.limit,
                              max_months=a.months, filters=_filters(a), batch=batch)
    _save(recs, batch)
    return 0


def cmd_local(a) -> int:
    batch = a.batch or f"{date.today().isoformat()}-fidelino"
    center = None
    if a.center:
        parts = [x.strip() for x in a.center.split(",")]
        center = {"lat": float(parts[0]), "lon": float(parts[1]), "name": ",".join(parts[2:]) or "centre"}
    recs = hunts.local(center=center, radius_km=a.radius, filters=_filters(a), batch=batch, use_osm=not a.no_osm,
                       sector_keys=_list(a.sectors))
    if a.limit:
        recs = recs[: a.limit]
    _save(recs, batch)
    return 0


def cmd_pack(a) -> int:
    idx = export.pack([Path(f) for f in a.files], Path(a.index) if a.index else None, Path(a.out))
    print(idx)
    return 0


def cmd_stats(a) -> int:
    recs = export.read_batch(Path(a.file))
    print(f"{len(recs)} prospects")
    for key in ("grade", "sec", "dept", "webKind", "emailKind"):
        c = Counter(r.get(key, "-") for r in recs)
        print(f"  {key:10} " + ", ".join(f"{k}: {v}" for k, v in c.most_common(12)))
    print(f"  avec téléphone : {sum(bool(r.get('tel')) for r in recs)}, mobile : {sum(bool(r.get('mob')) for r in recs)}, "
          f"email : {sum(bool(r.get('email')) for r in recs)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m engine", description="Moteur de prospection (sources publiques)")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp) -> None:
        sp.add_argument("--seen", help="Fichier des identifiants déjà dans l'app (export de la base)")
        sp.add_argument("--blacklist", help="Fichier « ne plus contacter » (export de la base)")
        sp.add_argument("--batch", help="Nom du lot (par défaut : date + type)")
        sp.add_argument("--limit", type=int, default=300)

    sub.add_parser("check", help="Teste l'accès à toutes les sources").set_defaults(fn=cmd_check)

    sp = sub.add_parser("sites-rge", help="Artisans RGE sans vrai site (toute la France)")
    common(sp)
    sp.add_argument("--depts", help="Limiter à des départements : 33,40,64")
    sp.set_defaults(fn=cmd_sites_rge)

    sp = sub.add_parser("sites-osm", help="Pros sans site visibles sur OpenStreetMap")
    common(sp)
    sp.add_argument("--depts", required=True)
    sp.add_argument("--sectors", help="Secteurs : plombier,therapeute,coach…")
    sp.set_defaults(fn=cmd_sites_osm)

    sp = sub.add_parser("sites-sirene", help="Praticiens / coachs récemment installés (contacts à trouver)")
    common(sp)
    sp.add_argument("--depts", required=True)
    sp.add_argument("--sectors", default="therapeute,coach")
    sp.add_argument("--months", type=int, default=18)
    sp.set_defaults(fn=cmd_sites_sirene)

    sp = sub.add_parser("local", help="Commerces autour de chez toi (campagne Fidelino)")
    sp.add_argument("--center", default="", help='"lat,lon,Nom" (sinon variable PROSPECTION_HOME)')
    common(sp)
    sp.set_defaults(limit=0)
    sp.add_argument("--radius", type=float, default=config.LOCAL_RADIUS_KM)
    sp.add_argument("--no-osm", action="store_true")
    sp.add_argument("--sectors", help="Secteurs : boulangerie,coiffeur…")
    sp.set_defaults(fn=cmd_local)

    sp = sub.add_parser("pack", help="Prépare les fichiers à publier dans l'app")
    sp.add_argument("files", nargs="+")
    sp.add_argument("--index", help="index.json actuel de l'app (pour ajouter les nouveaux lots)")
    sp.add_argument("--out", default=str(config.OUT / "app"))
    sp.set_defaults(fn=cmd_pack)

    sp = sub.add_parser("stats", help="Résumé d'un lot")
    sp.add_argument("file")
    sp.set_defaults(fn=cmd_stats)

    a = p.parse_args(argv)
    return a.fn(a)
