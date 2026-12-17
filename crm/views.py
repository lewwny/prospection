"""Écrans de l'appli (pensés pour le téléphone)."""

from __future__ import annotations

import csv
import math
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.http import FileResponse, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from engine.geo import dept_from_cp
from engine.sectors import BY_KEY, camp_sectors

from . import backups, hunting, services, writing
from .france import DEPTS, dept_name
from .models import (
    CLOSED_STATUSES,
    NEXT_WHAT,
    OPEN_STATUSES,
    STATUS_LABELS,
    STATUS_LABELS_FID,
    STATUSES,
    WEB_KINDS,
    Activity,
    AIRequest,
    AppSettings,
    BlacklistEntry,
    Draft,
    Hunt,
    Mockup,
    Prospect,
)

PAGE = 40


# ------------------------------------------------------------------ outils


def camp_of(request: HttpRequest) -> str:
    c = request.session.get("camp", "site")
    return c if c in {"site", "fid"} else "site"


def is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"


def toast(response: HttpResponse, msg: str) -> HttpResponse:
    import json

    response["HX-Trigger"] = json.dumps({"toast": msg})
    return response


def back_or(request: HttpRequest, default: str) -> str:
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if nxt and url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()):
        return nxt
    return default


def statuses_for(camp: str) -> list[tuple[str, str]]:
    labels = STATUS_LABELS_FID if camp == "fid" else STATUS_LABELS
    return [(k, labels[k]) for k, _ in STATUSES]


def km(a_lat, a_lon, b_lat, b_lon) -> float:
    r = math.radians
    h = math.sin(r(b_lat - a_lat) / 2) ** 2 + math.cos(r(a_lat)) * math.cos(r(b_lat)) * math.sin(r(b_lon - a_lon) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def links(p: Prospect) -> dict[str, str]:
    q = " ".join(x for x in (p.name, p.city) if x)
    out = {
        "google": "https://www.google.com/search?" + urlencode({"q": q}),
        "maps": "https://www.google.com/maps/search/?" + urlencode({"api": 1, "query": " ".join(
            x for x in (p.name, p.address, p.postcode, p.city) if x)}),
        "pj": "https://www.pagesjaunes.fr/annuaire/chercherlespros?" + urlencode({"quoiqui": p.name, "ou": p.city}),
    }
    if p.siret:
        out["annuaire"] = f"https://annuaire-entreprises.data.gouv.fr/etablissement/{p.siret}"
    cert = (p.extra or {}).get("cert") or ""
    if cert.startswith("https://"):
        out["cert"] = cert
    return out


def gmail_url(to: str, subject: str, body: str) -> str:
    return "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": 1, "to": to, "su": subject,
                                                          "body": body}, quote_via=quote)


# ------------------------------------------------------------------ campagne


@login_required
def switch_camp(request, camp: str):
    if camp in {"site", "fid"}:
        request.session["camp"] = camp
    return redirect(back_or(request, reverse("today")))


# ------------------------------------------------------------------ aujourd'hui


@login_required
@never_cache
def today(request):
    backups.backup_if_due()  # une copie de la base par jour, au premier passage
    camp = camp_of(request)
    cfg = AppSettings.get().merged
    t = timezone.localdate()
    base = Prospect.objects.filter(camp=camp)
    active = base.exclude(status__in=CLOSED_STATUSES)
    due_qs = active.filter(next_date__lte=t).order_by("next_date", "-score")
    counts = services.today_counts(camp)
    cap, cap_note = services.mail_cap(cfg)
    goals = cfg["goals"]
    fresh = base.filter(status="nouveau").exclude(web_kind="site")
    won = base.filter(status="gagne").aggregate(n=Count("id"), setup=Sum("deal_setup"), mrr=Sum("deal_mrr"))
    ctx = {
        "camp": camp, "cfg": cfg, "due": list(due_qs[:25]), "due_count": due_qs.count(), "counts": counts,
        "cap": cap, "cap_note": cap_note, "goals": goals, "won": won,
        "rdv": base.filter(status="rdv", next_date__gte=t).order_by("next_date")[:5],
        "total": base.count(), "fresh_count": fresh.count(),
        "pending_ai": AIRequest.objects.filter(status="pending").count(),
        "hunts_running": Hunt.objects.filter(status__in=["queued", "running"]).exists(),
        "setup_needed": not cfg["me"].get("name"),
    }
    if camp == "site":
        to_call = list(fresh.exclude(phone="").order_by("-score", "id")[:8])
        left = max(0, cap - counts["mail"])
        to_mail = []
        if left:
            to_mail = list(fresh.exclude(email="").filter(mail_step__isnull=True)
                           .exclude(id__in=[p.id for p in to_call]).order_by("-score", "id")[:left])
        ctx.update(to_call=to_call, to_mail=to_mail, mail_left=left)
    else:
        ctx.update(_tour(request, fresh, cfg))
    return render(request, "crm/today.html", ctx)


