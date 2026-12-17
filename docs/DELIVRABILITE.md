# Des mails de prospection qui arrivent en boîte de réception

## « Juste mon Gmail, non ? » Non, et voici pourquoi
- Une adresse @gmail.com qui écrit à des inconnus, c'est exactement ce que les filtres anti-spam surveillent. Google peut aussi **suspendre le compte**, et tu perdrais ta boîte perso.
- Sans nom de domaine à toi, impossible de signer tes mails (SPF, DKIM, DMARC) : tu ne maîtrises pas ta réputation d'expéditeur.
- Et un pro du web qui écrit depuis Gmail, ça fait amateur : tu vends justement une image professionnelle.

## Ce qu'il te faut (≈ 10 €/an + 1 à 7 €/mois)
1. **Un nom de domaine dédié à la prospection**, proche de ta marque. Exemple : si ton site est `monnom.com`, prends `monnom-web.fr`. Si la prospection abîme sa réputation, ton domaine principal (clients, factures) reste intact. Fais rediriger ce domaine vers ton site.
2. **Une boîte mail pro sur ce domaine** : Zoho Mail (offre Mail Lite, ~1 €/mois), Google Workspace (~7 €/mois), ou la messagerie de ton registrar.
3. **Les réglages DNS**, avec les valeurs exactes données par ta messagerie :
   - **SPF** : enregistrement TXT `v=spf1 include:… ~all`
   - **DKIM** : la clé fournie par ta messagerie
   - **DMARC** : enregistrement TXT `_dmarc` = `v=DMARC1; p=none; rua=mailto:ton-adresse@ton-domaine` (tu le durciras plus tard)
4. **Vérifie** : envoie un mail à l'adresse donnée par mail-tester.com et vise au moins 9/10.

## La chauffe : monter le volume petit à petit
- L'appli calcule ton quota du jour : **10 mails par jour la 1re semaine, 15 la 2e, 20 la 3e, puis 30 maximum**. Indique la date de ton premier mail dans Réglages.
- Les deux premières semaines, envoie aussi de vrais mails (amis, clients, fournisseurs) qui te répondent.
- Étale les envois dans la journée. Pour les artisans, du mardi au jeudi, 7 h 30-9 h et 12 h 30-14 h marchent bien.

## Comment écrire (déjà appliqué par les modèles et par Claude)
- Texte brut et court (60 à 110 mots), avec **un vrai fait sur lui** : sa certification RGE, sa ville, l'âge de son entreprise.
- **Pas de lien, pas d'image, pas de pièce jointe** dans le premier mail. La maquette, tu l'envoies quand il répond.
- Une seule question, facile, à la fin.
- Signature : prénom, nom, téléphone, site.
- **Une ligne pour ne plus être contacté** (obligatoire). Si quelqu'un répond « stop », passe sa fiche en « Ne plus contacter ».
- 3 relances maximum (après 3, 7 et 14 jours) : l'appli les programme toute seule.

## Envoyer depuis ton téléphone
Ajoute ta boîte pro dans l'appli Gmail (Paramètres → Ajouter un compte) ou dans l'app Mail. Dans Prospection, « Ouvrir ma messagerie » prépare l'objet et le texte. Vérifie que l'expéditeur est bien ton adresse pro, envoie, puis touche **« C'est envoyé »**.

## Signaux d'alerte
- Plus de 3 % de mails qui reviennent (adresse inexistante) : supprime l'email de ces fiches. L'appli écarte déjà les adresses mal formées.
- Très peu de réponses, ou des prospects qui disent n'avoir rien reçu : fais une pause de 3 jours, puis revois tes textes.
- Google Postmaster Tools (gratuit) te montre la réputation de ton domaine.

Le téléphone reste ton meilleur canal : les mails servent surtout à relancer ceux qui ne décrochent pas.
