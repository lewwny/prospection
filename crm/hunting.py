"""Lancer une chasse depuis l'appli : le moteur tourne dans un processus à part (quelques minutes),
puis chaque prospect trouvé entre dans la base, sans doublon."""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from django.conf import settings
from django.utils import timezone

from engine import config as engine_config
from engine import http as engine_http
from engine import hunts as engine_hunts
from engine import websites

from . import backups, services
from .models import AppSettings, Hunt, Prospect

RECHECK_DAYS = 30  # un site vérifié il y a moins de 30 jours n'est pas re-vérifié
KEEP_AWAKE_SECONDS = 240


def _keep_awake(stop: threading.Event) -> None:
    """Offre gratuite de Render : l'appli s'endort après 15 minutes sans visite, même au milieu d'une chasse.

    Pendant la chasse, on la « visite » toutes les 4 minutes par son adresse publique.
    """
    url = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not url:
        return
    while not stop.wait(KEEP_AWAKE_SECONDS):
        try:
            urllib.request.urlopen(url + "/healthz", timeout=20).close()
        except Exception:  # noqa: BLE001 - un réveil raté n'arrête pas la chasse
            pass


def start(kind: str, params: dict, run_now: bool = False) -> Hunt:
    """Crée la chasse et la lance en arrière-plan (ou tout de suite si run_now, pour les tests)."""
    h = Hunt.objects.create(kind=kind, params=params, progress="En attente de démarrage…")
    if run_now or os.environ.get("HUNT_SYNC") == "1":
        run(h.pk)
        h.refresh_from_db()
        return h
    cmd = [sys.executable, str(settings.BASE_DIR / "manage.py"), "run_hunt", str(h.pk)]
    proc = subprocess.Popen(cmd, cwd=settings.BASE_DIR, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True, env=os.environ.copy())
    Hunt.objects.filter(pk=h.pk).update(pid=proc.pid)
    return h


class _LogWriter(io.TextIOBase):
    """Recopie la sortie du moteur dans le journal de la chasse (sauvegardé toutes les 2 s)."""

    def __init__(self, hunt: Hunt, echo):
        self.hunt, self.echo, self.buf, self.last = hunt, echo, "", 0.0
        self.lock = threading.Lock()

    def write(self, s: str) -> int:
        with self.lock:
            if self.echo:
                self.echo.write(s)
            self.buf += s
            while "\n" in self.buf:
                line, self.buf = self.buf.split("\n", 1)
                if line.strip():
                    self.hunt.add_log(line)
            if time.monotonic() - self.last > 2:
                self.flush_db()
        return len(s)

    def flush_db(self) -> None:
        self.last = time.monotonic()
        Hunt.objects.filter(pk=self.hunt.pk).update(log=self.hunt.log, progress=self.hunt.progress)


def _filters() -> engine_hunts.Filters:
    """Ce que la chasse doit ignorer d'office : prospects déjà en base et liste « ne plus contacter »."""
    seen = set(Prospect.objects.exclude(ext_id="").values_list("ext_id", flat=True))
    seen |= {"s" + s for s in Prospect.objects.exclude(siret="").values_list("siret", flat=True)}
    black = set(Prospect.objects.exclude(siret="").values_list("siret", flat=True))
    black |= set(Prospect.objects.exclude(phone_e164="").values_list("phone_e164", flat=True))
    black |= set(Prospect.objects.exclude(email="").values_list("email", flat=True))
    black |= {v for _, v in services.blacklist_snapshot()}
    return engine_hunts.Filters(seen=seen, blacklist=black)


def _records(h: Hunt) -> list[dict]:
    p = h.params or {}
    batch = f"{date.today().isoformat()}-{h.kind}-{h.pk}"
    f = _filters()
    depts = [d.strip().upper() for d in (p.get("depts") or []) if d.strip()]
    if h.kind == "rge":
        return engine_hunts.sites_rge(limit=int(p.get("limit") or 300), filters=f, depts=depts or None, batch=batch)
    if h.kind == "sirene":
        if not depts:
            raise ValueError("Choisis au moins un département.")
        return engine_hunts.sites_sirene(depts, p.get("sectors") or ["therapeute", "coach"],
                                         limit=int(p.get("limit") or 200), max_months=int(p.get("months") or 18),
                                         filters=f, batch=batch)
    if h.kind == "local":
        home = AppSettings.get().merged["home"]
        if home.get("lat") is None or home.get("lon") is None:
            raise ValueError("Renseigne ta commune dans les réglages (point de départ des tournées).")
        center = {"lat": float(home["lat"]), "lon": float(home["lon"]), "name": home.get("name") or "chez moi"}
        return engine_hunts.local(center=center, radius_km=float(p.get("radius") or home.get("radius") or 15),
                                  filters=f, batch=batch, use_osm=bool(p.get("osm", True)))
    if h.kind == "osm":
        if not depts:
            raise ValueError("Choisis au moins un département.")
        return engine_hunts.sites_osm(depts, p.get("sectors") or None, limit=int(p.get("limit") or 200), filters=f,
                                      batch=batch)
    raise ValueError(f"Type de chasse inconnu : {h.kind}")


