"""Règles métier : import sans doublon, liste « ne plus contacter », score, suivi des appels et des mails."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone

from engine.contacts import email_domain, is_generic
from engine.phones import parse_one
from engine.score import grade as grade_of
from engine.score import score_fid, score_site
from engine.sources.sirene import TRANCHES
from engine.text import similarity

from .models import (
    CLOSED_STATUSES,
    FUNNEL,
    Activity,
    AppSettings,
    BlacklistEntry,
    Hunt,
    Prospect,
)

# ------------------------------------------------------------------ normalisation


def e164(raw: str | None) -> str:
    p = parse_one(raw or "")
    return p.e164 if p else ""


def national(raw: str | None) -> str:
    p = parse_one(raw or "")
    return p.national if p else (raw or "").strip()


def is_mobile(raw: str | None) -> bool:
    p = parse_one(raw or "")
    return bool(p and p.is_mobile)


def parse_day(s) -> date | None:
    if isinstance(s, date):
        return s
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m", "%d/%m/%Y"):
        try:
            return datetime.strptime(s[:10] if fmt == "%Y-%m-%d" else s, fmt).date()
        except ValueError:
            continue
    return None


# ------------------------------------------------------------------ liste « ne plus contacter »


def blacklist_keys(siret: str = "", phones=(), email: str = "") -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    if siret:
        keys |= {("siret", siret), ("siren", siret[:9])}
    for ph in phones:
        if ph:
            keys.add(("phone", ph))
    if email:
        keys.add(("email", email.lower()))
        dom = email_domain(email)
        if dom and not is_generic(dom):
            keys.add(("domain", dom))
    return keys


def blacklist_snapshot() -> set[tuple[str, str]]:
    return set(BlacklistEntry.objects.values_list("kind", "value"))


def is_blacklisted(siret="", phones=(), email="", snapshot: set | None = None) -> bool:
    keys = blacklist_keys(siret, phones, email)
    if not keys:
        return False
    if snapshot is not None:
        return bool(keys & snapshot)
    q = Q()
    for k, v in keys:
        q |= Q(kind=k, value=v)
    return BlacklistEntry.objects.filter(q).exists()


def blacklist_prospect(p: Prospect, reason: str = "") -> int:
    """Ajoute toutes les clés du prospect à la liste et le passe en « Ne plus contacter »."""
    n = 0
    for kind, value in blacklist_keys(p.siret, [p.phone_e164, p.phone2_e164], p.email):
        if kind == "siren" and not p.siret:
            continue
        _, created = BlacklistEntry.objects.get_or_create(kind=kind, value=value,
                                                          defaults={"reason": reason, "label": p.name[:200]})
        n += created
    if p.status != "stop":
        p.status, p.next_date, p.next_what = "stop", None, ""
        p.save(update_fields=["status", "next_date", "next_what", "updated_at"])
        Activity.objects.create(prospect=p, kind="status", result="stop",
                                label="Ne plus contacter" + (f" — {reason}" if reason else ""))
    return n


# ------------------------------------------------------------------ doublons


def find_duplicate(siret="", phones=(), email="", name="", legal="", postcode="",
                   exclude_pk: int | None = None) -> Prospect | None:
    """Même SIRET, même téléphone, même email, ou même nom dans le même code postal."""
    qs = Prospect.objects.all()
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    if siret:
        p = qs.filter(siret=siret).first()
        if p:
            return p
    phones = [x for x in phones if x]
    if phones:
        p = qs.filter(Q(phone_e164__in=phones) | Q(phone2_e164__in=phones)).first()
        if p:
            return p
    if email:
        p = qs.filter(email=email.lower()).first()
        if p:
            return p
    if name and postcode:
        for p in qs.filter(postcode=postcode).only("id", "name", "legal_name"):
            if similarity(name, p.name) >= 0.85 or (legal and p.legal_name and similarity(legal, p.legal_name) >= 0.9):
                return p
    return None


# ------------------------------------------------------------------ import d'un enregistrement du moteur

EXTRA_KEYS = ("rgeSince", "rgeUntil", "org", "cert", "staffCode", "individual", "nbEtab", "hasSign", "osm",
              "etabCreated", "telKind", "maybeSite", "domainFound", "siteCheck", "network", "batch")


def record_fields(rec: dict) -> dict:
    """Enregistrement du moteur (clés courtes) -> champs du modèle."""
    tel = rec.get("tel") or ""
    tel2 = rec.get("tel2") or ""
    return {
        "camp": "fid" if rec.get("camp") in {"fid", "fidelino"} else "site",
        "ext_id": (rec.get("id") or "")[:40],
        "name": (rec.get("name") or "").strip()[:200] or "Sans nom",
        "legal_name": (rec.get("legal") or "")[:200],
        "siret": rec.get("siret") or "",
        "siren": (rec.get("siret") or "")[:9],
        "sector": rec.get("sec") or "",
        "job": (rec.get("job") or "")[:120],
        "naf": rec.get("naf") or "",
        "boss": (rec.get("boss") or "")[:120],
        "boss_role": (rec.get("bossRole") or "")[:80],
        "created_on": parse_day(rec.get("created")),
        "staff": (rec.get("staff") or "")[:60],
        "address": (rec.get("addr") or "")[:250],
        "postcode": (rec.get("cp") or "")[:5],
        "city": (rec.get("city") or "")[:120],
        "dept": (rec.get("dept") or "")[:3],
        "lat": rec.get("lat"),
        "lon": rec.get("lon"),
        "dist_km": rec.get("dist"),
        "phone": national(tel) if tel else "",
        "phone_e164": rec.get("telE164") or e164(tel),
        "phone2": national(tel2) if tel2 else "",
        "phone2_e164": e164(tel2),
        "mobile": bool(rec.get("mob")) or is_mobile(tel),
        "email": (rec.get("email") or "").lower(),
        "email_kind": rec.get("emailKind") or "",
        "website": rec.get("web") if (rec.get("web") or "").startswith(("http://", "https://")) else "",
        "web_kind": rec.get("webKind") or "unknown",
        "facebook": rec.get("fb") or "",
        "instagram": rec.get("ig") or "",
        "hours": (rec.get("hours") or "")[:250],
        "rge": rec.get("rge") or [],
        "score": int(rec.get("score") or 0),
        "grade": rec.get("grade") or "C",
        "why": rec.get("why") or [],
        "warn": rec.get("warn") or [],
        "sources": rec.get("src") or [],
        "extra": {k: rec[k] for k in EXTRA_KEYS if rec.get(k) not in (None, "", [], False)},
    }


DATA_FIELDS = ("legal_name", "siret", "siren", "sector", "job", "naf", "boss", "boss_role", "created_on", "staff",
               "address", "postcode", "city", "dept", "lat", "lon", "dist_km", "phone", "phone_e164", "phone2",
               "phone2_e164", "mobile", "email", "email_kind", "website", "facebook", "instagram", "hours")


def _taken(field: str, value: str, pk: int) -> bool:
    return bool(value) and Prospect.objects.filter(**{field: value}).exclude(pk=pk).exists()


def merge_into(p: Prospect, f: dict) -> bool:
    """Complète un prospect existant sans écraser ce que tu as modifié toi-même."""
    edited = set((p.extra or {}).get("edited", []))
    changed = False
    for k in DATA_FIELDS:
        new = f.get(k)
        if new in (None, "", [], False) or k in edited or getattr(p, k) not in (None, "", [], False):
            continue
        if k in {"phone_e164", "email"} and _taken(k, new, p.pk):
            continue
        if k == "siret" and _taken("siret", new, p.pk):
            continue
        setattr(p, k, new)
        changed = True
    srcs = list(dict.fromkeys((p.sources or []) + (f.get("sources") or [])))
    if srcs != p.sources:
        p.sources, changed = srcs, True
    if f.get("rge") and not p.rge:
        p.rge, changed = f["rge"], True
    extra = {**f.get("extra", {}), **(p.extra or {})}
    if extra != p.extra:
        p.extra, changed = extra, True
    if changed:
        p.save()
    return changed


def upsert_record(rec: dict, hunt: Hunt | None = None, blacklist: set | None = None) -> tuple[Prospect | None, str]:
    """Ajoute un prospect du moteur. Renvoie (prospect, 'created' | 'merged' | 'duplicate' | 'blocked')."""
    f = record_fields(rec)
    phones = [f["phone_e164"], f["phone2_e164"]]
    if is_blacklisted(f["siret"], phones, f["email"], blacklist):
        return None, "blocked"
    dup = find_duplicate(f["siret"], phones, f["email"], f["name"], f["legal_name"], f["postcode"])
    if dup:
        if merge_into(dup, f):
            rescore(dup)
            return dup, "merged"
        return dup, "duplicate"
    p = Prospect(**f, hunt=hunt)
    try:
        with transaction.atomic():
            p.save()
    except IntegrityError:
        # Course avec un autre import : quelqu'un vient de créer le même prospect
        dup = find_duplicate(f["siret"], phones, f["email"])
        return dup, "duplicate"
    return p, "created"


# ------------------------------------------------------------------ score

STAFF_CODES = {label: code for code, label in TRANCHES.items() if label}
SITE_WARNS_DONE = ("Site non déclaré", "Présence web à vérifier", "Un site existe peut-être", "Le domaine ")


def engine_view(p: Prospect) -> dict:
    """Le prospect vu par le moteur de score."""
    x = p.extra or {}
    return {
        "webKind": p.web_kind, "web": p.website, "tel": p.phone, "mob": p.mobile,
        "telKind": x.get("telKind") or ("mobile" if p.mobile else "fixe"), "email": p.email,
        "emailKind": p.email_kind, "created": p.created_on.isoformat() if p.created_on else "",
        "staffCode": x.get("staffCode") or STAFF_CODES.get(p.staff), "staff": p.staff, "rge": p.rge, "rgeSince": x.get("rgeSince"),
        "sec": p.sector, "network": x.get("network"), "maybeSite": x.get("maybeSite"), "osm": x.get("osm"),
        "hasSign": x.get("hasSign"), "individual": x.get("individual"), "dist": p.dist_km, "hours": p.hours,
        "nbEtab": x.get("nbEtab"), "etabCreated": x.get("etabCreated"), "fb": p.facebook, "ig": p.instagram,
    }


def rescore(p: Prospect, save: bool = True) -> None:
    fn = score_fid if p.camp == "fid" else score_site
    p.score, p.grade, p.why, p.warn = fn(engine_view(p))
    no_site = p.web_kind in {"none", "social", "directory", "free", "domain"}
    if p.camp == "site" and p.web_checked and no_site:
        p.warn = [w for w in p.warn if not w.startswith(SITE_WARNS_DONE)]
        p.why = ["Absence de site vérifiée"] + p.why
        p.score = min(100, p.score + 4)
        p.grade = grade_of(p.score)
    if p.rating and p.camp == "site" and no_site:
        p.why = p.why + [f"Bonne réputation ({p.rating}) mais pas de site pour la montrer"]
    if save:
        p.save(update_fields=["score", "grade", "why", "warn", "updated_at"])


# ------------------------------------------------------------------ suivi commercial

CALL_RESULTS = [("nr", "Pas de réponse"), ("msg", "Messagerie, message laissé"), ("later", "À rappeler"),
                ("int", "Intéressé"), ("rdv", "RDV pris"), ("non", "Pas intéressé"), ("bad", "Faux numéro / fermé")]
VISIT_RESULTS = [("closed", "Fermé ou patron absent"), ("later", "Repasser plus tard"), ("int", "Intéressé"),
                 ("trial", "Essai lancé"), ("won", "Client signé"), ("non", "Pas intéressé")]
LOST_REASONS = ["A déjà un site", "Pas besoin, assez de travail", "Trop cher", "Pas le temps", "Va réfléchir",
                "Passe par une plateforme", "Autre"]
MAIL_STEPS = [(0, "1er mail"), (1, "Relance 1"), (2, "Relance 2"), (3, "Dernier mail")]
MAIL_DELAYS = {0: 3, 1: 4, 2: 7}  # jours avant la relance suivante


def advance(current: str, target: str) -> str:
    """Fait avancer le statut dans l'entonnoir sans jamais le faire reculer."""
    if current in CLOSED_STATUSES and current != "perdu":
        return current
    if current == "perdu":
        return target
    try:
        return target if FUNNEL.index(target) > FUNNEL.index(current) else current
    except ValueError:
        return target


