from django.core.management.base import BaseCommand, CommandError

from crm import backups


class Command(BaseCommand):
    help = "Sauvegarde la base SQLite dans DATA_DIR/backups (garde les 14 dernières)."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=backups.KEEP)

    def handle(self, *args, **o):
        dest = backups.make_backup(o["keep"])
        if dest is None:
            raise CommandError("Base PostgreSQL : utilise les sauvegardes de ton hébergeur (ou pg_dump).")
        self.stdout.write(f"Sauvegarde : {dest}")
