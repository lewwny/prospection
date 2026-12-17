from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db.models import Q
from django.utils import timezone

from crm.models import Prospect


class Command(BaseCommand):
    help = "Supprime les prospects sans contact depuis N années (recommandation CNIL : 3 ans). Garde les clients."

    def add_arguments(self, parser):
        parser.add_argument("--years", type=int, default=3)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **o):
        limit = timezone.now() - timedelta(days=365 * o["years"])
        qs = Prospect.objects.exclude(status__in=["gagne", "stop"]).filter(
            Q(last_contact__lt=limit) | Q(last_contact=None, created_at__lt=limit))
        n = qs.count()
        if not o["dry_run"]:
            qs.delete()
        self.stdout.write(f"{n} prospect(s) {'à supprimer' if o['dry_run'] else 'supprimé(s)'}.")