def log(p: Prospect, kind: str, label: str, result: str = "", text: str = "") -> Activity:
    return Activity.objects.create(prospect=p, kind=kind, result=result, label=label[:200], text=text)


def record_result(p: Prospect, kind: str, result: str, when: date | None = None, note: str = "",
                  reason: str = "") -> str:
    """Enregistre le résultat d'un appel ou d'une visite et programme la suite. Renvoie un message."""
    today = timezone.localdate()
    labels = dict(CALL_RESULTS if kind == "call" else VISIT_RESULTS)
    if result not in labels:
        raise ValueError("résultat inconnu")
    msg = "Noté."
    if kind == "call":
        if result in {"nr", "msg"}:
            p.tries += 1
            p.status = advance(p.status, "contacte")
            p.next_date = today + timedelta(days=1 if (result == "nr" and p.tries < 2) else 2)
            p.next_what = "mail" if (p.tries >= 3 and p.email and p.mail_step is None) else "appel"
            msg = f"Rappel programmé {'demain' if p.next_date == today + timedelta(days=1) else 'dans 2 jours'}."
            if p.next_what == "mail":
                msg = "3 appels sans réponse : envoie-lui plutôt un mail."
        elif result == "later":
            p.status, p.next_date, p.next_what = "rappeler", when or today + timedelta(days=1), "appel"
            msg = "Rappel programmé."
        elif result == "int":
            p.status = advance(p.status, "interesse")
            p.next_date, p.next_what = when or today + timedelta(days=1), "maquette"
            msg = "Bravo ! Envoie-lui sa maquette rapidement."
        elif result == "rdv":
            p.status = advance(p.status, "rdv")
            p.next_date, p.next_what = when or today + timedelta(days=1), "rdv"
            msg = "RDV noté."
        elif result == "non":
            p.status, p.next_date, p.next_what, p.lost_reason = "perdu", None, "", reason[:120]
        elif result == "bad":
            p.status, p.next_date, p.next_what, p.lost_reason = "perdu", None, "", "Faux numéro ou fermé"
    else:
        if result == "closed":
            p.next_date, p.next_what = when or today + timedelta(days=1), "visite"
            msg = "Prochain passage programmé."
        elif result == "later":
            p.status, p.next_date, p.next_what = "rappeler", when or today + timedelta(days=3), "visite"
        elif result == "int":
            p.status = advance(p.status, "interesse")
            p.next_date, p.next_what = when or today + timedelta(days=3), "visite"
        elif result == "trial":
            p.status = advance(p.status, "devis")
            p.next_date, p.next_what = when or today + timedelta(days=7), "visite"
            msg = "Essai lancé : repasse dans une semaine pour l'aider à démarrer."
        elif result == "won":
            p.status, p.next_date, p.next_what = "gagne", None, ""
            if p.deal_mrr is None:
                p.deal_mrr = AppSettings.get().merged["fid"].get("price") or None
            msg = "Nouveau client !"
        elif result == "non":
            p.status, p.next_date, p.next_what, p.lost_reason = "perdu", None, "", reason[:120]
    p.last_contact = timezone.now()
    p.save()
    label = labels[result] + (f" — {reason}" if reason else "")
    log(p, kind, label, result, note)
    return msg


