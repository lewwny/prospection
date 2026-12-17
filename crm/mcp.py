"""Connecteur Claude (protocole MCP) : c'est Claude, avec ton abonnement, qui sert d'IA à l'appli.

Aucune clé API : tu ajoutes l'adresse secrète de ce connecteur dans Claude (Réglages > Connecteurs >
Ajouter un connecteur personnalisé). Claude peut alors lire et mettre à jour tes prospects, écrire
les mails, préparer les appels, créer les maquettes et traiter les demandes faites depuis l'appli.

Transport « Streamable HTTP » sans état : chaque requête POST porte un message JSON-RPC 2.0, la
réponse est du JSON. L'adresse contient un jeton secret (ou en-tête Authorization: Bearer).
"""

from __future__ import annotations

import json
import logging
import secrets
from django.db.models import Count, Q, Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from engine.contacts import classify_url, is_generic
from engine.geo import dept_from_cp
from engine.sectors import BY_KEY

from . import backups, hunting, services, writing
from .france import dept_name
from .models import (
    CLOSED_STATUSES,
    NEXT_LABELS,
    STATUS_LABELS,
    WEB_LABELS,
    AIRequest,
    AppSettings,
    Draft,
    Hunt,
    Mockup,
    Prospect,
)

log = logging.getLogger(__name__)

SERVER_INFO = {"name": "prospection", "title": "Prospection", "version": "1.0.0"}
PROTOCOLS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]

INSTRUCTIONS = """Prospection est l'outil de prospection de l'utilisateur : il vend des sites vitrines à petit prix (+ abonnement) aux artisans du bâtiment, praticiens de santé et coachs de toute la France (campagne « site »), et une carte de fidélité numérique aux commerces autour de chez lui (campagne « fid »).
Commence par get_playbook pour connaître son offre, ses coordonnées et les règles d'écriture.
« Traite mes demandes » = list_requests, puis pour chacune : get_prospect, fais le travail, enregistre-le (save_draft, save_mockup ou update_prospect).
N'invente jamais un fait sur un prospect : sers-toi des faits fournis, et vérifie sur le web quand on te le demande (présence d'un site, contacts). Écris en français, vouvoiement."""


# ------------------------------------------------------------------ outils : description


def _schema(props: dict, required: list[str] | None = None) -> dict:
    s = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        s["required"] = required
    return s


ID = {"type": "integer", "description": "Identifiant du prospect (champ id)"}
CAMP = {"type": "string", "enum": ["site", "fid"], "description": "site = sites web (défaut), fid = Fidelino"}