def import_records(records: list[dict], hunt: Hunt | None = None) -> dict[str, int]:
    bl = services.blacklist_snapshot()
    counts = {"created": 0, "merged": 0, "duplicate": 0, "blocked": 0}
    for rec in records:
        _, status = services.upsert_record(rec, hunt, bl)
        counts[status] += 1
    return counts


def check_sites(h: Hunt) -> dict[str, int]:
    """Cherche un site non déclaré pour les prospects pas encore vérifiés (domaines devinés + DNS + page)."""
    limit = int((h.params or {}).get("limit") or 1000)
    since = (date.today() - timedelta(days=RECHECK_DAYS)).isoformat()
    qs = (Prospect.objects.filter(camp="site", status="nouveau", web_checked=None)
          .exclude(web_kind__in=["site", "probable"]).order_by("-score"))
    todo, recent = [], 0
    for p in qs.iterator():
        if (p.extra or {}).get("siteCheck", "") >= since:  # déjà vérifié récemment (chasse ou vérification)
            recent += 1
            continue
        todo.append(p)
        if len(todo) >= limit:
            break
    http = engine_config.HTTP_VERIFY
    h.add_log(f"Recherche de sites non déclarés pour {len(todo)} prospects "
              f"({'DNS + ouverture des pages' if http else 'DNS seulement'}). "
              f"{recent} déjà vérifiés depuis moins de {RECHECK_DAYS} jours : on les saute.")

    def one(p: Prospect):
        rec = {"name": p.name, "legal": p.legal_name, "webKind": p.web_kind, "web": p.website,
               "telE164": p.phone_e164, "city": p.city, "boss": p.boss}
        try:
            return p, websites.check(rec, http), rec
        except Exception:  # noqa: BLE001 - un domaine récalcitrant ne doit pas tout arrêter
            return p, "", rec

    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(one, todo))
    counts = {"site": 0, "probable": 0, "domain": 0, "maybe": 0, "": 0}
    for p, found, rec in results:
        counts[found] = counts.get(found, 0) + 1
        extra = dict(p.extra or {})
        extra["siteCheck"] = date.today().isoformat()
        if found in {"site", "probable"}:
            p.web_kind, p.website = found, rec.get("web", "")
        elif found == "domain":
            p.web_kind = "domain"
            extra["domainFound"] = rec.get("domainFound", "")
        elif found == "maybe":
            extra["maybeSite"] = rec.get("maybeSite", "")
        p.extra = extra
        p.save()
        services.rescore(p)
        if found == "site":
            services.set_status(p, "perdu")
            Prospect.objects.filter(pk=p.pk).update(lost_reason="A déjà un site")
            services.log(p, "edit", f"Site trouvé : {p.website}", "site")
    h.add_log(f"Sites trouvés et confirmés : {counts['site']} (retirés de tes listes), sites probables : "
              f"{counts['probable']}, domaines à vérifier : {counts['maybe']}, domaines réservés sans site : "
              f"{counts['domain']}, rien trouvé : {counts['']}.")
    return {"created": 0, "merged": counts["site"] + counts["probable"] + counts["domain"] + counts["maybe"],
            "duplicate": 0, "blocked": 0, "found": len(todo)}


def run(hunt_id: int) -> None:
    h = Hunt.objects.get(pk=hunt_id)
    backups.backup_if_due()
    try:
        engine_http.purge_cache()  # le cache du moteur ne remplit jamais le disque
    except Exception:  # noqa: BLE001
        pass
    h.status, h.started_at = "running", timezone.now()
    h.add_log("Démarrage…")
    h.save()
    old_err = sys.stderr
    writer = _LogWriter(h, old_err if settings.DEBUG else None)
    sys.stderr = writer
    awake = threading.Event()
    threading.Thread(target=_keep_awake, args=(awake,), daemon=True).start()
    try:
        if h.kind == "check":
            counts = check_sites(h)
            h.found, h.updated, h.status = counts["found"], counts["merged"], "done"
            return
        records = _records(h)
        h.add_log(f"Import de {len(records)} prospects dans la base (sans doublon)…")
        writer.flush_db()
        counts = import_records(records, h)
        h.found, h.created = len(records), counts["created"]
        h.updated, h.skipped = counts["merged"], counts["duplicate"] + counts["blocked"]
        h.add_log(f"Terminé : {counts['created']} nouveaux, {counts['merged']} complétés, "
                  f"{counts['duplicate']} déjà connus, {counts['blocked']} sur la liste « ne plus contacter ».")
        h.status = "done"
    except Exception as e:  # noqa: BLE001 - on veut toujours finir proprement et garder la trace
        h.add_log(f"Échec : {e}")
        h.log += traceback.format_exc()[-3000:]
        h.status = "failed"
    finally:
        awake.set()
        sys.stderr = old_err
        h.finished_at = timezone.now()
        h.save()


def mark_stale() -> int:
    """Chasses restées « en cours » après un redémarrage du serveur : on les marque en échec."""
    n = 0
    for h in Hunt.objects.filter(status__in=["queued", "running"]):
        alive = False
        if h.pid:
            try:
                os.kill(h.pid, 0)
                alive = True
            except OSError:
                alive = False
        age = (timezone.now() - h.created_at).total_seconds()
        if not alive and age > 120:
            h.status = "failed"
            h.add_log("Interrompue (serveur redémarré). Relance-la.")
            h.finished_at = timezone.now()
            h.save()
            n += 1
    return n
