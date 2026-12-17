"""Sauvegardes de la base SQLite : une copie automatique par jour sur le disque, et une copie à télécharger.

Avec PostgreSQL (DATABASE_URL), ce sont les sauvegardes de l'hébergeur qui comptent : tout ici renvoie None.
"""

from __future__ import annotations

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


def make_backup(keep: int = KEEP) -> Path | None:
    """Copie la base dans DATA_DIR/backups et ne garde que les `keep` plus récentes."""
    if not is_sqlite():
        return None
    d = folder()
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"prospection-{datetime.now():%Y-%m-%d-%H%M%S}.sqlite3"
    _copy(dest)
    for old in sorted(d.glob("prospection-*.sqlite3"))[:-keep]:
        old.unlink()
    return dest


def latest() -> datetime | None:
    """Date de la dernière sauvegarde automatique."""
    files = sorted(folder().glob("prospection-*.sqlite3")) if is_sqlite() else []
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


def snapshot() -> Path | None:
    """Copie à jour de la base dans un fichier temporaire (pour la télécharger)."""
    if not is_sqlite():
        return None
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as f:
        dest = Path(f.name)  # un fichier vide est une base SQLite vide : la copie s'y écrit
    _copy(dest)
    return dest
