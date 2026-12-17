"""Au démarrage du serveur : premier compte (APP_USERNAME / APP_PASSWORD) et nettoyage des chasses figées."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from crm import hunting
from crm.models import AppSettings


class Command(BaseCommand):
    help = "Crée le premier compte s'il n'en existe aucun et prépare les réglages."

    def handle(self, *args, **o):
        User = get_user_model()
        if not User.objects.exists():
            if settings.APP_USERNAME and settings.APP_PASSWORD:
                User.objects.create_superuser(settings.APP_USERNAME, "", settings.APP_PASSWORD)
                self.stdout.write(f"Compte « {settings.APP_USERNAME} » créé.")
            else:
                self.stdout.write("Aucun compte : définis APP_USERNAME et APP_PASSWORD, "
                                  "ou lance « python manage.py createsuperuser ».")
        s = AppSettings.get()
        if settings.MCP_TOKEN and s.mcp_token != settings.MCP_TOKEN:
            s.mcp_token = settings.MCP_TOKEN
            s.save(update_fields=["mcp_token"])
        n = hunting.mark_stale()
        if n:
            self.stdout.write(f"{n} chasse(s) interrompue(s) marquée(s) en échec.")
