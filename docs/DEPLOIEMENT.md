# Mettre l'appli en ligne

Une fois en ligne, tu ouvres l'appli depuis ton téléphone, n'importe où, et Claude peut s'y brancher.

| | Depuis le téléphone ? | Prix | Pour qui |
|---|---|---|---|
| **A. Render + Neon** | Oui, en 15 minutes | Gratuit (7 $/mois si tu veux plus rapide) | Le plus simple, conseillé |
| **B. Petit serveur (VPS)** | Non, il faut un ordinateur | ~4 €/mois | Si tu es à l'aise avec un terminal |

**Netlify ne convient pas** : il héberge des sites statiques et de petites fonctions JavaScript, pas une appli Python avec sa base de données et des chasses qui durent plusieurs minutes. En revanche, si ton nom de domaine est géré chez Netlify, c'est là que tu créeras ton sous-domaine (voir plus bas).

## Option A : Render + Neon, gratuit, tout depuis ton téléphone

Deux comptes gratuits : **Neon** garde ta base de données, **Render** fait tourner l'appli.

### Si tu as déjà créé l'appli en payant (offre Starter avec un disque)
Supprime-la d'abord, sinon elle continue d'être facturée. Elle était vide, tu ne perds rien.
1. Dans Render, menu **Blueprints** → `prospection` → **Settings** → supprime le Blueprint.
2. Dans le **Dashboard**, si le service `prospection` est encore là : ouvre-le → **Settings** → tout en bas, **Delete Web Service** (son disque est supprimé avec lui).

Tu ne paieras que les heures où il a tourné : quelques centimes au plus. Ta carte peut rester enregistrée, l'offre gratuite ne débite rien.

### 1. La base de données : Neon (3 minutes)
1. Va sur **neon.tech** → « Sign up » → « Continue with GitHub ».
2. Crée un projet : nom `prospection`, région **AWS Europe Central 1 (Frankfurt)**, la plus proche des serveurs Render.
3. Touche **Connect** et copie l'adresse de connexion : elle commence par `postgresql://` et se termine par `?sslmode=require…`. C'est la clé de ta base : ne la partage avec personne.

### 2. L'appli : Render (10 minutes)
1. **Ouvre ce lien sur ton téléphone** : <https://render.com/deploy?repo=https://github.com/lewwny/prospection>
2. Connecte-toi à Render avec le bouton « GitHub ».
3. Render te montre ce qu'il va créer : l'appli `prospection`, offre **Free**, à Francfort. Donne un nom au Blueprint (`prospection`), puis remplis les trois cases :
   - `DATABASE_URL` : l'adresse Neon que tu viens de copier ;
   - `APP_USERNAME` : l'identifiant avec lequel tu te connecteras à l'appli ;
   - `APP_PASSWORD` : un mot de passe long (12 caractères ou plus), différent de tes autres mots de passe.
4. **Valide** (« Deploy Blueprint »).
5. **Attends 5 à 10 minutes** que le service passe au vert (« Live »). Touche alors son adresse, du type `https://prospection-xxxx.onrender.com`.
6. **Connecte-toi**, puis ajoute l'appli à ton écran d'accueil :
   - iPhone : bouton Partager de Safari → « Sur l'écran d'accueil » ;
   - Android : menu ⋮ de Chrome → « Ajouter à l'écran d'accueil ».

   Elle s'ouvre alors en plein écran, comme une vraie appli.

### Ce qu'il faut savoir sur l'offre gratuite
- **Elle s'endort après 15 minutes sans visite** et met environ une minute à se réveiller. Astuce : ouvre l'appli juste avant d'envoyer un lien de maquette à un prospect. Elle reste alors éveillée au moins 15 minutes, et il voit sa maquette tout de suite.
- **Pendant une chasse, l'appli se tient éveillée toute seule** jusqu'à la fin.
- **Les chasses sont plus lentes** qu'en payant : l'offre gratuite a peu de puissance.
- **Neon gratuit** : 1 Go de base, de quoi stocker des dizaines de milliers de prospects. La base se met en veille quand personne ne s'en sert et se réveille en une seconde.
- **Render gratuit** : 750 heures par mois, assez pour une appli allumée tout le mois.
- Si l'appli affiche « ta base de données est temporaire », c'est que `DATABASE_URL` manque. Ajoute-la dans Render → ton service → **Environment**, sinon tes données seront effacées au prochain redémarrage.

### Passer en payant plus tard (jamais endormi, chasses rapides)
Render → ton service → **Settings → Instance Type → Starter** (7 $/mois). La base reste chez Neon : rien à déplacer.

### Sauvegardes
**Réglages → Données → « Télécharger une sauvegarde de la base »** : un fichier avec toutes tes données (prospects, suivi, maquettes, réglages). Fais-le de temps en temps et range-le dans ton drive. Pour le recharger dans une base neuve : `python manage.py loaddata fichier.json`.

### Mises à jour
Quand le code change sur GitHub, Render installe la nouvelle version tout seul. S'il ne l'a pas fait, ouvre ton service dans Render → « Manual Deploy » → « Deploy latest commit ».

### Ton propre sous-domaine (facultatif, mais plus pro pour les liens de maquette)
1. Dans Render : ton service → **Settings → Custom Domains** → ajoute par exemple `prospection.tondomaine.fr`. Render t'indique un enregistrement **CNAME** à créer.
2. Là où ton domaine est géré, crée ce CNAME : nom `prospection`, valeur l'adresse `…onrender.com` que Render t'a donnée. Chez Netlify, c'est sur la page de ton domaine, partie DNS, « Add new record ».
3. Dans Render : **Environment** → ajoute la variable `ALLOWED_HOSTS` = `prospection.tondomaine.fr`, puis enregistre. Render redémarre l'appli et active le HTTPS tout seul.

### Mémoire
L'appli seule utilise environ 120 Mo. Une chasse « Artisans RGE » en demande environ 250 Mo de plus pendant quelques minutes. Les 512 Mo de Render (gratuit ou Starter) suffisent, et l'appli ne lance jamais deux chasses en même temps.

## Option B : un petit serveur à ~4 €/mois (depuis un ordinateur)

C'est robuste : les chasses tournent sans limite de temps, la base est un simple fichier, et tu peux sauvegarder.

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
