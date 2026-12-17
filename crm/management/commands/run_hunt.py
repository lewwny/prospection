from django.core.management.base import BaseCommand

from crm import hunting


class Command(BaseCommand):
    help = "Exécute une chasse déjà créée (lancée automatiquement par l'appli)."

    def add_arguments(self, parser):
        parser.add_argument("hunt_id", type=int)

    def handle(self, *args, **opts):
        hunting.run(opts["hunt_id"])
