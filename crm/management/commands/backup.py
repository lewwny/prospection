import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Sauvegarde la base SQLite dans DATA_DIR/backups (garde les 14 dernières)."

    def add_arguments(self, parser):
        parser.add_argument("--keep", type=int, default=14)

    def handle(self, *args, **o):
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Base PostgreSQL : utilise les sauvegardes de ton hébergeur (ou pg_dump).")
        folder = Path(settings.DATA_DIR) / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"prospection-{datetime.now():%Y-%m-%d-%H%M%S}.sqlite3"
        src, dst = sqlite3.connect(db["NAME"]), sqlite3.connect(dest)
        try:
            src.backup(dst)  # copie cohérente, même pendant une chasse
        finally:
            src.close()
            dst.close()
        for old in sorted(folder.glob("prospection-*.sqlite3"))[: -o["keep"]]:
            old.unlink()
        self.stdout.write(f"Sauvegarde : {dest}")
