"""Variables disponibles dans tous les écrans."""

import os

from django.conf import settings
from django.utils import timezone

from . import services
from .models import CLOSED_STATUSES, AIRequest, Prospect

STAY_ON_SWITCH = {"today", "prospects", "pipeline", "hunts", "claude", "settings", "add"}


def ephemeral_db() -> bool:
    """Sur Render, une base SQLite hors d'un disque permanent est effacée à chaque redémarrage."""
    return (bool(os.environ.get("RENDER")) and settings.DATABASES["default"]["ENGINE"].endswith("sqlite3")
            and not os.path.ismount(settings.DATA_DIR))


def app(request):
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {"DEBUG": settings.DEBUG}
    camp = request.session.get("camp", "site")
    camp = camp if camp in {"site", "fid"} else "site"
    match = getattr(request, "resolver_match", None)
    nav = match.url_name if match else ""
    return {
        "DEBUG": settings.DEBUG,
        "EPHEMERAL_DB": ephemeral_db(),
        "CAMP": camp,
        "CAMP_LABEL": "Sites web" if camp == "site" else "Fidelino",
        "NAV": nav,
        # Changer de campagne te laisse sur le même écran quand ça a un sens
        "CAMP_NEXT": request.path if nav in STAY_ON_SWITCH else "/",
        "LOST_REASONS": services.LOST_REASONS,
        "CALL_RESULTS": services.CALL_RESULTS,
        "PENDING_AI": AIRequest.objects.filter(status="pending").count(),
        "DUE_COUNT": Prospect.objects.filter(camp=camp, next_date__lte=timezone.localdate())
        .exclude(status__in=CLOSED_STATUSES).count(),
    }
