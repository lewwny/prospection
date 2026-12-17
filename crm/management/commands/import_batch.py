import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from crm import hunting
from crm.models import Hunt


class Command(BaseCommand):
    help = "Importe des fichiers de prospects produits par le moteur (python -m engine …), sans doublon."

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+")

    def handle(self, *args, **o):
        for f in o["files"]:
            path = Path(f)
            if not path.exists():
                raise CommandError(f"Fichier introuvable : {f}")
            records = json.loads(path.read_text("utf-8"))
            if not isinstance(records, list):
                raise CommandError(f"{f} : il faut une liste de prospects")
            h = Hunt.objects.create(kind="import", params={"file": path.name}, status="running")
            counts = hunting.import_records(records, h)
            h.found, h.created, h.updated = len(records), counts["created"], counts["merged"]
            h.skipped = counts["duplicate"] + counts["blocked"]
            h.status = "done"
            h.add_log(f"{path.name} : {counts}")
            h.save()
            self.stdout.write(f"{path.name} : {counts['created']} nouveaux, {counts['merged']} complétés, "
                              f"{counts['duplicate']} déjà connus, {counts['blocked']} bloqués")
