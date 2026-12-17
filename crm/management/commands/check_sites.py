from django.core.management.base import BaseCommand

from crm import hunting


class Command(BaseCommand):
    help = "Cherche un site non déclaré pour les prospects pas encore vérifiés (et retire ceux qui en ont un)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=2000)

    def handle(self, *args, **o):
        h = hunting.start("check", {"limit": o["limit"]}, run_now=True)
        self.stdout.write(h.log)