def _tour(request, fresh, cfg) -> dict:
    """Tournée Fidelino : la commune la plus riche en commerces à voir, dans un ordre de passage logique."""
    home = cfg["home"]
    rows = (fresh.exclude(lat=None).exclude(city="").values("city").annotate(n=Count("id"))
            .order_by("-n", "city")[:10])
    communes = [(r["city"], r["n"]) for r in rows]
    chosen = request.GET.get("commune") or (communes[0][0] if communes else "")
    stops = list(fresh.filter(city=chosen).exclude(lat=None).order_by("-score")[:9]) if chosen else []
    ordered, maps = [], ""
    if stops:
        cur = (home.get("lat"), home.get("lon")) if home.get("lat") is not None else (stops[0].lat, stops[0].lon)
        rest = stops[:]
        while rest:
            nxt = min(rest, key=lambda p: km(cur[0], cur[1], p.lat, p.lon))
            rest.remove(nxt)
            ordered.append(nxt)
            cur = (nxt.lat, nxt.lon)
        params = {"api": 1, "travelmode": "driving", "destination": f"{ordered[-1].lat},{ordered[-1].lon}"}
        if home.get("lat") is not None:
            params["origin"] = f"{home['lat']},{home['lon']}"
        if len(ordered) > 1:
            params["waypoints"] = "|".join(f"{p.lat},{p.lon}" for p in ordered[:-1])
        maps = "https://www.google.com/maps/dir/?" + urlencode(params)
    return {"communes": communes, "commune": chosen, "stops": ordered, "maps": maps}


# ------------------------------------------------------------------ liste


@login_required
@never_cache
def prospects(request):
    camp = camp_of(request)
    g = request.GET
    qs = Prospect.objects.filter(camp=camp)
    status = g.get("status", "")
    t = timezone.localdate()
    if status == "due":
        qs = qs.filter(next_date__lte=t).exclude(status__in=CLOSED_STATUSES)
    elif status:
        qs = qs.filter(status=status)
    else:
        qs = qs.exclude(status="stop")
    if g.get("grade"):
        qs = qs.filter(grade=g["grade"])
    if g.get("sector"):
        qs = qs.filter(sector=g["sector"])
    if g.get("dept"):
        qs = qs.filter(dept=g["dept"])
    if g.get("hunt"):
        qs = qs.filter(hunt_id=g["hunt"])
    contact = g.get("contact", "")
    if contact == "mob":
        qs = qs.filter(mobile=True).exclude(phone="")
    elif contact == "tel":
        qs = qs.exclude(phone="")
    elif contact == "email":
        qs = qs.exclude(email="")
    elif contact == "both":
        qs = qs.exclude(phone="").exclude(email="")
    if g.get("web"):
        qs = qs.filter(web_kind=g["web"])
    if g.get("checked") == "1":
        qs = qs.exclude(web_checked=None)
    q = g.get("q", "").strip()
    if q:
        digits = "".join(c for c in q if c.isdigit())
        cond = (Q(name__icontains=q) | Q(legal_name__icontains=q) | Q(city__icontains=q) | Q(boss__icontains=q)
                | Q(job__icontains=q) | Q(email__icontains=q))
        if len(digits) >= 4:
            cond |= Q(phone_e164__contains=digits[-8:]) | Q(postcode__startswith=digits) | Q(siret__startswith=digits)
        qs = qs.filter(cond)
    sort = g.get("sort", "score")
    order = {"score": ["-score", "id"], "recent": ["-created_on", "-score"], "dist": ["dist_km", "-score"],
             "city": ["city", "name"], "next": ["next_date", "-score"], "new": ["-created_at", "-score"]}
    qs = qs.order_by(*order.get(sort, order["score"]))
    page = Paginator(qs, PAGE).get_page(g.get("page"))
    params = g.copy()
    params.pop("page", None)
    ctx = {
        "camp": camp, "page": page, "total": page.paginator.count, "f": g, "qs_params": params.urlencode(),
        "statuses": statuses_for(camp), "sectors": [(s.key, s.label) for s in camp_sectors("site" if camp == "site" else "fidelino")],
        "depts": [(d, dept_name(d)) for d in Prospect.objects.filter(camp=camp).exclude(dept="")
                  .values_list("dept", flat=True).distinct().order_by("dept")],
        "web_kinds": WEB_KINDS,
    }
    if is_htmx(request) and g.get("page"):
        return render(request, "crm/_rows.html", ctx)
    return render(request, "crm/prospects.html", ctx)


