"""Sauvegardes de la base SQLite : une copie automatique par jour sur le disque, et une copie à télécharger.

Avec PostgreSQL (DATABASE_URL), ce sont les sauvegardes de l'hébergeur qui comptent : tout ici renvoie None.
"""

from __future__ import annotations

import gzip
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection

KEEP = 14


def is_sqlite() -> bool:
    return connection.vendor == "sqlite"


def folder() -> Path:
    return Path(settings.DATA_DIR) / "backups"


def _copy(dest: Path) -> None:
    """Copie cohérente de la base en service vers `dest`, même pendant une chasse.

    VACUUM INTO lit la base comme n'importe quelle lecture : il respecte le délai d'attente de la connexion
    et échoue proprement au lieu d'attendre sans fin. Il ne peut pas tourner au milieu d'une transaction.
    """
    if connection.in_atomic_block:
        raise RuntimeError("sauvegarde impossible au milieu d'une transaction")
    with connection.cursor() as c:
        c.execute("VACUUM INTO %s", [str(dest)])


def _files() -> list[Path]:
    """Sauvegardes du plus ancienne à la plus récente (le nom commence par la date)."""
    return sorted(folder().glob("prospection-*.sqlite3*"))


def make_backup(keep: int = KEEP) -> Path | None:
    """Copie compressée de la base dans DATA_DIR/backups ; ne garde que les `keep` plus récentes."""
    if not is_sqlite():
        return None
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"prospection-{datetime.now():%Y-%m-%d-%H%M%S}.sqlite3.gz"
    tmp = d / "en-cours.sqlite3"
    tmp.unlink(missing_ok=True)
    try:
        _copy(tmp)
        with tmp.open("rb") as src, gzip.open(dest, "wb", compresslevel=6) as out:
            shutil.copyfileobj(src, out, 1 << 20)  # environ 4 fois plus petit
    finally:
        tmp.unlink(missing_ok=True)
    for old in _files()[:-keep]:
        old.unlink()
    return dest


def latest() -> datetime | None:
    """Date de la dernière sauvegarde automatique."""
    files = _files() if is_sqlite() else []
    return datetime.fromtimestamp(files[-1].stat().st_mtime) if files else None


def backup_if_due(hours: int = 20) -> Path | None:
    """Sauvegarde si la dernière date de plus de `hours` heures. Ne lève jamais d'erreur."""
    try:
        last = latest()
        if is_sqlite() and (last is None or datetime.now() - last > timedelta(hours=hours)):
            return make_backup()
    except Exception:  # noqa: BLE001 - une sauvegarde ratée ne doit jamais bloquer l'appli
        return None
    return None


def snapshot() -> Path:
    """Copie à jour de la base dans un fichier temporaire, pour la télécharger.

    SQLite : le fichier de la base lui-même. PostgreSQL (Neon…) : un export JSON de toutes tes données,
    à recharger dans une base neuve avec « python manage.py loaddata fichier.json ».
    """
    with tempfile.NamedTemporaryFile(suffix=".sqlite3" if is_sqlite() else ".json", delete=False) as f:
        dest = Path(f.name)  # un fichier vide est une base SQLite vide : la copie s'y écrit
    if is_sqlite():
        _copy(dest)
    else:
        from django.core.management import call_command

        call_command("dumpdata", "crm", "auth.user", natural_foreign=True, natural_primary=True,
                     output=str(dest), verbosity=0)
    return dest
