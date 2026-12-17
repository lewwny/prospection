# Mettre l'appli en ligne

Une fois en ligne, tu ouvres l'appli depuis ton téléphone, n'importe où, et Claude peut s'y brancher.

| | Depuis le téléphone ? | Prix | Pour qui |
|---|---|---|---|
| **A. Render** | Oui, en 10 minutes | ~7,25 $/mois | Le plus simple, conseillé |
| **B. Petit serveur (VPS)** | Non, il faut un ordinateur | ~4 €/mois | Si tu es à l'aise avec un terminal |

**Netlify ne convient pas** : il héberge des sites statiques et de petites fonctions JavaScript, pas une appli Python avec sa base de données et des chasses qui durent plusieurs minutes. En revanche, si ton nom de domaine est géré chez Netlify, c'est là que tu créeras ton sous-domaine (voir plus bas).

## Option A : Render, tout depuis ton téléphone (conseillé)

1. **Ouvre ce lien sur ton téléphone** : <https://render.com/deploy?repo=https://github.com/lewwny/prospection>
2. **Crée ton compte Render** avec le bouton « GitHub ».
3. Render te montre ce qu'il va créer : l'appli `prospection` (offre Starter, à Francfort) et son disque de 1 Go pour la base de données. Donne un nom au Blueprint (`prospection`), puis remplis les deux cases :
   - `APP_USERNAME` : l'identifiant avec lequel tu te connecteras à l'appli ;
   - `APP_PASSWORD` : un mot de passe long (12 caractères ou plus), différent de tes autres mots de passe.
4. **Valide** (« Deploy Blueprint »). Render demande une carte bancaire : l'offre Starter coûte 7 $/mois, et le disque 0,25 $/mois.
5. **Attends 5 à 10 minutes** : Render construit l'appli. Quand le service passe au vert (« Live »), touche son adresse, du type `https://prospection-xxxx.onrender.com`.
6. **Connecte-toi**, puis ajoute l'appli à ton écran d'accueil (iPhone : bouton Partager de Safari → « Sur l'écran d'accueil » ; Android : menu ⋮ de Chrome → « Ajouter à l'écran d'accueil »). Elle s'ouvre alors en plein écran, comme une vraie appli.

### La base de données
Rien à installer : c'est un fichier sur le disque de 1 Go que Render a créé avec l'appli (de quoi stocker des centaines de milliers de prospects). Il survit aux redémarrages et aux mises à jour.
- L'appli en fait **une copie par jour** (chaque jour où toi ou Claude l'utilisez) sur ce disque, et garde les 14 dernières.
- **Réglages → Données → « Télécharger une sauvegarde de la base »** : une copie complète sur ton téléphone. Fais-le de temps en temps, et range-la dans ton drive.

### Mises à jour
Quand le code change sur GitHub, Render installe la nouvelle version tout seul. S'il ne l'a pas fait, ouvre ton service dans Render → « Manual Deploy » → « Deploy latest commit ».

### Ton propre sous-domaine (facultatif, mais plus pro pour les liens de maquette)
1. Dans Render : ton service → **Settings → Custom Domains** → ajoute par exemple `prospection.tondomaine.fr`. Render t'indique un enregistrement **CNAME** à créer.
2. Là où ton domaine est géré (chez Netlify si ton domaine y est : la page de ton domaine, partie DNS, « Add new record »), crée ce CNAME : nom `prospection`, valeur l'adresse `…onrender.com` que Render t'a donnée.
3. Dans Render : **Environment** → ajoute la variable `ALLOWED_HOSTS` = `prospection.tondomaine.fr`, puis enregistre. Render redémarre l'appli et active le HTTPS tout seul.

### Mémoire
L'appli seule utilise environ 120 Mo. Une chasse « Artisans RGE » en demande environ 250 Mo de plus pendant quelques minutes. Les 512 Mo de l'offre Starter suffisent, et l'appli ne lance jamais deux chasses en même temps.

### Et la version gratuite ?
Render a une offre gratuite, mais **elle s'endort après 15 minutes sans visite** et met environ une minute à se réveiller. Ça vaut pour toi, pour Claude, et surtout pour le prospect qui ouvre le lien de sa maquette : il attendrait une minute devant une page blanche. Elle n'a pas non plus de disque, donc la base doit être ailleurs. Pour un outil qui doit te faire signer des clients, les 7 $ valent le coup. Si tu veux quand même l'essayer :
1. Crée une base PostgreSQL gratuite chez **Neon** (neon.tech, compte avec GitHub, région Francfort) et copie son adresse de connexion (`postgresql://…?sslmode=require`).
2. Dans Render : **New → Web Service** → « Public Git Repository » → `https://github.com/lewwny/prospection` → langage **Docker** → offre **Free**.
3. Variables d'environnement : `SECRET_KEY` (bouton « Generate »), `APP_USERNAME`, `APP_PASSWORD`, et `DATABASE_URL` = l'adresse Neon.
4. Pendant une chasse, garde la page de la chasse ouverte jusqu'au bout : si l'appli s'endort, la chasse s'arrête.

## Option B : un petit serveur à ~4 €/mois (depuis un ordinateur)

C'est le moins cher et le plus robuste : les chasses tournent sans limite de temps, la base est un simple fichier, et tu peux sauvegarder.

1. **Loue un serveur** : Hetzner Cloud « CX22 » (~4 €/mois, Allemagne/Finlande, 4 Go de mémoire) ou un VPS OVHcloud (France). Choisis **Ubuntu 24.04** et note son adresse IP.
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
   Remplis `DOMAIN` et `ALLOWED_HOSTS` (ton sous-domaine), `APP_USERNAME`, `APP_PASSWORD` (long !) et `SECRET_KEY`. Pour la clé secrète, tape `openssl rand -base64 48` et colle le résultat.
5. **Lance** :
   ```bash
   docker compose up -d --build
   ```
   Au bout d'une minute, ouvre `https://prospection.tondomaine.fr` : Caddy a obtenu le certificat HTTPS tout seul.
6. **Sur ton téléphone** : ouvre l'adresse puis « Ajouter à l'écran d'accueil ».

### Mises à jour et sauvegardes
```bash
cd ~/prospection && git pull && docker compose up -d --build        # mettre à jour
docker compose exec -T web python manage.py backup                  # sauvegarder (dans le volume /data/backups)
```
L'appli fait déjà une copie par jour d'utilisation. Pour lancer en plus une nouvelle chasse chaque lundi, tape `crontab -e` et ajoute :
```
30 6 * * 1 cd ~/prospection && docker compose exec -T web python manage.py hunt rge --limit 300
```

## Après la mise en ligne
1. Connecte-toi, puis va dans **Réglages** : ton nom, ton téléphone, ta signature, tes prix, ta commune de départ pour Fidelino, et la date de ton premier mail de prospection.
2. **Chasses** : lance « Artisans RGE sans site » (300 pour commencer), puis « Re-vérifier les sites ». En ligne, l'appli ouvre les pages trouvées pour confirmer.
3. **Claude** : branche le connecteur (voir [CLAUDE-CONNECTEUR.md](CLAUDE-CONNECTEUR.md)). Ça se fait aussi depuis le navigateur du téléphone.