# ------------------------------------------------------------------ fiche


def _fiche_ctx(request, p: Prospect) -> dict:
    cfg = AppSettings.get().merged
    return {
        "p": p, "camp": p.camp, "cfg": cfg, "links": links(p), "dept_name": dept_name(p.dept),
        "activities": p.activities.all()[:40], "drafts": p.drafts.all()[:6], "mockups": p.mockups.all()[:5],
        "requests": p.requests.filter(status="pending"), "statuses": statuses_for(p.camp),
        "results": services.CALL_RESULTS if p.camp == "site" else services.VISIT_RESULTS,
        "kind": "call" if p.camp == "site" else "visit", "lost_reasons": services.LOST_REASONS,
        "next_choices": NEXT_WHAT, "services": writing.services(p), "today": timezone.localdate(),
        "tomorrow": timezone.localdate() + timedelta(days=1), "sector_label": BY_KEY.get(p.sector).label
        if BY_KEY.get(p.sector) else "", "years": writing.years_active(p),
    }


@login_required
@never_cache
def prospect(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    if camp_of(request) != p.camp:
        request.session["camp"] = p.camp
    return render(request, "crm/prospect.html", _fiche_ctx(request, p))


def _suivi(request, p: Prospect, msg: str = "") -> HttpResponse:
    if is_htmx(request):
        p.refresh_from_db()
        ctx = _fiche_ctx(request, p)
        ctx["oob"] = True
        resp = render(request, "crm/_suivi.html", ctx)
        return toast(resp, msg) if msg else resp
    if msg:
        messages.success(request, msg)
    return redirect(p)


@login_required
@require_POST
def set_status(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    s = request.POST.get("status", "")
    if s not in STATUS_LABELS:
        return HttpResponse(status=400)
    services.set_status(p, s)
    return _suivi(request, p, "Statut : " + p.status_label)


@login_required
@require_POST
def record_result(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    when = services.parse_day(request.POST.get("when"))
    try:
        msg = services.record_result(p, request.POST.get("kind", "call"), request.POST.get("result", ""), when,
                                     request.POST.get("note", "").strip(), request.POST.get("reason", "").strip())
    except ValueError:
        return HttpResponse(status=400)
    return _suivi(request, p, msg)


@login_required
@require_POST
def set_next(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    p.next_date = services.parse_day(request.POST.get("next_date"))
    what = request.POST.get("next_what", "")
    p.next_what = what if what in dict(NEXT_WHAT) else ""
    p.save(update_fields=["next_date", "next_what", "updated_at"])
    msg = f"Prochaine action : {p.next_label or 'aucune'}" + (f" le {p.next_date:%d/%m}" if p.next_date else "")
    return _suivi(request, p, msg)


@login_required
@require_POST
def save_notes(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    notes = request.POST.get("notes", "")
    if notes != p.notes:
        p.notes = notes
        p.save(update_fields=["notes", "updated_at"])
    if is_htmx(request):
        return HttpResponse('<span class="saved">Enregistré</span>')
    return redirect(p)


@login_required
@require_POST
def save_deal(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)

    def dec(v):
        try:
            return Decimal(str(v).replace(",", ".").replace("€", "").strip()) if str(v).strip() else None
        except InvalidOperation:
            return None

    p.deal_setup, p.deal_mrr = dec(request.POST.get("deal_setup")), dec(request.POST.get("deal_mrr"))
    p.save(update_fields=["deal_setup", "deal_mrr", "updated_at"])
    return _suivi(request, p, "Montants enregistrés")


@login_required
@require_POST
def quick_web(request, pk: int):
    """Résultat de ta vérification sur Google, en un geste : pas de site / a un site / Facebook seulement…"""
    p = get_object_or_404(Prospect, pk=pk)
    kind = request.POST.get("web_kind", "")
    if kind not in dict(WEB_KINDS):
        return HttpResponse(status=400)
    url = request.POST.get("website", "").strip()
    if url and not url.startswith(("http://", "https://")):
        url = "https://" + url
    p.web_kind, p.web_checked = kind, timezone.localdate()
    if url:
        p.website = url
    extra = dict(p.extra or {})
    extra.pop("maybeSite", None)
    extra["edited"] = sorted(set(extra.get("edited", [])) | {"web_kind"} | ({"website"} if url else set()))
    p.extra = extra
    p.save()
    services.rescore(p)
    services.log(p, "edit", f"Présence web vérifiée : {p.web_label}", text=url)
    if kind == "site" and p.status == "nouveau":
        services.set_status(p, "perdu")
        Prospect.objects.filter(pk=p.pk).update(lost_reason="A déjà un site")
        return _suivi(request, p, "Noté : il a déjà un site, on le retire de tes listes.")
    return _suivi(request, p, "Vérifié : " + p.web_label)


@login_required
def edit_prospect(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    errors: dict[str, str] = {}
    if request.method == "POST":
        d = request.POST
        phone, phone2 = d.get("phone", "").strip(), d.get("phone2", "").strip()
        email = d.get("email", "").strip().lower()
        e1, e2 = services.e164(phone), services.e164(phone2)
        if phone and not e1:
            errors["phone"] = "Numéro invalide"
        if email and "@" not in email:
            errors["email"] = "Email invalide"
        dup = services.find_duplicate(phones=[e1, e2], email=email, exclude_pk=p.pk) if (e1 or e2 or email) else None
        if dup:
            errors["dup"] = dup
        if not errors:
            before = {f: getattr(p, f) for f in ("phone", "phone2", "email", "website", "web_kind", "boss")}
            p.phone, p.phone_e164 = services.national(phone) if e1 else "", e1
            p.phone2, p.phone2_e164 = services.national(phone2) if e2 else "", e2
            p.mobile = services.is_mobile(phone)
            p.email = email
            if email:
                from engine.contacts import is_generic

                p.email_kind = "perso" if is_generic(email) else "pro"
            web = d.get("website", "").strip()
            if web and not web.startswith(("http://", "https://")):
                web = "https://" + web
            p.website = web
            wk = d.get("web_kind", p.web_kind)
            p.web_kind = wk if wk in dict(WEB_KINDS) else p.web_kind
            if d.get("web_checked"):
                p.web_checked = timezone.localdate()
            for f in ("facebook", "instagram"):
                v = d.get(f, "").strip()
                setattr(p, f, v if v.startswith("https://") else "")
            p.hours = d.get("hours", "").strip()[:250]
            p.rating = d.get("rating", "").strip()[:60]
            p.boss = d.get("boss", "").strip()[:120]
            p.name = d.get("name", "").strip()[:200] or p.name
            changed = [f for f, v in before.items() if getattr(p, f) != v]
            extra = dict(p.extra or {})
            extra["edited"] = sorted(set(extra.get("edited", [])) | set(changed))
            if "web_kind" in changed or d.get("web_checked"):
                extra.pop("maybeSite", None)
            p.extra = extra
            p.save()
            services.rescore(p)
            if changed:
                services.log(p, "edit", "Fiche modifiée : " + ", ".join(changed))
            messages.success(request, "Fiche enregistrée")
            return redirect(p)
    return render(request, "crm/edit.html", {"p": p, "camp": p.camp, "errors": errors, "web_kinds": WEB_KINDS})


# ------------------------------------------------------------------ mails, SMS, scripts


def _default_step(p: Prospect) -> int:
    return 0 if p.mail_step is None else min(3, p.mail_step + 1)


@login_required
def mail(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    cfg = AppSettings.get().merged
    if request.method == "POST":
        step = int(request.POST.get("step") or 0)
        msg = services.mail_sent(p, step, request.POST.get("subject", ""), request.POST.get("body", ""))
        Draft.objects.filter(prospect=p, kind=f"mail{step}", used_at=None).update(used_at=timezone.now())
        messages.success(request, msg)
        return redirect(back_or(request, p.get_absolute_url()))
    try:
        step = max(0, min(3, int(request.GET.get("step", _default_step(p)))))
    except ValueError:
        step = 0
    kind = "mail0" if p.camp == "fid" else f"mail{step}"
    draft = p.drafts.filter(kind=kind).first()
    subject, body = (draft.subject, draft.body) if draft else writing.mail_template(p, step, cfg)
    counts = services.today_counts()
    cap, cap_note = services.mail_cap(cfg)
    return render(request, "crm/mail.html", {
        "p": p, "camp": p.camp, "step": step, "steps": services.MAIL_STEPS, "subject": subject, "body": body,
        "draft": draft, "gmail": gmail_url(p.email, subject, body), "sent_today": counts["mail"], "cap": cap,
        "cap_note": cap_note, "prompt": writing.prompt_mail(p, cfg, step), "cfg": cfg,
        "next": request.GET.get("next", ""),
    })


@login_required
def sms(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    cfg = AppSettings.get().merged
    if request.method == "POST":
        messages.success(request, services.mail_sent(p, -1, body=request.POST.get("body", ""), channel="sms"))
        return redirect(p)
    draft = p.drafts.filter(kind="sms").first()
    body = draft.body if draft else writing.sms_template(p, cfg)
    to = p.phone_e164 if p.mobile else ""
    return render(request, "crm/sms.html", {"p": p, "camp": p.camp, "body": body, "draft": draft, "to": to,
                                            "sms_url": f"sms:{to}?&body={quote(body)}" if to else ""})


@login_required
def script(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    cfg = AppSettings.get().merged
    steps = writing.visit_script(p, cfg) if p.camp == "fid" else writing.call_script(p, cfg)
    draft = p.drafts.filter(kind="visit" if p.camp == "fid" else "script").first()
    return render(request, "crm/script.html", {
        "p": p, "camp": p.camp, "steps": steps, "objections": writing.objections(p, cfg), "draft": draft,
        "facts": writing.facts(p, cfg),
    })


@login_required
def mockup(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    cfg = AppSettings.get().merged
    if request.method == "POST":
        html = request.POST.get("html", "").strip()
        if "<" not in html:
            messages.error(request, "Colle le code HTML de la maquette.")
        else:
            m = Mockup.objects.create(prospect=p, html=_clean_html(html), note="collée à la main")
            services.log(p, "edit", "Maquette ajoutée")
            messages.success(request, "Maquette enregistrée : envoie-lui le lien !")
            return redirect(reverse("mockup", args=[p.pk]) + f"#m{m.pk}")
    return render(request, "crm/mockup.html", {
        "p": p, "camp": p.camp, "brief": writing.brief(p, cfg), "prompt": writing.prompt_mockup(p, cfg),
        "mockups": p.mockups.all(), "pending": p.requests.filter(kind="mockup", status="pending").exists(),
    })


def _clean_html(html: str) -> str:
    html = html.strip()
    if html.startswith("```"):
        html = html.split("\n", 1)[-1]
        html = html.rsplit("```", 1)[0]
    return html.strip()


@login_required
@require_POST
def mockup_delete(request, pk: int):
    m = get_object_or_404(Mockup, pk=pk)
    p = m.prospect
    m.delete()
    messages.success(request, "Maquette supprimée")
    return redirect(reverse("mockup", args=[p.pk]))


def mockup_public(request, token: str):
    """Page publique (lien privé) de la maquette, à envoyer au prospect. Aucun script ne peut s'y exécuter."""
    m = get_object_or_404(Mockup, token=token)
    if not request.user.is_authenticated:  # tes propres aperçus ne comptent pas
        Mockup.objects.filter(pk=m.pk).update(views=F("views") + 1)
        if m.views == 0:
            # Signal chaud : il regarde sa maquette en ce moment, c'est le moment d'appeler
            p = m.prospect
            services.log(p, "claude", "Le prospect a ouvert sa maquette", "opened")
            if p.status not in CLOSED_STATUSES and (not p.next_date or p.next_date > timezone.localdate()):
                p.next_date, p.next_what = timezone.localdate(), "appel"
                p.save(update_fields=["next_date", "next_what", "updated_at"])
    resp = HttpResponse(m.html, content_type="text/html; charset=utf-8")
    resp["Content-Security-Policy"] = ("default-src 'none'; style-src 'unsafe-inline' https://fonts.googleapis.com; "
                                       "font-src https://fonts.gstatic.com data:; img-src data: https:; "
                                       "base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
    resp["X-Robots-Tag"] = "noindex, nofollow"
    resp["Referrer-Policy"] = "no-referrer"
    return resp


@login_required
@require_POST
def ask_claude(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    kind = request.POST.get("kind", "")
    if kind not in dict(AIRequest.KINDS):
        return HttpResponse(status=400)
    if not p.requests.filter(kind=kind, status="pending").exists():
        AIRequest.objects.create(prospect=p, kind=kind, instructions=request.POST.get("instructions", "")[:2000])
    msg = "Demande envoyée à Claude. Dis-lui « traite mes demandes Prospection »."
    if is_htmx(request):
        return toast(HttpResponse('<span class="chip ok">Demandé à Claude</span>'), msg)
    messages.success(request, msg)
    return redirect(back_or(request, p.get_absolute_url()))


@login_required
def stop(request, pk: int):
    p = get_object_or_404(Prospect, pk=pk)
    if request.method == "POST":
        services.blacklist_prospect(p, request.POST.get("reason", "").strip()[:200])
        messages.success(request, f"{p.name} ne sera plus jamais proposé.")
        return redirect("prospects")
    return render(request, "crm/stop.html", {"p": p, "camp": p.camp})


# ------------------------------------------------------------------ pipeline


@login_required
@never_cache
def pipeline(request):
    camp = camp_of(request)
    base = Prospect.objects.filter(camp=camp)
    labels = STATUS_LABELS_FID if camp == "fid" else STATUS_LABELS
    counts = dict(base.values_list("status").annotate(n=Count("id")))
    total = sum(counts.values()) or 1
    touched = sum(v for k, v in counts.items() if k != "nouveau")
    funnel = [
        ("Contactés", touched),
        ("Intéressés", sum(counts.get(k, 0) for k in ("interesse", "rdv", "devis", "gagne"))),
        ("RDV / démo" if camp == "fid" else "RDV", sum(counts.get(k, 0) for k in ("rdv", "devis", "gagne"))),
        ("Gagnés", counts.get("gagne", 0)),
    ]
    top = max(1, funnel[0][1])
    columns = []
    for s in OPEN_STATUSES + ["gagne"]:
        items = list(base.filter(status=s).order_by("next_date", "-score")[:40])
        columns.append((s, labels[s], counts.get(s, 0), items))
    won = base.filter(status="gagne").aggregate(setup=Sum("deal_setup"), mrr=Sum("deal_mrr"))
    return render(request, "crm/pipeline.html", {
        "camp": camp, "funnel": [(lab, n, round(100 * n / top)) for lab, n in funnel], "columns": columns,
        "won": won, "total": total, "lost": counts.get("perdu", 0), "new": counts.get("nouveau", 0),
    })


# ------------------------------------------------------------------ chasses


@login_required
@never_cache
def hunts(request):
    if request.method == "POST":
        d = request.POST
        kind = d.get("kind", "")
        if kind not in {"rge", "sirene", "local", "osm", "check"}:
            return HttpResponse(status=400)
        if Hunt.objects.filter(status__in=["queued", "running"]).exists():
            messages.error(request, "Une chasse est déjà en cours : attends qu'elle finisse.")
            return redirect("hunts")
        depts = [x.strip().upper() for x in d.get("depts", "").replace(";", ",").split(",") if x.strip()]
        params = {"limit": int(d.get("limit") or 300), "depts": depts, "sectors": d.getlist("sectors"),
                  "months": int(d.get("months") or 18)}
        if d.get("radius"):
            params["radius"] = float(d["radius"])
        if kind == "local":
            home = AppSettings.get().merged["home"]
            if home.get("lat") is None:
                messages.error(request, "Renseigne d'abord ta commune dans les réglages.")
                return redirect("settings")
        h = hunting.start(kind, params)
        return redirect("hunt", pk=h.pk)
    hunting.mark_stale()
    cfg = AppSettings.get().merged
    return render(request, "crm/hunts.html", {
        "camp": camp_of(request), "hunts": Hunt.objects.all()[:30], "cfg": cfg,
        "running": Hunt.objects.filter(status__in=["queued", "running"]).first(),
        "site_sectors": [(s.key, s.label) for s in camp_sectors("site") if s.key in
                         {"therapeute", "reeducation", "coach", "salle-sport"}],
        "rge_left": None,
    })


@login_required
@never_cache
def hunt(request, pk: int):
    h = get_object_or_404(Hunt, pk=pk)
    tpl = "crm/_hunt.html" if is_htmx(request) else "crm/hunt.html"
    return render(request, tpl, {"h": h, "camp": camp_of(request)})


# ------------------------------------------------------------------ ajout manuel


@login_required
def add(request):
    camp = camp_of(request)
    errors, data = {}, {}
    if request.method == "POST":
        data = request.POST
        name = data.get("name", "").strip()
        phone, email = data.get("phone", "").strip(), data.get("email", "").strip().lower()
        e1 = services.e164(phone)
        if not name:
            errors["name"] = "Le nom est obligatoire"
        if phone and not e1:
            errors["phone"] = "Numéro invalide"
        dup = services.find_duplicate(phones=[e1], email=email, name=name, postcode=data.get("postcode", "").strip())
        if dup:
            errors["dup"] = dup
        if not errors:
            sec = data.get("sector", "")
            rec = {
                "camp": data.get("camp") or camp, "name": name, "sec": sec,
                "job": BY_KEY[sec].label if sec in BY_KEY else data.get("job", ""), "city": data.get("city", "").strip(),
                "cp": data.get("postcode", "").strip(), "tel": phone, "email": email,
                "web": data.get("website", "").strip(), "webKind": data.get("web_kind") or "unknown",
                "src": ["manuel"],
            }
            rec["dept"] = dept_from_cp(rec["cp"])
            hunt_obj, _ = Hunt.objects.get_or_create(kind="manual", defaults={"status": "done"})
            p, status = services.upsert_record(rec, hunt_obj)
            if p and status == "created":
                p.notes = data.get("notes", "")
                p.save()
                services.rescore(p)
                messages.success(request, "Prospect ajouté")
                return redirect(p)
            errors["dup"] = p
    return render(request, "crm/add.html", {
        "camp": camp, "errors": errors, "data": data, "web_kinds": WEB_KINDS,
        "sectors": [(s.key, s.label) for s in camp_sectors("site" if camp == "site" else "fidelino")],
    })


# ------------------------------------------------------------------ Claude

SAYINGS = [
    "Prépare mes mails du jour dans Prospection.",
    "Vérifie sur le web les 20 meilleurs prospects de Prospection pas encore vérifiés : ont-ils vraiment aucun site ?",
    "Crée la maquette du site de mon prospect le plus chaud dans Prospection.",
    "Trouve 20 plombiers sans site internet autour de Bordeaux et ajoute-les à Prospection.",
    "Prépare mes appels de demain dans Prospection : pour chacun, l'accroche et les objections probables.",
    "Analyse mon suivi Prospection : qu'est-ce qui marche et que dois-je changer ?",
]


@login_required
@never_cache
def claude(request):
    s = AppSettings.get()
    if request.method == "POST":
        rid = request.POST.get("cancel")
        if rid:
            AIRequest.objects.filter(pk=rid, status="pending").update(status="cancelled")
        return redirect("claude")
    mcp_url = request.build_absolute_uri(reverse("mcp_token", args=[s.mcp_token]))
    return render(request, "crm/claude.html", {
        "camp": camp_of(request), "pending": AIRequest.objects.filter(status="pending").select_related("prospect"),
        "done": AIRequest.objects.filter(status="done").select_related("prospect").order_by("-done_at")[:15],
        "mcp_url": mcp_url, "is_local": request.get_host().split(":")[0] in {"localhost", "127.0.0.1"},
        "sayings": SAYINGS,
    })


# ------------------------------------------------------------------ réglages


SETTINGS_FIELDS = {
    "me": ["name", "brand", "site", "email", "phone", "city", "refs"],
    "offer": ["price", "launch", "mrr", "commit", "pro", "incl"],
    "fid": ["name", "price", "trial", "site", "pitch"],
    "mail": ["start", "cap", "sig", "optout"],
    "goals": ["calls", "mails", "visits"],
    "home": ["name", "radius"],
}
NUMERIC = {("offer", "price"), ("offer", "launch"), ("offer", "mrr"), ("offer", "commit"), ("offer", "pro"),
           ("fid", "price"), ("fid", "trial"), ("mail", "cap"), ("goals", "calls"), ("goals", "mails"),
           ("goals", "visits"), ("home", "radius")}


@login_required
def settings_view(request):
    s = AppSettings.get()
    if request.method == "POST":
        data = s.merged
        for section, keys in SETTINGS_FIELDS.items():
            for k in keys:
                v = request.POST.get(f"{section}.{k}", "").strip()
                if (section, k) in NUMERIC:
                    try:
                        v = float(v.replace(",", ".")) if v else 0
                        v = int(v) if v == int(v) else v
                    except ValueError:
                        v = data[section].get(k)
                data[section][k] = v
        old_home = (s.data or {}).get("home", {})
        if data["home"].get("name") and (data["home"]["name"] != old_home.get("name") or old_home.get("lat") is None):
            from engine.geo import geocode_commune

            found = geocode_commune(data["home"]["name"])
            if found:
                data["home"].update(found)
                messages.success(request, f"Point de départ : {found['name']} ({found['cp']})")
            else:
                messages.error(request, "Commune introuvable : vérifie l'orthographe.")
        elif not data["home"].get("name"):
            data["home"].update(lat=None, lon=None)
        s.data = data
        s.save()
        messages.success(request, "Réglages enregistrés")
        return redirect("settings")
    return render(request, "crm/settings.html", {
        "camp": camp_of(request), "cfg": s.merged, "blacklist": BlacklistEntry.objects.all()[:200],
        "bl_count": BlacklistEntry.objects.count(), "counts": {
            "site": Prospect.objects.filter(camp="site").count(), "fid": Prospect.objects.filter(camp="fid").count()},
        "sqlite": settings.DATABASES["default"]["ENGINE"].endswith("sqlite3"), "last_backup": backups.latest(),
    })


@login_required
def backup_download(request):
    """Copie complète de la base, à garder sur ton téléphone ou ton drive."""
    path = backups.snapshot()
    if path is None:
        messages.error(request, "Ta base est sur PostgreSQL : utilise les sauvegardes de ton hébergeur.")
        return redirect("settings")
    f = path.open("rb")
    path.unlink()  # le fichier reste lisible tant qu'il est ouvert, puis disparaît
    return FileResponse(f, as_attachment=True, filename=f"prospection-{timezone.localdate()}.sqlite3")


@login_required
@require_POST
def blacklist_remove(request, pk: int):
    BlacklistEntry.objects.filter(pk=pk).delete()
    messages.success(request, "Retiré de la liste « ne plus contacter »")
    return redirect(reverse("settings") + "#liste-noire")


@login_required
@require_POST
def new_token(request):
    from .models import new_token as make

    s = AppSettings.get()
    s.mcp_token = make()
    s.save(update_fields=["mcp_token"])
    messages.success(request, "Nouveau lien créé : mets à jour le connecteur dans Claude.")
    return redirect("claude")


@login_required
def export_csv(request):
    camp = request.GET.get("camp") or camp_of(request)
    qs = Prospect.objects.filter(camp=camp).exclude(status="stop").order_by("-score")
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="prospects-{camp}-{timezone.localdate()}.csv"'
    resp.write("\ufeff")
    w = csv.writer(resp, delimiter=";")
    w.writerow(["Nom", "Métier", "Dirigeant", "Téléphone", "Email", "Ville", "Code postal", "Site", "Présence web",
                "Note", "Score", "Statut", "Prochaine action", "Date", "Notes", "SIRET"])
    for p in qs.iterator():
        w.writerow([p.name, p.job, p.boss, p.phone, p.email, p.city, p.postcode, p.website, p.web_label, p.grade,
                    p.score, p.status_label, p.next_label, p.next_date or "", p.notes, p.siret])
    return resp


# ------------------------------------------------------------------ technique


def healthz(request):
    from django.db import connection

    with connection.cursor() as c:
        c.execute("SELECT 1")
    return JsonResponse({"ok": True})


def manifest(request):
    return JsonResponse({
        "name": "Prospection", "short_name": "Prospection", "start_url": "/", "scope": "/", "display": "standalone",
        "background_color": "#111111", "theme_color": "#111111", "lang": "fr",
        "icons": [
            {"src": "/static/crm/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "/static/crm/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "/static/crm/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }, content_type="application/manifest+json")


def service_worker(request):
    js = """const C='prospection-v1';
self.addEventListener('install',e=>{self.skipWaiting()});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(x=>x!==C).map(x=>caches.delete(x)))));self.clients.claim()});
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
 if(e.request.method!=='GET'||u.origin!==location.origin||!u.pathname.startsWith('/static/'))return;
 e.respondWith(caches.open(C).then(c=>c.match(e.request).then(r=>r||fetch(e.request).then(n=>{if(n.ok)c.put(e.request,n.clone());return n}))))});"""
    resp = HttpResponse(js, content_type="application/javascript")
    resp["Service-Worker-Allowed"] = "/"
    resp["Cache-Control"] = "no-cache"
    return resp
