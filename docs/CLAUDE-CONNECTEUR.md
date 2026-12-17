# Brancher Claude sur l'appli

Claude sert d'intelligence artificielle à l'appli **avec ton abonnement Claude**, sans clé API ni frais en plus. Il passe par un « connecteur » (protocole MCP) : une adresse secrète de ton appli que tu ajoutes une fois dans Claude.

## Pré-requis
- L'appli doit être **en ligne en HTTPS** (voir [DEPLOIEMENT.md](DEPLOIEMENT.md)) : ce sont les serveurs de Claude qui l'appellent.
- Selon ta formule Claude, l'ajout de connecteurs personnalisés peut demander un abonnement payant.

## Installation (2 minutes, une seule fois)
1. Dans l'appli, onglet **Claude**, bouton **Copier l'adresse du connecteur**.
2. Sur **claude.ai**, depuis un ordinateur ou le navigateur du téléphone : **Paramètres → Connecteurs → Ajouter un connecteur personnalisé**.
3. Nom : `Prospection`, adresse : colle-la, puis **Ajouter**. Aucune connexion OAuth n'est nécessaire : le secret est dans l'adresse.
4. Dans une conversation, ouvre le menu des outils et active **Prospection**. Le connecteur est ensuite disponible aussi dans l'appli Claude de ton téléphone.
5. Test : « Lis mes consignes Prospection ».

**Cette adresse, c'est la clé de ta base : ne la partage pas.** Si elle a fuité : onglet Claude → « Créer une nouvelle adresse », puis remplace-la dans Claude.

## Ce que Claude peut faire

| Outil | À quoi il sert |
|---|---|
| `get_playbook` | ton offre, ta signature et les règles d'écriture anti-spam |
| `get_today` | relances du jour, meilleurs prospects à appeler, mails du jour (quota) |
| `search_prospects`, `get_prospect` | chercher dans la base, lire une fiche complète avec le brief de maquette |
| `update_prospect` | corriger une fiche après vérification web (site, Facebook, contacts, avis) |
| `save_draft` | enregistrer un mail, une relance, un SMS ou un script d'appel, prêt à envoyer depuis l'appli |
| `save_mockup` | enregistrer une maquette de site, avec un lien privé à envoyer au prospect |
| `list_requests`, `complete_request` | traiter les demandes faites depuis l'appli (« Demander à Claude ») |
| `add_prospects` | ajouter des prospects trouvés sur le web (doublons refusés d'office) |
| `start_hunt`, `get_hunt` | lancer une chasse et la suivre |
| `log_activity`, `stop_prospect` | noter une action, ou passer un prospect en « ne plus contacter » |

## Phrases utiles
- « Traite mes demandes Prospection. »
- « Prépare mes mails du jour dans Prospection. »
- « Vérifie sur le web les 20 meilleurs prospects de Prospection pas encore vérifiés : ont-ils vraiment aucun site ? »
- « Crée la maquette du site de [nom du prospect]. »
- « Trouve 20 couvreurs sans site internet autour de Nantes et ajoute-les à Prospection. »
- « Prépare mes appels de demain : pour chacun, l'accroche et les objections probables. »
- « Analyse mon suivi Prospection : qu'est-ce qui marche, que dois-je changer ? »

## Sans connecteur
Chaque fiche a des boutons **Copier le prompt** (mail, maquette) : colle-le dans Claude, puis recopie le résultat dans l'appli. Pour une maquette, colle le HTML dans la page Maquette.
