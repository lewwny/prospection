# Prospection et loi : l'essentiel

Résumé des règles de la CNIL pour la prospection entre professionnels (B2B). Ce n'est pas un avis juridique : en cas de doute, va sur cnil.fr.

## Mails
- Tu peux écrire **sans consentement préalable** à un professionnel si ton message concerne **son activité** (un site pour son entreprise, c'est le cas).
- Deux obligations : **dire qui tu es** et **offrir un moyen simple de refuser**. La ligne de désinscription est ajoutée automatiquement à tous les mails.
- Un refus doit être respecté immédiatement : bouton **« Ne plus contacter »**.

## Téléphone et SMS
- Appeler une entreprise sur son numéro professionnel, au sujet de son activité, relève de la prospection B2B. Les règles renforcées (Bloctel, consentement) protègent les consommateurs. Présente-toi clairement et respecte un refus.
- SMS : comme le mail, ton identité et un moyen de refuser (« STOP »).

## Les données dans l'appli
- **Sources publiques et ouvertes** : SIRENE (INSEE), annuaire RGE (ADEME), annuaire des entreprises (data.gouv.fr), OpenStreetMap.
- Les entreprises qui ont demandé à ne pas être prospectées (opposition dans SIRENE) sont **exclues d'office**.
- **Données minimales** : nom de l'entreprise, métier, dirigeant, coordonnées professionnelles, ville. Rien d'autre.
- **Durée** : la CNIL recommande de supprimer un prospect 3 ans après le dernier contact. Commande : `python manage.py purge_old --years 3` (ta liste « ne plus contacter » est conservée : elle sert justement à respecter les refus).
- **Hébergement en Europe** : Hetzner (Allemagne, Finlande), OVHcloud (France), Render (Francfort).
- **Registre des traitements** : note une ligne « Prospection commerciale B2B » avec la finalité, les données, les sources et la durée de conservation.

## Maquettes
Le lien de maquette est privé (non référencé par les moteurs de recherche) et porte la mention « proposition non contractuelle ». Elle n'utilise que des informations publiques et vraies sur le prospect : pas de faux avis, pas de faux chiffres.
