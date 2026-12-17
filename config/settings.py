"""Réglages Django de Prospection.

Tout se règle par variables d'environnement (voir .env.example) : rien de personnel ni de secret
dans le code, le dépôt peut rester public.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def env_bool(name: str, default: bool = False) -> bool:
    v = env(name)
    return default if not v else v.lower() in {"1", "true", "yes", "oui", "on"}


def env_list(name: str, default: str = "") -> list[str]:
    return [x.strip() for x in env(name, default).split(",") if x.strip()]


DEBUG = env_bool("DEBUG", False)
SECRET_KEY = env("SECRET_KEY") or ("dev-only-not-secret" if DEBUG else "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY manquant : définis la variable d'environnement SECRET_KEY (voir .env.example).")

ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")
if env("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(env("RENDER_EXTERNAL_HOSTNAME"))
# Chaque domaine autorisé est aussi une origine de confiance en HTTPS : une seule variable à remplir
CSRF_TRUSTED_ORIGINS += [f"https://{h}" for h in ALLOWED_HOSTS
                         if h not in ("localhost", "127.0.0.1", "[::1]") and not h.startswith((".", "*"))
                         and f"https://{h}" not in CSRF_TRUSTED_ORIGINS]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "crm",
]

MIDDLEWARE = [
    "crm.middleware.HealthCheck",  # en premier : les sondes de l'hébergeur passent par une adresse interne
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "crm.context_processors.app",
            ],
        },
    },
]


# ------------------------------------------------------------------ Base de données
# SQLite par défaut (un simple fichier, parfait pour un utilisateur) ; PostgreSQL si DATABASE_URL le dit.
DATA_DIR = Path(env("DATA_DIR", str(BASE_DIR / "var")))


def _database(url: str) -> dict:
    if not url:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        url = f"sqlite:///{DATA_DIR / 'prospection.sqlite3'}"
    u = urlparse(url)
    if u.scheme == "sqlite":
        # sqlite:////chemin/absolu  ou  sqlite:///chemin/relatif (au dossier du projet)
        raw = url[len("sqlite://"):]
        path = unquote(raw[1:] if raw.startswith("/") else raw)
        if not Path(path).is_absolute():
            path = str(BASE_DIR / path)
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": path,
            "OPTIONS": {
                # Écritures sûres pendant qu'une chasse tourne en parallèle
                "transaction_mode": "IMMEDIATE",
                "timeout": 30,
                "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;",
            },
        }
    if u.scheme in {"postgres", "postgresql"}:
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote(u.path.lstrip("/")),
            "USER": unquote(u.username or ""),
            "PASSWORD": unquote(u.password or ""),
            "HOST": u.hostname or "",
            "PORT": str(u.port or ""),
            # Connexions courtes par défaut : une base gratuite (Neon) se met en veille quand personne ne s'en sert
            "CONN_MAX_AGE": int(env("DB_CONN_MAX_AGE", "0") or 0),
            "CONN_HEALTH_CHECKS": True,
            # Compatible avec les « poolers » (PgBouncer de Neon, Supabase…) : pas de curseurs côté serveur
            "DISABLE_SERVER_SIDE_CURSORS": True,
            # Neon, Supabase… donnent ?sslmode=require dans l'adresse : on le respecte
            "OPTIONS": {"sslmode": parse_qs(u.query).get("sslmode", [env("PGSSLMODE", "prefer")])[0]},
        }
    raise RuntimeError(f"DATABASE_URL non pris en charge : {u.scheme}")


DATABASES = {"default": _database(env("DATABASE_URL"))}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "today"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = env("TZ", "Europe/Paris")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"
        if not DEBUG else "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}

# ------------------------------------------------------------------ Sécurité en production
SESSION_COOKIE_AGE = 60 * 60 * 24 * 60  # 60 jours : on reste connecté sur son téléphone
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
X_FRAME_OPTIONS = "SAMEORIGIN"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("SECURE_COOKIES", True)
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
    SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0") or 0)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
}

# ------------------------------------------------------------------ Prospection
# Dossier des fichiers de travail du moteur (cache des API publiques)
os.environ.setdefault("PROSPECTION_OUT", str(DATA_DIR / "engine"))
# Premier compte créé automatiquement au démarrage s'il n'existe aucun utilisateur
APP_USERNAME = env("APP_USERNAME")
APP_PASSWORD = env("APP_PASSWORD")
# Jeton de secours pour le connecteur Claude (sinon généré et stocké en base)
MCP_TOKEN = env("MCP_TOKEN")
