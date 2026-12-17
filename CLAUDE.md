# CLAUDE.md

Outil de prospection d'un développeur web freelance : sites vitrines (campagne `site`, toute la France, à distance) et carte de fidélité Fidelino (campagne `fid`, démarchage terrain autour de chez lui). Interface en français, pensée pour le téléphone.

## Règles absolues
- **Dépôt public** : ne jamais committer de données de prospects (`out/`, `var/`, `*.sqlite3`, `*.csv`) ni d'infos personnelles sur l'utilisateur (nom, email, téléphone, commune). Son profil vit dans la base (`AppSettings`) ou dans des variables d'environnement.
- Respecter l'opposition à la prospection de SIRENE et la liste « ne plus contacter » (`BlacklistEntry`).
- Ne jamais inventer de faits sur un prospect dans les textes (mails, maquettes) : `crm/writing.py` n'utilise que les données vérifiées.
- Pas d'identifiant de modèle d'IA dans le code ni dans les commits.

## Architecture
- `engine/` : moteur de chasse, **bibliothèque standard uniquement** (urllib). Sources : `sources/rge.py` (ADEME), `sources/sirene.py` (API Recherche d'entreprises), `sources/osm.py`. `hunts.py` orchestre (`sites_rge`, `sites_sirene`, `sites_osm`, `local`), `score.py` note les prospects, `websites.py` cherche les sites non déclarés, `http.py` gère le cache disque (dossier `PROSPECTION_OUT`).
- `crm/` : appli Django 5.2. `models.py` (contraintes d'unicité siret / phone_e164 / email = anti-doublons), `services.py` (import sans doublon, suivi des appels et mails, quota anti-spam), `hunting.py` (chasses en sous-processus `manage.py run_hunt`), `writing.py` (modèles de textes et prompts), `mcp.py` (connecteur Claude, MCP en HTTP sans état), `backups.py` (copie quotidienne de la base SQLite par `VACUUM INTO`, téléchargement depuis les Réglages), `middleware.py` (`/healthz` répond avant ALLOWED_HOSTS, pour les sondes des hébergeurs), `views.py` + `templates/crm/` (htmx 2, pas de framework JS).
- `config/settings.py` : tout par variables d'environnement (voir `.env.example`). SQLite par défaut dans `DATA_DIR`, PostgreSQL via `DATABASE_URL` (le `sslmode` de l'adresse est respecté). Chaque hôte d'`ALLOWED_HOSTS` devient une origine CSRF de confiance en HTTPS.
- Mise en ligne : `render.yaml` (Render offre gratuite, sans disque : base PostgreSQL chez Neon via `DATABASE_URL` ; lien en un clic dans le README) ou `docker-compose.yml` + `Caddyfile` (VPS, SQLite dans un volume). Sur Render gratuit, une chasse maintient l'appli éveillée (`hunting._keep_awake`) et une bannière prévient si la base SQLite est temporaire. Guide : `docs/DEPLOIEMENT.md`.
- Les tests doivent passer sur SQLite **et** PostgreSQL (`DATABASE_URL=postgresql://… python manage.py test tests`).

## Commandes
```bash
source .venv/bin/activate && export DEBUG=1
python manage.py test tests                     # tous les tests (moteur + appli + connecteur)
python manage.py runserver
python manage.py hunt rge --limit 300           # chasse synchrone ; aussi sirene --depts 75, local, osm
python manage.py check_sites                    # cherche les sites non déclarés des prospects en base
python manage.py import_batch fichier.json      # importe un lot produit par « python -m engine »
python manage.py backup                         # copie de la base SQLite dans DATA_DIR/backups
```
Variables utiles : `PROSPECTION_OUT` (cache du moteur ; réutiliser `out/` en local évite de tout retélécharger), `PROSPECTION_HTTP_VERIFY=0` quand le réseau bloque les sites des prospects, `HUNT_SYNC=1` pour lancer les chasses sans sous-processus.

## Conventions
- Textes de l'interface en français, tutoiement pour l'utilisateur, vouvoiement dans les messages aux prospects.
- Toute nouvelle donnée de prospect passe par `services.upsert_record` (dédoublonnage + liste noire).
- Après une modification qui change les faits d'un prospect : `services.rescore(p)`.
- Un nouvel outil pour Claude : l'ajouter à `TOOLS` et `HANDLERS` dans `crm/mcp.py`, avec un test dans `tests/test_app.py`.