def set_status(p: Prospect, status: str) -> None:
    if status == p.status:
        return
    if status == "stop":
        blacklist_prospect(p, "Statut « Ne plus contacter »")
        return
    p.status = status
    if status in CLOSED_STATUSES:
        p.next_date, p.next_what = None, ""
    p.save(update_fields=["status", "next_date", "next_what", "updated_at"])
    log(p, "status", "Statut : " + p.status_label, status)


def mail_sent(p: Prospect, step: int, subject: str = "", body: str = "", channel: str = "mail") -> str:
    today = timezone.localdate()
    if channel == "sms":
        log(p, "sms", "SMS envoyé", "sent", body)
        p.last_contact = timezone.now()
        p.status = advance(p.status, "contacte")
        p.save()
        return "SMS noté."
    p.mail_step = step
    if subject:
        p.mail_subject = subject[:200]
    p.status = advance(p.status, "contacte")
    p.last_contact = timezone.now()
    msg = "Mail noté."
    if p.status == "contacte":
        if step in MAIL_DELAYS:
            p.next_date, p.next_what = today + timedelta(days=MAIL_DELAYS[step]), "relance"
            msg = f"Mail noté. Relance programmée dans {MAIL_DELAYS[step]} jours."
        else:
            p.next_date, p.next_what = None, ""
            msg = "Dernier mail noté : on arrête les relances."
    p.save()
    log(p, "mail", dict(MAIL_STEPS).get(step, "Mail") + " envoyé", f"step{step}", f"{subject}\n\n{body}".strip())
    return msg


# ------------------------------------------------------------------ tableau de bord


def today_counts(camp: str | None = None) -> dict[str, int]:
    qs = Activity.objects.filter(at__date=timezone.localdate())
    if camp:
        qs = qs.filter(prospect__camp=camp)
    counts = dict(qs.values_list("kind").annotate(n=Count("id")))
    return {k: counts.get(k, 0) for k in ("call", "mail", "sms", "visit")}


def mail_cap(settings: dict) -> tuple[int, str]:
    """Nombre de mails conseillé aujourd'hui (montée en charge progressive pour ne pas finir en spam)."""
    m = settings.get("mail", {})
    if int(m.get("cap") or 0) > 0:
        return int(m["cap"]), "plafond fixé dans tes réglages"
    start = parse_day(m.get("start"))
    if not start:
        return 10, "semaine 1 de chauffe (renseigne la date de début dans les réglages)"
    weeks = max(0, (timezone.localdate() - start).days // 7)
    cap = [10, 15, 20, 30][min(weeks, 3)]
    return cap, f"semaine {weeks + 1} de chauffe" if weeks < 3 else "rythme de croisière"