TOOLS = [
    {
        "name": "get_playbook",
        "title": "Consignes et offre",
        "description": "Offre, coordonnées et règles d'écriture de l'utilisateur (anti-spam, mentions obligatoires), "
                       "et la marche à suivre. À lire avant d'écrire un texte pour un prospect.",
        "inputSchema": _schema({}),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "get_today",
        "title": "Programme du jour",
        "description": "Le programme du jour : relances et rappels à faire, meilleurs prospects à appeler, mails "
                       "à envoyer (quota anti-spam), demandes en attente et chiffres clés.",
        "inputSchema": _schema({"camp": CAMP}),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "search_prospects",
        "title": "Chercher des prospects",
        "description": "Cherche dans la base (triée par score décroissant). Renvoie une liste courte ; utilise "
                       "get_prospect pour le détail.",
        "inputSchema": _schema({
            "camp": CAMP,
            "q": {"type": "string", "description": "Nom, ville, métier, dirigeant, téléphone, code postal…"},
            "status": {"type": "string", "enum": list(STATUS_LABELS) + ["due"],
                       "description": "Statut ; « due » = action prévue aujourd'hui ou en retard"},
            "grade": {"type": "string", "enum": ["A", "B", "C"]},
            "sector": {"type": "string", "description": "Clé de secteur (plombier, electricien, couvreur, "
                                                        "menuisier, macon, peintre, therapeute, coach…)"},
            "dept": {"type": "string", "description": "Département, ex. 33"},
            "web_kind": {"type": "string", "enum": list(WEB_LABELS)},
            "unchecked": {"type": "boolean", "description": "Seulement ceux dont l'absence de site n'a pas "
                                                            "encore été vérifiée"},
            "has_email": {"type": "boolean"},
            "has_phone": {"type": "boolean"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            "offset": {"type": "integer", "minimum": 0, "default": 0},
        }),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "get_prospect",
        "title": "Fiche prospect",
        "description": "Fiche complète : faits vérifiés (registres officiels), pourquoi c'est un bon prospect, "
                       "points à vérifier, historique, brouillons, maquettes, et le brief de maquette. "
                       "with_prompts=true ajoute les consignes détaillées pour écrire le mail ou la maquette.",
        "inputSchema": _schema({"id": ID, "with_prompts": {"type": "boolean", "default": False}}, ["id"]),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "update_prospect",
        "title": "Mettre à jour un prospect",
        "description": "Met à jour une fiche (contacts trouvés, résultat d'une vérification web, statut, "
                       "prochaine action, note). Les doublons sont refusés. Après une vérification web, "
                       "renseigne web_kind (et website si un site existe) : la fiche est marquée vérifiée.",
        "inputSchema": _schema({
            "id": ID,
            "web_kind": {"type": "string", "enum": list(WEB_LABELS),
                         "description": "none = aucun site (vérifié), site = a déjà un vrai site, social = "
                                        "seulement Facebook/Instagram, directory = seulement des annuaires, "
                                        "free = site gratuit pas pro (Wix gratuit, Pages Jaunes…), domain = "
                                        "nom de domaine sans site"},
            "website": {"type": "string"}, "facebook": {"type": "string"}, "instagram": {"type": "string"},
            "phone": {"type": "string"}, "phone2": {"type": "string"}, "email": {"type": "string"},
            "boss": {"type": "string", "description": "Prénom Nom du dirigeant"},
            "rating": {"type": "string", "description": "Note Google, ex. « 4,8/5 (37 avis) »"},
            "hours": {"type": "string"},
            "status": {"type": "string", "enum": list(STATUS_LABELS)},
            "next_date": {"type": "string", "description": "AAAA-MM-JJ"},
            "next_what": {"type": "string", "enum": list(NEXT_LABELS)},
            "add_note": {"type": "string", "description": "Ajoutée à la fin des notes (datée)"},
            "closed": {"type": "boolean", "description": "true si l'entreprise a cessé son activité"},
        }, ["id"]),
    },
    {
        "name": "save_draft",
        "title": "Enregistrer un texte",
        "description": "Enregistre un texte prêt à envoyer dans la fiche (mail, relance, SMS, script d'appel, "
                       "préparation de visite, analyse). L'utilisateur le retrouve dans l'appli, le relit et "
                       "l'envoie lui-même. Termine la demande en attente correspondante.",
        "inputSchema": _schema({
            "id": ID,
            "kind": {"type": "string", "enum": [k for k, _ in Draft.KINDS],
                     "description": "mail0 = 1er mail, mail1/mail2 = relances, mail3 = dernier mail, sms, "
                                    "script = appel, visit = visite en boutique, brief, note = analyse"},
            "subject": {"type": "string", "description": "Objet (mails seulement)"},
            "body": {"type": "string"},
        }, ["id", "kind", "body"]),
    },
    {
        "name": "save_mockup",
        "title": "Enregistrer une maquette",
        "description": "Enregistre la maquette HTML d'un site pour ce prospect et renvoie un lien privé à lui "
                       "envoyer. Un seul fichier HTML, CSS intégré, sans JavaScript (il sera bloqué), sans faux "
                       "avis ni faux chiffres, avec la mention « Maquette … proposition non contractuelle ».",
        "inputSchema": _schema({"id": ID, "html": {"type": "string"}, "note": {"type": "string"}}, ["id", "html"]),
    },
    {
        "name": "log_activity",
        "title": "Noter une action",
        "description": "Note une action faite par l'utilisateur et programme la suite : appel (result : nr = pas "
                       "de réponse, msg = messagerie, later = à rappeler, int = intéressé, rdv = RDV pris, non = "
                       "pas intéressé, bad = faux numéro), visite (closed, later, int, trial, won, non), mail "
                       "envoyé (step 0 à 3), SMS envoyé, ou simple note.",
        "inputSchema": _schema({
            "id": ID,
            "kind": {"type": "string", "enum": ["call", "visit", "mail", "sms", "note"]},
            "result": {"type": "string"},
            "step": {"type": "integer", "minimum": 0, "maximum": 3},
            "when": {"type": "string", "description": "Date du rappel ou du RDV (AAAA-MM-JJ)"},
            "text": {"type": "string", "description": "Note, ou texte du mail/SMS envoyé"},
            "reason": {"type": "string", "description": "Raison si pas intéressé"},
        }, ["id", "kind"]),
    },
    {
        "name": "list_requests",
        "title": "Demandes en attente",
        "description": "Demandes faites depuis l'appli (« Demander à Claude ») : écrire un mail, préparer un "
                       "appel, créer une maquette, vérifier un site… avec la fiche du prospect.",
        "inputSchema": _schema({"limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10}}),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "complete_request",
        "title": "Terminer une demande",
        "description": "Marque une demande comme faite (avec un court compte rendu), ou annulée.",
        "inputSchema": _schema({"request_id": {"type": "integer"}, "result": {"type": "string"},
                                "cancel": {"type": "boolean"}}, ["request_id"]),
    },
    {
        "name": "add_prospects",
        "title": "Ajouter des prospects",
        "description": "Ajoute des entreprises trouvées sur le web. Doublons (SIRET, téléphone, email, même nom "
                       "au même code postal) et liste « ne plus contacter » refusés automatiquement. Uniquement "
                       "des professionnels, avec des informations publiques vérifiées.",
        "inputSchema": _schema({
            "camp": CAMP,
            "prospects": {"type": "array", "maxItems": 100, "items": {
                "type": "object", "additionalProperties": False, "required": ["name"],
                "properties": {k: {"type": "string"} for k in (
                    "name", "job", "sector", "boss", "address", "postcode", "city", "phone", "email", "website",
                    "web_kind", "facebook", "instagram", "siret", "rating", "notes", "source_url")},
            }},
        }, ["prospects"]),
    },
    {
        "name": "start_hunt",
        "title": "Lancer une chasse",
        "description": "Lance une chasse automatique dans les registres publics (quelques minutes) : rge = artisans "
                       "certifiés RGE sans site, toute la France ; sirene = praticiens et coachs récemment installés "
                       "(départements requis) ; local = commerces autour de chez l'utilisateur (Fidelino) ; "
                       "check = re-cherche un site non déclaré pour les prospects « site » pas vérifiés depuis 30 jours "
                       "(ceux qui en ont un sortent des listes).",
        "inputSchema": _schema({
            "kind": {"type": "string", "enum": ["rge", "sirene", "local", "check"]},
            "limit": {"type": "integer", "minimum": 10, "maximum": 3000, "default": 300},
            "depts": {"type": "array", "items": {"type": "string"}},
            "sectors": {"type": "array", "items": {"type": "string"}},
        }, ["kind"]),
    },
    {
        "name": "get_hunt",
        "title": "Suivre une chasse",
        "description": "État d'une chasse (ou des dernières si pas d'id).",
        "inputSchema": _schema({"hunt_id": {"type": "integer"}}),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "stop_prospect",
        "title": "Ne plus contacter",
        "description": "Le prospect a demandé à ne plus être contacté (ou n'est pas une cible) : il passe en "
                       "« Ne plus contacter » et ne reviendra jamais dans une chasse.",
        "inputSchema": _schema({"id": ID, "reason": {"type": "string"}}, ["id"]),
        "annotations": {"destructiveHint": True},
    },
]


# ------------------------------------------------------------------ outils : mise en œuvre


class ToolError(Exception):
    pass


def _abs(request: HttpRequest, path: str) -> str:
    return request.build_absolute_uri(path)


def _row(p: Prospect) -> dict:
    return {
        "id": p.id, "name": p.name, "job": p.job, "city": p.city, "dept": p.dept, "phone": p.phone,
        "mobile": p.mobile, "email": p.email, "score": p.score, "grade": p.grade, "status": p.status,
        "web": p.web_kind, "web_checked": p.web_checked.isoformat() if p.web_checked else None,
        "next": f"{p.next_label} le {p.next_date:%Y-%m-%d}" if p.next_date else None,
    }


def _get(pid) -> Prospect:
    try:
        return Prospect.objects.get(pk=int(pid))
    except (Prospect.DoesNotExist, TypeError, ValueError):
        raise ToolError(f"Prospect {pid} introuvable.") from None


def t_get_playbook(request, a):
    cfg = AppSettings.get().merged
    me, o, f = cfg["me"], cfg["offer"], cfg["fid"]
    missing = [k for k in ("name", "phone", "email") if not me.get(k)]
    return {
        "user": {k: me.get(k) for k in ("name", "brand", "site", "email", "phone", "city", "refs")},
        "offer_sites": {**o, "phrase": writing.offer_line(cfg)},
        "fidelino": f,
        "signature": writing.signature(cfg),
        "optout_line": cfg["mail"].get("optout"),
        "writing_rules": writing.playbook(cfg),
        "workflow": [
            "Mails : get_prospect(with_prompts=true) puis save_draft(kind=mail0…mail3). L'utilisateur envoie "
            "lui-même depuis sa boîte, au rythme du quota anti-spam.",
            "Maquette : get_prospect(with_prompts=true), écris le HTML en suivant prompt_mockup, puis save_mockup. "
            "Donne le lien à l'utilisateur.",
            "Vérification « pas de site » : cherche le nom + la ville sur le web (site propre, Facebook, annuaires), "
            "puis update_prospect avec web_kind (none, site, social, directory, free, domain) et ce que tu as "
            "trouvé (téléphone, email, note Google).",
            "Nouveaux prospects : add_prospects (doublons refusés automatiquement).",
        ],
        "app_url": _abs(request, "/"),
        "warning": ("Profil incomplet dans l'appli (Réglages) : " + ", ".join(missing)) if missing else None,
    }


def t_get_today(request, a):
    camp = a.get("camp") or "site"
    cfg = AppSettings.get().merged
    t = timezone.localdate()
    base = Prospect.objects.filter(camp=camp)
    due = base.filter(next_date__lte=t).exclude(status__in=CLOSED_STATUSES).order_by("next_date", "-score")
    fresh = base.filter(status="nouveau").exclude(web_kind="site")
    counts = services.today_counts(camp)
    cap, note = services.mail_cap(cfg)
    won = base.filter(status="gagne").aggregate(n=Count("id"), mrr=Sum("deal_mrr"), setup=Sum("deal_setup"))
    return {
        "date": t.isoformat(),
        "done_today": counts,
        "mail_quota": {"cap": cap, "sent": counts["mail"], "left": max(0, cap - counts["mail"]), "note": note},
        "due": [_row(p) for p in due[:30]], "due_count": due.count(),
        "best_to_call": [_row(p) for p in fresh.exclude(phone="").order_by("-score")[:10]],
        "best_to_mail": [_row(p) for p in fresh.exclude(email="").filter(mail_step__isnull=True)
                         .order_by("-score")[:max(0, cap - counts["mail"])]],
        "pending_requests": AIRequest.objects.filter(status="pending").count(),
        "pipeline": dict(base.values_list("status").annotate(n=Count("id"))),
        "won": {"clients": won["n"], "mrr": float(won["mrr"] or 0), "setup": float(won["setup"] or 0)},
    }


def t_search_prospects(request, a):
    qs = Prospect.objects.filter(camp=a.get("camp") or "site")
    st = a.get("status")
    if st == "due":
        qs = qs.filter(next_date__lte=timezone.localdate()).exclude(status__in=CLOSED_STATUSES)
    elif st:
        qs = qs.filter(status=st)
    else:
        qs = qs.exclude(status="stop")
    for key, field in (("grade", "grade"), ("sector", "sector"), ("dept", "dept"), ("web_kind", "web_kind")):
        if a.get(key):
            qs = qs.filter(**{field: a[key]})
    if a.get("unchecked"):
        qs = qs.filter(web_checked=None)
    if a.get("has_email"):
        qs = qs.exclude(email="")
    if a.get("has_phone"):
        qs = qs.exclude(phone="")
    q = (a.get("q") or "").strip()
    if q:
        digits = "".join(c for c in q if c.isdigit())
        cond = (Q(name__icontains=q) | Q(legal_name__icontains=q) | Q(city__icontains=q) | Q(job__icontains=q)
                | Q(boss__icontains=q))
        if len(digits) >= 4:
            cond |= Q(phone_e164__contains=digits[-8:]) | Q(postcode__startswith=digits) | Q(siret__startswith=digits)
        qs = qs.filter(cond)
    total = qs.count()
    lim, off = min(int(a.get("limit") or 20), 100), int(a.get("offset") or 0)
    return {"total": total, "offset": off, "prospects": [_row(p) for p in qs.order_by("-score", "id")[off:off + lim]]}


def t_get_prospect(request, a):
    p = _get(a.get("id"))
    cfg = AppSettings.get().merged
    x = p.extra or {}
    out = {
        **_row(p),
        "legal_name": p.legal_name, "siret": p.siret, "naf": p.naf, "sector": p.sector,
        "sector_label": BY_KEY[p.sector].label if p.sector in BY_KEY else "",
        "boss": p.boss, "boss_role": p.boss_role, "created_on": p.created_on.isoformat() if p.created_on else None,
        "staff": p.staff, "address": p.address, "postcode": p.postcode, "dept_name": dept_name(p.dept),
        "phone2": p.phone2, "website": p.website, "web_label": p.web_label, "facebook": p.facebook,
        "instagram": p.instagram, "hours": p.hours, "rating": p.rating,
        "rge": {"specialities": p.rge, "services": writing.services(p), "organisms": x.get("org"),
                "since": x.get("rgeSince"), "until": x.get("rgeUntil"), "certificate_url": x.get("cert")}
        if p.rge else None,
        "why_good": p.why, "to_check": p.warn, "sources": p.sources, "notes": p.notes,
        "facts": writing.facts(p, cfg),
        "status_label": p.status_label, "mail_step": p.mail_step, "mail_subject": p.mail_subject,
        "tries": p.tries,
        "history": [{"at": h.at.isoformat(timespec="minutes"), "kind": h.kind, "label": h.label, "text": h.text[:500]}
                    for h in p.activities.all()[:12]],
        "drafts": [{"kind": d.kind, "subject": d.subject, "body": d.body, "by": d.author,
                    "at": d.created_at.isoformat(timespec="minutes")} for d in p.drafts.all()[:6]],
        "mockups": [{"url": _abs(request, m.get_absolute_url()), "views": m.views,
                     "at": m.created_at.isoformat(timespec="minutes")} for m in p.mockups.all()[:3]],
        "pending_requests": [{"request_id": r.id, "kind": r.kind, "instructions": r.instructions}
                             for r in p.requests.filter(status="pending")],
        "mockup_brief": writing.brief(p, cfg),
        "check_links": {
            "google": f"https://www.google.com/search?q={p.name} {p.city}".replace(" ", "+"),
            "annuaire_officiel": f"https://annuaire-entreprises.data.gouv.fr/etablissement/{p.siret}" if p.siret else None,
        },
        "app_url": _abs(request, p.get_absolute_url()),
    }
    if a.get("with_prompts"):
        step = 0 if p.mail_step is None else min(3, p.mail_step + 1)
        out["prompt_next_mail"] = writing.prompt_mail(p, cfg, step)
        out["next_mail_step"] = step
        out["prompt_mockup"] = writing.prompt_mockup(p, cfg)
        out["prompt_check"] = writing.prompt_check(p)
        out["template_next_mail"] = dict(zip(("subject", "body"), writing.mail_template(p, step, cfg)))
    return out


def _done_requests(p: Prospect, kinds: set[str], result: str) -> int:
    return AIRequest.objects.filter(prospect=p, status="pending", kind__in=kinds).update(
        status="done", result=result[:2000], done_at=timezone.now())


def t_update_prospect(request, a):
    p = _get(a.get("id"))
    changed: list[str] = []
    edited = set((p.extra or {}).get("edited", []))

    def setf(field, value):
        if getattr(p, field) != value:
            setattr(p, field, value)
            changed.append(field)

    for k in ("phone", "phone2"):
        if a.get(k):
            e = services.e164(a[k])
            if not e:
                raise ToolError(f"Numéro invalide : {a[k]}")
            dup = services.find_duplicate(phones=[e], exclude_pk=p.pk)
            if dup:
                raise ToolError(f"Ce numéro appartient déjà au prospect {dup.id} ({dup.name}).")
            setf(k, services.national(a[k]))
            setf(k + "_e164", e)
            if k == "phone":
                setf("mobile", services.is_mobile(a[k]))
    if a.get("email"):
        em = a["email"].strip().lower()
        if "@" not in em:
            raise ToolError("Email invalide.")
        dup = services.find_duplicate(email=em, exclude_pk=p.pk)
        if dup:
            raise ToolError(f"Cet email appartient déjà au prospect {dup.id} ({dup.name}).")
        setf("email", em)
        setf("email_kind", "perso" if is_generic(em) else "pro")
    for k in ("facebook", "instagram", "website"):
        v = (a.get(k) or "").strip()
        if v:
            setf(k, v if v.startswith(("http://", "https://")) else "https://" + v)
    for k, n in (("boss", 120), ("rating", 60), ("hours", 250)):
        if a.get(k):
            setf(k, a[k].strip()[:n])
    if a.get("web_kind"):
        if a["web_kind"] not in WEB_LABELS:
            raise ToolError("web_kind inconnu.")
        setf("web_kind", a["web_kind"])
        p.web_checked = timezone.localdate()
        extra = dict(p.extra or {})
        extra.pop("maybeSite", None)
        p.extra = extra
    elif a.get("website") and classify_url(p.website) in {"social", "directory", "free"}:
        setf("web_kind", classify_url(p.website))
    if changed:
        extra = dict(p.extra or {})
        extra["edited"] = sorted(edited | {c for c in changed if not c.endswith("_e164")})
        p.extra = extra
    if a.get("add_note"):
        stamp = timezone.localtime().strftime("%d/%m")
        p.notes = (p.notes + "\n" if p.notes else "") + f"[{stamp} Claude] {a['add_note'].strip()}"
        changed.append("notes")
    if a.get("next_date") or a.get("next_what"):
        d = services.parse_day(a.get("next_date"))
        if a.get("next_date") and not d:
            raise ToolError("next_date doit être au format AAAA-MM-JJ.")
        p.next_date = d or p.next_date or timezone.localdate()
        p.next_what = a.get("next_what") or p.next_what or "appel"
        changed.append("next")
    p.save()
    if a.get("closed"):
        services.set_status(p, "perdu")
        Prospect.objects.filter(pk=p.pk).update(lost_reason="Entreprise fermée")
        changed.append("status")
    elif a.get("status") and a["status"] != p.status:
        services.set_status(p, a["status"])
        changed.append("status")
    p.refresh_from_db()
    services.rescore(p)
    services.log(p, "claude", "Fiche mise à jour par Claude : " + (", ".join(changed) or "rien de neuf"),
                 text=a.get("add_note") or "")
    if a.get("web_kind"):
        _done_requests(p, {"check"}, f"Présence web : {p.web_label}")
    return {"ok": True, "changed": changed, "prospect": _row(p), "why_good": p.why, "to_check": p.warn}


REQUEST_FOR_DRAFT = {"mail0": "mail", "mail1": "mail", "mail2": "mail", "mail3": "mail", "sms": "sms",
                     "script": "script", "visit": "visit", "note": "objection", "brief": "mockup"}


def t_save_draft(request, a):
    p = _get(a.get("id"))
    kind = a.get("kind")
    if kind not in dict(Draft.KINDS):
        raise ToolError("kind inconnu.")
    body = (a.get("body") or "").strip()
    if not body:
        raise ToolError("Texte vide.")
    subject = (a.get("subject") or "").strip()[:200]
    if kind.startswith("mail") and body.lower().startswith("objet"):
        first, _, rest = body.partition("\n")
        subject = subject or first.split(":", 1)[-1].strip()[:200]
        body = rest.strip()
    d = Draft.objects.create(prospect=p, kind=kind, subject=subject, body=body, author="claude")
    services.log(p, "claude", f"Claude a écrit : {d.get_kind_display()}", text=(subject + "\n\n" + body)[:3000])
    _done_requests(p, {REQUEST_FOR_DRAFT.get(kind, "other"), "other"}, f"{d.get_kind_display()} enregistré")
    path = reverse("mail", args=[p.pk]) + f"?step={kind[-1]}" if kind.startswith("mail") else (
        reverse("sms", args=[p.pk]) if kind == "sms" else reverse("script", args=[p.pk]) if kind in {
            "script", "visit"} else p.get_absolute_url())
    return {"ok": True, "draft_id": d.id, "open_in_app": _abs(request, path)}


def t_save_mockup(request, a):
    p = _get(a.get("id"))
    html = (a.get("html") or "").strip()
    if html.startswith("```"):
        html = html.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    if "<" not in html or len(html) < 200:
        raise ToolError("HTML manquant ou trop court.")
    if len(html) > 400_000:
        raise ToolError("Maquette trop lourde (400 Ko max) : pas d'images intégrées en base64.")
    m = Mockup.objects.create(prospect=p, html=html, note=(a.get("note") or "")[:200])
    services.log(p, "claude", "Claude a créé une maquette", text=_abs(request, m.get_absolute_url()))
    _done_requests(p, {"mockup"}, "Maquette : " + _abs(request, m.get_absolute_url()))
    if p.status in {"interesse", "rdv"} and not p.next_date:
        p.next_date, p.next_what = timezone.localdate(), "maquette"
        p.save(update_fields=["next_date", "next_what", "updated_at"])
    return {"ok": True, "url": _abs(request, m.get_absolute_url()),
            "manage_in_app": _abs(request, reverse("mockup", args=[p.pk])),
            "note": "Lien privé (non indexé). Les scripts sont bloqués à l'affichage."}


def t_log_activity(request, a):
    p = _get(a.get("id"))
    kind = a.get("kind")
    when = services.parse_day(a.get("when"))
    if kind in {"call", "visit"}:
        try:
            msg = services.record_result(p, kind, a.get("result") or "", when, a.get("text") or "",
                                         a.get("reason") or "")
        except ValueError:
            raise ToolError("result inconnu pour ce type d'action.") from None
    elif kind == "mail":
        msg = services.mail_sent(p, int(a.get("step") or 0), body=a.get("text") or "")
    elif kind == "sms":
        msg = services.mail_sent(p, -1, body=a.get("text") or "", channel="sms")
    elif kind == "note":
        services.log(p, "note", "Note", text=a.get("text") or "")
        msg = "Note ajoutée."
    else:
        raise ToolError("kind inconnu.")
    p.refresh_from_db()
    return {"ok": True, "message": msg, "prospect": _row(p)}


REQUEST_HOWTO = {
    "mail": "Écris le prochain mail (get_prospect with_prompts=true, suis prompt_next_mail) puis save_draft "
            "(kind=mail0…mail3 selon next_mail_step).",
    "sms": "Écris un SMS court (moins de 300 caractères, avec « STOP » pour ne plus être contacté) puis "
           "save_draft(kind=sms).",
    "script": "Prépare l'appel : accroche personnalisée, 3 questions, réponses aux objections probables pour ce "
              "métier, puis save_draft(kind=script).",
    "visit": "Prépare la visite en boutique (Fidelino) : accroche, questions, démo, objections, puis "
             "save_draft(kind=visit).",
    "mockup": "Crée la maquette (get_prospect with_prompts=true, suis prompt_mockup) puis save_mockup.",
    "check": "Vérifie sur le web : a-t-il un site à lui ? Facebook/Instagram ? autres contacts ? note Google ? "
             "toujours en activité ? Puis update_prospect (web_kind, website, contacts, rating, add_note).",
    "objection": "Réponds à l'objection décrite dans les instructions, puis save_draft(kind=note).",
    "other": "Suis les instructions, puis complete_request.",
}


def t_list_requests(request, a):
    reqs = AIRequest.objects.filter(status="pending").select_related("prospect")[: int(a.get("limit") or 10)]
    out = []
    for r in reqs:
        item = {"request_id": r.id, "kind": r.kind, "label": r.get_kind_display(), "instructions": r.instructions,
                "how": REQUEST_HOWTO.get(r.kind, ""), "asked_at": r.created_at.isoformat(timespec="minutes")}
        if r.prospect:
            item["prospect"] = _row(r.prospect)
        out.append(item)
    return {"pending": AIRequest.objects.filter(status="pending").count(), "requests": out}


def t_complete_request(request, a):
    try:
        r = AIRequest.objects.get(pk=int(a.get("request_id")))
    except (AIRequest.DoesNotExist, TypeError, ValueError):
        raise ToolError("Demande introuvable.") from None
    r.status = "cancelled" if a.get("cancel") else "done"
    r.result, r.done_at = (a.get("result") or "")[:2000], timezone.now()
    r.save()
    if r.prospect and r.result:
        services.log(r.prospect, "claude", f"Demande « {r.get_kind_display()} » : {r.get_status_display()}",
                     text=r.result)
    return {"ok": True, "status": r.status}


def t_add_prospects(request, a):
    camp = a.get("camp") or "site"
    items = a.get("prospects") or []
    hunt = Hunt.objects.create(kind="claude", status="done", params={"camp": camp, "count": len(items)},
                               started_at=timezone.now(), finished_at=timezone.now())
    bl = services.blacklist_snapshot()
    results, counts = [], {"created": 0, "merged": 0, "duplicate": 0, "blocked": 0}
    for it in items:
        web = (it.get("website") or "").strip()
        web_kind = it.get("web_kind") or (classify_url(web) if web else "unknown") or "unknown"
        if web_kind not in WEB_LABELS:
            web_kind = "unknown"
        sec = it.get("sector") if it.get("sector") in BY_KEY else ""
        rec = {
            "camp": camp, "name": it.get("name", "").strip(), "job": it.get("job") or (BY_KEY[sec].label if sec else ""),
            "sec": sec, "boss": it.get("boss", ""), "addr": it.get("address", ""), "cp": it.get("postcode", ""),
            "city": it.get("city", ""), "tel": it.get("phone", ""), "email": (it.get("email") or "").lower(),
            "web": web if web.startswith("http") else (f"https://{web}" if web else ""), "webKind": web_kind,
            "fb": it.get("facebook", ""), "ig": it.get("instagram", ""), "siret": (it.get("siret") or "").replace(" ", ""),
            "src": ["claude"] + ([it["source_url"]] if it.get("source_url") else []),
        }
        rec["dept"] = dept_from_cp(rec["cp"])
        if rec["email"]:
            rec["emailKind"] = "perso" if is_generic(rec["email"]) else "pro"
        if not rec["name"]:
            continue
        p, status = services.upsert_record(rec, hunt, bl)
        counts[status] += 1
        if p and status == "created":
            if it.get("rating"):
                p.rating = it["rating"][:60]
            if it.get("notes"):
                p.notes = f"[Claude] {it['notes']}"
            p.save()
            services.rescore(p)
        results.append({"name": rec["name"], "status": status, "id": p.id if p else None})
    hunt.found, hunt.created = len(items), counts["created"]
    hunt.updated, hunt.skipped = counts["merged"], counts["duplicate"] + counts["blocked"]
    hunt.add_log(f"{counts['created']} ajoutés, {counts['merged']} complétés, {counts['duplicate']} doublons, "
                 f"{counts['blocked']} sur la liste « ne plus contacter ».")
    hunt.save()
    return {"counts": counts, "results": results}


def t_start_hunt(request, a):
    if Hunt.objects.filter(status__in=["queued", "running"]).exists():
        raise ToolError("Une chasse est déjà en cours : get_hunt pour suivre son avancement.")
    kind = a.get("kind")
    if kind not in {"rge", "sirene", "local", "check"}:
        raise ToolError("kind : rge, sirene, local ou check.")
    if kind == "sirene" and not a.get("depts"):
        raise ToolError("Pour sirene, indique des départements (depts).")
    if kind == "check":
        params = {"limit": int(a.get("limit") or 1000)}
    else:
        params = {"limit": int(a.get("limit") or 300), "depts": a.get("depts") or [],
                  "sectors": a.get("sectors") or []}
    h = hunting.start(kind, params)
    return {"hunt_id": h.id, "status": h.status, "follow": "get_hunt", "app_url": _abs(request, reverse("hunt", args=[h.pk]))}


def t_get_hunt(request, a):
    hs = [Hunt.objects.get(pk=a["hunt_id"])] if a.get("hunt_id") else list(Hunt.objects.all()[:5])
    return {"hunts": [{"hunt_id": h.id, "kind": h.kind, "status": h.status, "progress": h.progress,
                       "found": h.found, "created": h.created, "updated": h.updated, "skipped": h.skipped,
                       "log_tail": h.log[-1500:], "created_at": h.created_at.isoformat(timespec="minutes")}
                      for h in hs]}


def t_stop_prospect(request, a):
    p = _get(a.get("id"))
    n = services.blacklist_prospect(p, (a.get("reason") or "demande de Claude")[:200])
    return {"ok": True, "blocked_keys": n}


HANDLERS = {
    "get_playbook": t_get_playbook, "get_today": t_get_today, "search_prospects": t_search_prospects,
    "get_prospect": t_get_prospect, "update_prospect": t_update_prospect, "save_draft": t_save_draft,
    "save_mockup": t_save_mockup, "log_activity": t_log_activity, "list_requests": t_list_requests,
    "complete_request": t_complete_request, "add_prospects": t_add_prospects, "start_hunt": t_start_hunt,
    "get_hunt": t_get_hunt, "stop_prospect": t_stop_prospect,
}


# ------------------------------------------------------------------ JSON-RPC


def _result(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def handle_message(request: HttpRequest, msg: dict) -> dict | None:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        if isinstance(msg, dict) and ("result" in msg or "error" in msg):
            return None  # réponse du client à une requête serveur : rien à faire
        return _error(msg.get("id") if isinstance(msg, dict) else None, -32600, "Requête invalide")
    mid, method, params = msg.get("id"), msg["method"], msg.get("params") or {}
    is_notification = "id" not in msg
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        wanted = params.get("protocolVersion")
        res = {
            "protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        res = {}
    elif method == "tools/list":
        res = {"tools": TOOLS}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            return _error(mid, -32602, f"Outil inconnu : {name}")
        backups.backup_if_due()  # Claude modifie aussi la base : copie du jour si pas encore faite
        try:
            data = fn(request, args)
            res = {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, default=str)}],
                   "isError": False}
        except ToolError as e:
            res = {"content": [{"type": "text", "text": str(e)}], "isError": True}
        except Exception as e:  # noqa: BLE001 - l'erreur est renvoyée à Claude, pas avalée
            log.exception("Outil MCP %s", name)
            res = {"content": [{"type": "text", "text": f"Erreur interne : {e}"}], "isError": True}
    elif method in {"resources/list", "prompts/list"}:
        res = {method.split("/")[0]: []}
    elif method == "resources/templates/list":
        res = {"resourceTemplates": []}
    else:
        return None if is_notification else _error(mid, -32601, f"Méthode inconnue : {method}")
    return None if is_notification else _result(mid, res)


def _authorized(request: HttpRequest, token: str | None) -> bool:
    expected = AppSettings.get().mcp_token
    given = token or ""
    auth = request.headers.get("Authorization", "")
    if not given and auth.lower().startswith("bearer "):
        given = auth[7:].strip()
    return bool(expected) and bool(given) and secrets.compare_digest(given, expected)


@csrf_exempt
def endpoint(request: HttpRequest, token: str | None = None) -> HttpResponse:
    if not _authorized(request, token):
        return JsonResponse(_error(None, -32001, "Jeton invalide"), status=401 if not token else 404)
    if request.method == "GET":
        resp = HttpResponse(status=405)
        resp["Allow"] = "POST"
        return resp
    if request.method == "DELETE":
        return HttpResponse(status=204)
    if request.method == "OPTIONS":
        return HttpResponse(status=204)
    if request.method != "POST":
        return HttpResponse(status=405)
    try:
        body = json.loads(request.body.decode("utf-8") or "null")
    except (ValueError, UnicodeDecodeError):
        return JsonResponse(_error(None, -32700, "JSON invalide"), status=400)
    if isinstance(body, list):
        out = [r for r in (handle_message(request, m) for m in body) if r is not None]
        return JsonResponse(out, safe=False) if out else HttpResponse(status=202)
    out = handle_message(request, body)
    if out is None:
        return HttpResponse(status=202)
    return JsonResponse(out, json_dumps_params={"ensure_ascii": False})
