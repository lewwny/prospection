# Mettre l'appli en ligne

Une fois en ligne, tu ouvres l'appli depuis ton téléphone, n'importe où, et Claude peut s'y brancher. Deux options.

## Option A : un petit serveur à ~4 €/mois (recommandé)

C'est le moins cher et le plus robuste : les chasses tournent sans limite de temps, la base est un simple fichier, et tu peux sauvegarder.

1. **Loue un serveur** : Hetzner Cloud « CX22 » (~4 €/mois, Allemagne/Finlande) ou un VPS OVHcloud (France). Choisis **Ubuntu 24.04** et note son adresse IP.
2. **Crée un sous-domaine** chez ton registrar (là où tu as acheté ton nom de domaine) : un enregistrement **A** `prospection` → l'adresse IP du serveur. Ton appli sera sur `https://prospection.tondomaine.fr`.
3. **Connecte-toi au serveur** (`ssh root@ADRESSE_IP`) et installe Docker :
   ```bash
   curl -fsSL https://get.docker.com | sh
   ```
4. **Récupère l'appli et configure-la** :
   ```bash
   git clone https://github.com/lewwny/prospection.git && cd prospection
   cp .env.example .env
   nano .env
   ```
   Remplis `DOMAIN`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (avec ton sous-domaine), `APP_USERNAME`, `APP_PASSWORD` (long !) et `SECRET_KEY`. Pour la clé secrète, tape `openssl rand -base64 48` et colle le résultat.
5. **Lance** :
   ```bash
   docker compose up -d --build
   ```
   Au bout d'une minute, ouvre `https://prospection.tondomaine.fr` : Caddy a obtenu le certificat HTTPS tout seul.
6. **Sur ton téléphone** : ouvre l'adresse puis « Ajouter à l'écran d'accueil ». Sur iPhone, c'est le bouton Partager de Safari. L'appli s'ouvre alors en plein écran, comme une vraie appli.

### Mises à jour et sauvegardes
```bash
cd ~/prospection && git pull && docker compose up -d --build        # mettre à jour
docker compose exec -T web python manage.py backup                  # sauvegarder (dans le volume /data/backups)
```
Sauvegarde automatique chaque nuit, et une nouvelle chasse chaque lundi : tape `crontab -e` et ajoute :
```
15 3 * * * cd ~/prospection && docker compose exec -T web python manage.py backup
30 6 * * 1 cd ~/prospection && docker compose exec -T web python manage.py hunt rge --limit 300
```

## Option B : Render, sans serveur à gérer (~7 $/mois)

1. Crée un compte sur render.com et relie ton GitHub.
2. **New → Blueprint**, choisis le dépôt `prospection` : Render lit `render.yaml` (offre Starter avec un disque de 1 Go pour la base).
3. Renseigne `APP_USERNAME` et `APP_PASSWORD` quand Render les demande, puis valide.
4. L'appli est en ligne sur `https://prospection-xxxx.onrender.com`. Pour ton propre sous-domaine : Settings → Custom Domains, puis ajoute-le dans la variable `ALLOWED_HOSTS`.

L'offre gratuite de Render ne convient pas : le serveur s'endort, et la base serait effacée à chaque redémarrage.

**Mémoire** : l'appli seule utilise environ 120 Mo. Une chasse « Artisans RGE » en demande environ 250 Mo de plus pendant quelques minutes. Les 512 Mo de l'offre Starter suffisent donc, et l'appli ne lance jamais deux chasses en même temps. Le serveur de l'option A (4 Go) est large.

## Après la mise en ligne
1. Connecte-toi, puis va dans **Réglages** : ton nom, ton téléphone, ta signature, tes prix, ta commune de départ pour Fidelino, et la date de ton premier mail de prospection.
2. **Chasses** : lance « Artisans RGE sans site » (300 pour commencer), puis « Re-vérifier les sites ». En ligne, l'appli ouvre les pages trouvées pour confirmer.
3. **Claude** : branche le connecteur (voir [CLAUDE-CONNECTEUR.md](CLAUDE-CONNECTEUR.md)).
