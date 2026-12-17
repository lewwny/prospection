# Prospection

Ton outil de prospection, sur ton téléphone. Il trouve des prospects de qualité, les garde dans une vraie base de données (zéro doublon), et t'accompagne jusqu'à la signature.

- **Sites web** : artisans du bâtiment certifiés RGE et praticiens ou coachs récemment installés, partout en France, **sans site internet**. Tu les contactes à distance (appel, mail, SMS).
- **Fidelino** : commerces, restos, coiffeurs, instituts… autour de chez toi, pour tes tournées en boutique.

L'IA, c'est **Claude avec ton abonnement**, sans clé API. Grâce au connecteur, il écrit tes mails, prépare tes appels, crée les maquettes de sites, vérifie les prospects sur le web et en trouve de nouveaux.

## Ce que fait l'appli

| | |
|---|---|
| **Chasses** | Elle fouille les registres officiels : annuaire RGE de l'ADEME, base SIRENE de l'INSEE, annuaire des entreprises, OpenStreetMap. Elle écarte les entreprises fermées, trop grosses, en réseau ou opposées à la prospection. Elle cherche aussi les sites non déclarés. Chaque prospect reçoit une note sur 100 et la liste de ses points forts. |
| **Aucun doublon** | Un même SIRET, téléphone ou email ne peut exister qu'une fois : la base de données le refuse. Une même entreprise au même code postal est aussi détectée. Une liste « ne plus contacter » empêche le retour des entreprises qui ont dit stop. |
| **Aujourd'hui** | Tes relances du jour, les meilleurs prospects à appeler, et les mails du jour avec un quota anti-spam qui monte progressivement. Pour Fidelino : ta tournée, avec l'itinéraire Google Maps. |
| **Fiche prospect** | Appel en un geste : au retour dans l'appli, elle te demande comment ça s'est passé. Tu y trouves aussi la vérification « a-t-il vraiment pas de site ? », le script d'appel, les mails (1er mail + 3 relances) et le SMS. Plus la maquette à lui envoyer, ses coordonnées vérifiées et l'historique. |
| **Maquettes** | Claude crée la maquette de son futur site à partir de ses vraies infos. Tu lui envoies un lien privé (SMS, WhatsApp, mail), et l'appli te prévient quand il l'ouvre : c'est le moment d'appeler. |
| **Suivi** | Entonnoir de vente, chiffre d'affaires mensuel récurrent, export CSV. |

## Démarrer sur ton ordinateur

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export DEBUG=1
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Puis ouvre http://127.0.0.1:8000, onglet **Chasses** : lance « Artisans RGE sans site ».

En ligne de commande : `python manage.py hunt rge --limit 300` (aussi `sirene --depts 75,92`, `local`), `python manage.py check_sites`, `python manage.py backup`.

## Mettre en ligne (accès partout, et connecteur Claude)

Voir **[docs/DEPLOIEMENT.md](docs/DEPLOIEMENT.md)**. En bref : Render + une base Neon, gratuit et tout depuis ton téléphone ([lien de mise en ligne](https://render.com/deploy?repo=https://github.com/lewwny/prospection)), ou un petit serveur à ~4 €/mois avec `docker compose up -d`.

## Le reste de la doc

- [docs/CLAUDE-CONNECTEUR.md](docs/CLAUDE-CONNECTEUR.md) : brancher Claude sur l'appli, et quoi lui demander
- [docs/DELIVRABILITE.md](docs/DELIVRABILITE.md) : envoyer des mails de prospection qui ne finissent pas en spam (et pourquoi pas depuis ton Gmail perso)
- [docs/OFFRE.md](docs/OFFRE.md) : prix, offre de lancement, objectifs
- [docs/RGPD.md](docs/RGPD.md) : ce que dit la loi sur la prospection B2B, et comment l'appli la respecte

## Données

Sources publiques et ouvertes : base SIRENE (INSEE, via l'API Recherche d'entreprises de data.gouv.fr), annuaire des professionnels RGE (ADEME), découpage communal (geo.api.gouv.fr), OpenStreetMap (© contributeurs OpenStreetMap, licence ODbL).

**Ce dépôt est public : aucune donnée de prospect et aucune info personnelle ne doivent y être ajoutées.** La base (`var/`, `/data`) et les fichiers du moteur (`out/`) sont exclus par `.gitignore`. Ton profil et tes prix se règlent dans l'appli (Réglages).

## Tests

```bash
DEBUG=1 python manage.py test tests
```
