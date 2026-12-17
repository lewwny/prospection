"""Tests : moteur, appli et connecteur.

Les fichiers que l'appli écrit (sauvegardes de la base…) vont dans un dossier temporaire, effacé à la fin.
"""

import atexit
import shutil
import tempfile
from pathlib import Path

from django.conf import settings

_TMP = Path(tempfile.mkdtemp(prefix="prospection-tests-"))
settings.DATA_DIR = _TMP
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
