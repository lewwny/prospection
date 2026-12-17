"""Tous les textes : mails, SMS, scripts d'appel et de visite, brief et prompt de maquette.

Deux usages :
- des MODÈLES prêts à l'emploi, personnalisés avec les vrais faits du prospect (marchent sans IA) ;
- des PROMPTS complets à donner à Claude (connecteur ou copier-coller), avec les règles anti-spam
  et l'interdiction d'inventer quoi que ce soit.
"""

from __future__ import annotations

from datetime import date

from engine.score import month_label

from .france import dept_name
from .models import Prospect

# Spécialités RGE -> services lisibles par un particulier
SERVICE_LABELS = {
    "Pompe à chaleur : chauffage": "Installation de pompes à chaleur",
    "Chaudière condensation ou micro-cogénération gaz ou fioul": "Chaudières à condensation",
    "Chauffe-Eau Thermodynamique": "Chauffe-eau thermodynamiques",
    "Chaudière bois": "Chaudières bois et granulés",
    "Poêle ou insert bois": "Poêles et inserts à bois ou granulés",
    "Chauffage et/ou eau chaude solaire": "Chauffage et eau chaude solaires",
    "Radiateurs électriques, dont régulation.": "Radiateurs électriques et régulation",
    "Panneaux solaires photovoltaïques": "Panneaux solaires photovoltaïques",
    "Ventilation mécanique": "Ventilation (VMC)",
    "Fenêtres, volets, portes donnant sur l'extérieur": "Fenêtres, volets et portes",
    "Fenêtres de toit": "Fenêtres de toit",
    "Isolation des toitures terrasses ou des toitures par l'extérieur": "Isolation de toiture par l'extérieur",
    "Isolation des murs par l'extérieur": "Isolation des murs par l'extérieur",
    "Isolation par l'intérieur des murs ou rampants de toitures  ou plafonds": "Isolation des murs et rampants",
    "Isolation des combles perdus": "Isolation des combles",
    "Isolation des planchers bas": "Isolation des planchers",
    "Projet complet de rénovation": "Rénovation énergétique complète",
    "Architecte": "Maîtrise d'œuvre",
    "Audit énergétique Maison individuelle": "Audit énergétique",
    "Audit énergétique Logement collectif": "Audit énergétique",
}

# Couleurs suggérées pour la maquette, par métier
PALETTES = {
    "plombier": "bleu profond et orange vif (eau et chaleur)",
    "electricien": "anthracite et jaune électrique",
    "couvreur": "gris ardoise et terre cuite",
    "menuisier": "bois clair et vert sapin",
    "macon": "pierre, sable et anthracite",
    "peintre": "blanc lumineux et une couleur franche",
    "carreleur": "gris béton et bleu",
    "isolation": "vert et bleu nuit",
    "renovation": "anthracite et orange",
    "paysagiste": "vert feuillage et beige",
    "therapeute": "tons doux : sauge, sable, blanc cassé",
    "reeducation": "bleu clair et blanc",
    "coach": "noir et une couleur énergique",
    "salle-sport": "noir et une couleur énergique",
}


def services(p: Prospect) -> list[str]:
    out = []
    for d in p.rge or []:
        s = SERVICE_LABELS.get(d, d)
        if s not in out:
            out.append(s)
    return out


def zone(p: Prospect) -> str:
    d = dept_name(p.dept)
    if p.city and d:
        return f"{p.city} et alentours ({d})"
    return p.city or d


def years_active(p: Prospect) -> int | None:
    if not p.created_on:
        return None
    t = date.today()
    return t.year - p.created_on.year - ((t.month, t.day) < (p.created_on.month, p.created_on.day))


def trade(p: Prospect) -> str:
    """'Électricien' -> 'électricien' (pour une phrase)."""
    j = (p.job or "artisan").split("/")[0].strip()
    return j[:1].lower() + j[1:] if j[:2] != j[:2].upper() else j


def hello(p: Prospect) -> str:
    return f"Bonjour {p.boss}," if p.boss else "Bonjour,"


def signature(cfg: dict) -> str:
    m = cfg["mail"]
    if (m.get("sig") or "").strip():
        return m["sig"].strip()
    me = cfg["me"]
    lines = [me.get("name"), me.get("brand"), me.get("phone"), me.get("site")]
    return "\n".join(x for x in lines if x) or "(ta signature : nom, téléphone, site)"


def offer_line(cfg: dict) -> str:
    o = cfg["offer"]
    price, launch, mrr = o.get("price"), o.get("launch"), o.get("mrr")
    if launch and price and float(launch) < float(price):
        first = f"{_eur(launch)} au lieu de {_eur(price)} pour mes premiers clients"
    else:
        first = _eur(price)
    return f"{first}, puis {_eur(mrr)} par mois"


def _eur(v) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v or "")
    return f"{int(f)} €" if f == int(f) else f"{f:.2f} €".replace(".", ",")


# ------------------------------------------------------------------ faits vérifiés


def facts(p: Prospect, cfg: dict | None = None, private: bool = True) -> list[str]:
    """Faits VRAIS sur le prospect (tirés des registres officiels), à utiliser dans les textes."""
    L = [f"Entreprise : {p.name}" + (f" (raison sociale : {p.legal_name})" if p.legal_name else "")]
    if p.job:
        L.append(f"Métier : {p.job}")
    if p.city:
        L.append(f"Ville : {p.city} ({p.postcode})" + (f", {dept_name(p.dept)}" if dept_name(p.dept) else ""))
    if p.boss:
        L.append(f"Dirigeant : {p.boss}" + (f" ({p.boss_role})" if p.boss_role else ""))
    if p.created_on:
        y = years_active(p)
        L.append(f"Entreprise créée en {month_label(p.created_on.isoformat())}"
                 + (f" ({y} an{'s' if y and y > 1 else ''} d'activité)" if y else " (moins d'un an)"))
    if p.staff:
        L.append(f"Effectif : {p.staff}")
    x = p.extra or {}
    if p.rge:
        orgs = ", ".join(x.get("org") or [])
        L.append("Certifié RGE" + (f" ({orgs})" if orgs else "") + " pour : " + ", ".join(services(p)))
        if x.get("rgeSince"):
            L.append(f"Certification RGE depuis {month_label(x['rgeSince'])}")
    L.append(f"Présence web : {p.web_label}" + (f" ({p.website})" if p.website else ""))
    if p.rating:
        L.append(f"Note Google : {p.rating}")
    if p.hours:
        L.append(f"Horaires : {p.hours}")
    if private and p.notes:
        L.append(f"Mes notes : {p.notes}")
    return L


# ------------------------------------------------------------------ mails (campagne sites)


def _opening(p: Prospect) -> str:
    sv = services(p)
    x = p.extra or {}
    orgs = x.get("org") or []
    if p.rge and sv:
        org = f" {orgs[0]}" if len(orgs) == 1 else ""
        return (f"J'ai vu que votre entreprise est certifiée RGE{org} ({sv[0].lower()}), "
                f"mais je n'ai trouvé aucun site internet à son nom.")
    y = years_active(p)
    if p.created_on and y is not None and y < 2:
        return (f"J'ai vu que vous avez lancé {p.name} en {month_label(p.created_on.isoformat())}, félicitations. "
                f"En revanche, je n'ai trouvé aucun site internet à votre nom.")
    return f"En cherchant un {trade(p)} à {p.city or 'côté de chez vous'}, j'ai trouvé {p.name}, mais aucun site internet."


def mail_template(p: Prospect, step: int, cfg: dict) -> tuple[str, str]:
    """Modèle de mail personnalisé (sans IA). Étapes : 0 = 1er mail, 1 et 2 = relances, 3 = dernier."""
    if p.camp == "fid":
        return fid_mail_template(p, cfg)
    sig, optout = signature(cfg), cfg["mail"].get("optout", "")
    first_subject = p.mail_subject or f"{p.name} sur Google"
    if step == 0:
        subject = f"{p.name} sur Google"
        body = f"""{hello(p)}

{_opening(p)}

Aujourd'hui, avant d'appeler un {trade(p)}, la plupart des particuliers comparent deux ou trois entreprises sur Google. Sans site, ce sont souvent vos concurrents qui reçoivent ces appels.

Je crée des sites simples pour les artisans : une page claire avec vos services, votre zone d'intervention et un bouton pour vous appeler. Je m'occupe de tout.

Voulez-vous que je vous envoie une maquette de votre page, sans engagement ?

{sig}

{optout}"""
    elif step == 1:
        subject = f"Re: {first_subject}"
        sv = services(p)
        what = f"vos spécialités ({', '.join(s.lower() for s in sv[:3])})" if sv else "vos services"
        body = f"""{hello(p)}

Je reviens vers vous au sujet de mon précédent message.

J'ai commencé à imaginer la page de {p.name} : {what}, votre zone ({zone(p)}) et votre numéro bien visible pour les clients qui cherchent depuis leur téléphone.

Je vous l'envoie ?

{sig}

{optout}"""
    elif step == 2:
        subject = f"Re: {first_subject}"
        body = f"""{hello(p)}

Une précision qui compte souvent : le site est à {offer_line(cfg)}, avec l'hébergement, le nom de domaine et les modifications compris. Un seul chantier en plus dans l'année le rembourse largement.

Est-ce un sujet pour vous en ce moment ?

{sig}

{optout}"""
    else:
        subject = f"Re: {first_subject}"
        body = f"""{hello(p)}

Je ne veux pas vous encombrer : c'est mon dernier message à ce sujet.

Si un jour vous voulez une page pour être trouvé sur Google, il suffit de répondre à ce mail, même dans six mois.

Bonne continuation à {p.name},

{sig}

{optout}"""
    return subject, body


def fid_mail_template(p: Prospect, cfg: dict) -> tuple[str, str]:
    f = cfg["fid"]
    link = f"\n{f['site']}\n" if f.get("site") else ""
    subject = f"Votre carte de fidélité {p.name}"
    body = f"""{hello(p)}

Merci pour votre accueil. Comme promis, voici de quoi essayer {f.get('name') or 'la carte de fidélité'} pendant {f.get('trial') or 14} jours, sans engagement :
{link}
La mise en place prend 5 minutes : vos clients ajoutent la carte dans leur téléphone en scannant un QR code, et vous tamponnez avec la caméra de votre téléphone. Je peux repasser vous aider à imprimer l'affiche.

Bonne journée,

{signature(cfg)}"""
    return subject, body


def sms_template(p: Prospect, cfg: dict) -> str:
    me = cfg["me"]
    who = me.get("name") or "votre interlocuteur"
    if p.camp == "fid":
        f = cfg["fid"]
        return (f"Bonjour {p.first_name or ''}, {who} ({f.get('name') or 'carte de fidélité'}), suite à mon passage "
                f"dans votre boutique : vous pouvez tester {f.get('trial') or 14} jours sans engagement ici : "
                f"{f.get('site') or '(lien)'}. Bonne journée !").replace("  ", " ")
    brand = f" ({me['brand']})" if me.get("brand") else ""
    return (f"Bonjour {p.first_name or ''}, {who}{brand}, créateur de sites pour les artisans. "
            f"J'ai préparé une idée de page internet pour {p.name}. Je vous l'envoie ? "
            f"Répondez STOP pour ne plus être contacté.").replace("  ", " ")


# ------------------------------------------------------------------ scripts


def call_script(p: Prospect, cfg: dict) -> list[tuple[str, str]]:
    me = cfg["me"]
    who = me.get("name") or "[ton prénom]"
    where = f" à {me['city']}" if me.get("city") else ""
    sv = services(p)
    proof = f"vous êtes certifié RGE ({sv[0].lower()})" if sv else f"vous êtes {trade(p)} à {p.city}"
    ask = f"{p.boss}" if p.boss else "le gérant"
    return [
        ("Accroche", f"« Bonjour, je suis bien avec {ask} ? … {who}, je crée des sites internet pour les artisans{where}. "
                     f"Je vous dérange deux minutes ? »"),
        ("Raison de l'appel", f"« J'ai cherché un {trade(p)} sur Google vers {p.city} : {proof}, mais je n'ai trouvé "
                              f"aucun site à votre nom. Les clients qui cherchent ne tombent pas sur vous. »"),
        ("Question", "« Aujourd'hui, vos nouveaux clients viennent surtout du bouche-à-oreille ? »"),
        ("Proposition", f"« Je fais des sites simples : une page avec vos services, vos photos de chantier et votre "
                        f"numéro. C'est en ligne en une semaine, {offer_line(cfg)}, et je m'occupe de tout. »"),
        ("Conclusion", "« Je vous prépare une maquette de votre page et je vous l'envoie par mail ou par SMS ? "
                       "Comme ça vous voyez à quoi ça ressemble avant de décider. »"),
    ]


def objections(p: Prospect, cfg: dict) -> list[tuple[str, str]]:
    if p.camp == "fid":
        f = cfg["fid"]
        return [
            ("« J'ai déjà des cartes en carton »", "« Justement : le carton se perd et vous ne savez pas qui revient. "
             "Là, la carte reste dans le téléphone, et vous pouvez envoyer un message à tous vos clients en un clic. »"),
            ("« Mes clients sont âgés »", "« Pas besoin d'appli : ils scannent un QR code et la carte s'ajoute toute "
             "seule. Et pour ceux qui ne veulent pas, vous pouvez tamponner par leur nom. »"),
            ("« Je n'ai pas le temps »", "« La mise en place prend 5 minutes, je la fais avec vous maintenant si vous "
             "voulez, et je vous laisse l'affiche. »"),
            ("« C'est trop cher »", f"« {f.get('price')} € par mois, sans engagement : si un seul client revient une "
             f"fois de plus par semaine, c'est remboursé. Et vous essayez {f.get('trial')} jours avant de payer. »"),
            ("« Je vais réfléchir »", "« Bien sûr. Le plus simple est d'essayer : si au bout de 14 jours ça ne vous "
             "plaît pas, vous arrêtez. Je repasse jeudi pour voir ? »"),
        ]
    return [
        ("« J'ai assez de travail »", "« Tant mieux ! Un site sert aussi à choisir vos chantiers : vous montrez vos "
         "réalisations, vous filtrez les demandes et vous pouvez monter vos prix. »"),
        ("« Je n'ai pas le temps »", "« C'est pour ça que je m'occupe de tout : 15 minutes au téléphone pour vos infos "
         "et quelques photos, je fais le reste. »"),
        ("« C'est trop cher »", f"« {offer_line(cfg)}, hébergement et modifications compris. Un seul chantier en plus "
         f"dans l'année le rembourse. »"),
        ("« J'ai déjà Facebook »", f"« Facebook remonte peu sur Google quand un particulier tape « {trade(p)} "
         f"{p.city} ». Le site, si, et il renvoie vers votre page Facebook. »"),
        ("« Envoyez-moi un mail »", f"« Avec plaisir. Je vous envoie la maquette de votre page"
         + (f" : c'est bien {p.email} ?" if p.email else ", à quelle adresse ?") + " »"),
        ("« Un proche s'en occupe »", "« Très bien. Si le projet traîne, gardez mon numéro : je peux le mettre en "
         "ligne en une semaine. »"),
    ]


def visit_script(p: Prospect, cfg: dict) -> list[tuple[str, str]]:
    me, f = cfg["me"], cfg["fid"]
    who = me.get("name") or "[ton prénom]"
    return [
        ("Moment", "Passe aux heures creuses (9 h 30-11 h 30 ou 14 h 30-16 h 30), jamais pendant le rush."),
        ("Ouverture", f"« Bonjour, {who}, j'habite à côté. Je propose aux commerces du coin une carte de fidélité "
                      f"dans le téléphone de leurs clients. Vous avez deux minutes, ou je repasse à un meilleur moment ? »"),
        ("Questions", "« Vous avez une carte de fidélité aujourd'hui ? En carton ? » · « Combien de clients reviennent "
                      "chaque semaine ? » · « Comment vous faites revenir ceux qui ne passent plus ? »"),
        ("Démo (montre ton téléphone)", "« Votre client scanne ce QR code, la carte arrive dans son Apple Wallet ou "
                                        "Google Wallet, sans appli. Vous tamponnez avec la caméra de votre téléphone. "
                                        "Et vous pouvez envoyer un message sur l'écran de tous vos clients : "
                                        "« Croissants offerts samedi ». »"),
        ("Prix", f"« {f.get('price')} € par mois, sans engagement, et vous essayez {f.get('trial')} jours avant de payer. »"),
        ("Conclusion", "« On l'installe maintenant ? Ça prend 5 minutes et je vous laisse l'affiche avec le QR code. »"),
    ]


# ------------------------------------------------------------------ maquette


def brief(p: Prospect, cfg: dict) -> str:
    """Tout ce qu'il faut savoir pour faire une première maquette (faits vérifiés uniquement)."""
    sv = services(p)
    lines = facts(p, cfg, private=False)
    lines.append("Services à mettre en avant : " + (", ".join(sv) if sv else f"les prestations courantes d'un {trade(p)}"))
    lines.append(f"Zone d'intervention : {zone(p)}")
    contact = " · ".join(x for x in (p.phone, p.email) if x)
    if contact:
        lines.append(f"Contact à afficher : {contact}")
    if p.sector in PALETTES:
        lines.append(f"Couleurs suggérées : {PALETTES[p.sector]}")
    return "\n".join("- " + x for x in lines)


def prompt_mockup(p: Prospect, cfg: dict) -> str:
    me = cfg["me"]
    author = me.get("brand") or me.get("name") or "un développeur web"
    return f"""Crée la maquette de la page d'accueil du futur site vitrine de cette entreprise française, pour la lui montrer avant qu'elle n'achète. Elle doit avoir l'air d'un vrai site professionnel, sur mesure, pas d'un modèle.

Ce que l'on sait (faits vérifiés : n'utilise QUE ces informations) :
{brief(p, cfg)}

Contraintes techniques :
- Un seul fichier HTML complet (<!DOCTYPE html>), CSS dans une balise <style>, aucun JavaScript, aucune image externe (Google Fonts autorisé). Pense d'abord au téléphone.
- Les photos sont remplacées par des blocs colorés avec une légende (« Vos photos de chantier ici »).

Contenu :
1. En-tête : nom de l'entreprise et bouton « Appeler » (lien tel:) toujours visible sur mobile.
2. Accroche claire : métier + ville + zone, en une phrase, et un bouton « Demander un devis ».
3. Services : 3 à 6 cartes tirées des services ci-dessus (description courte, concrète).
4. « Pourquoi nous choisir » : uniquement des faits vrais ci-dessus (certification RGE et organisme, année de création, entreprise locale…).
5. Réalisations : emplacements photos.
6. Zone d'intervention et contact (téléphone, email, ville).
7. Pied de page avec la mention : « Maquette réalisée par {author}, proposition non contractuelle ».

Interdits : faux avis clients, fausses notes, faux chiffres (années d'expérience, nombre de chantiers), faux labels, adresse ou prix inventés, Lorem ipsum. Textes en français, vouvoiement, sans faute.
Réponds uniquement avec le code HTML."""


def prompt_mail(p: Prospect, cfg: dict, step: int) -> str:
    steps = {
        0: "PREMIER mail de prise de contact (60 à 110 mots). 1) Une phrase d'ouverture précise et vraie sur SON "
           "entreprise, tirée des faits (pas de compliment creux). 2) Le constat : ses futurs clients le cherchent sur "
           "Google et ne trouvent pas de site à son nom. 3) Ce que je propose, en une phrase. 4) Une question fermée "
           "facile : « Voulez-vous que je vous envoie une maquette de votre page, sans engagement ? ».",
        1: "RELANCE n°1, 3 jours après un premier mail resté sans réponse (40 à 70 mots). Un angle nouveau : la "
           "maquette de sa page est en préparation, avec ses vraies spécialités. Termine par une question simple.",
        2: f"RELANCE n°2, une semaine après (40 à 70 mots). Angle prix : {offer_line(cfg)}, tout compris. "
           "Insiste sur la simplicité : je m'occupe de tout.",
        3: "DERNIER mail, deux semaines après (30 à 50 mots) : je ne relancerai plus, la porte reste ouverte, "
           "sans culpabiliser.",
    }
    subject_rule = ("Objet : 2 à 6 mots, naturel, personnalisé (ex. « " + p.name + " sur Google »)." if step == 0
                    else f"Objet : « Re: {p.mail_subject or p.name + ' sur Google'} ».")
    return f"""{playbook(cfg)}

Destinataire — faits vérifiés (n'utilise que ceux-là) :
{chr(10).join('- ' + x for x in facts(p, cfg))}

À écrire : {steps.get(step, steps[0])}
- Salutation : « {hello(p)} » (jamais de Madame/Monsieur deviné).
- {subject_rule}
- Termine par cette signature exacte :
{signature(cfg)}
- Puis, sur une ligne à part : {cfg['mail'].get('optout', '')}

Réponds avec l'objet sur la première ligne (« Objet : … »), puis le mail."""


def prompt_check(p: Prospect) -> str:
    return f"""Vérifie sur le web cette entreprise française (informations publiques uniquement) :
{p.name}{f' ({p.legal_name})' if p.legal_name else ''}, {p.job or 'artisan'} à {p.city} ({p.postcode}){f', SIRET {p.siret}' if p.siret else ''}.

Dis-moi :
1. A-t-elle un site internet à elle ? (pas un annuaire, pas PagesJaunes, pas Facebook) Donne l'URL ou « aucun ».
2. Ses pages Facebook / Instagram, s'il y en a.
3. Son téléphone et son email publics, s'ils sont différents de : {p.phone or '—'} / {p.email or '—'}.
4. Sa note Google et le nombre d'avis, si tu les vois.
5. Est-elle toujours en activité ?
N'invente rien : écris « inconnu » si tu ne trouves pas. Donne tes sources."""


def playbook(cfg: dict) -> str:
    """Règles d'écriture données à Claude (connecteur ou copier-coller)."""
    me, o = cfg["me"], cfg["offer"]
    who = ", ".join(x for x in (me.get("name"), me.get("brand")) if x) or "un développeur web freelance"
    refs = f"\nRéférences réelles (clients) : {me['refs']}" if me.get("refs") else ""
    return f"""Tu écris pour {who}{(', basé à ' + me['city']) if me.get('city') else ''}, qui crée des sites vitrines sur mesure pour les artisans et indépendants.
Offre : {offer_line(cfg)} ({o.get('incl', '')}). Micro-entreprise : prix nets, pas de TVA.{refs}

Règles pour tout texte envoyé à un prospect :
- Vouvoiement, ton direct et humain, comme un artisan qui écrit à un autre artisan. Phrases courtes, paragraphes de 1 à 2 phrases, texte brut.
- N'utilise que des faits vrais fournis (registres officiels, notes). N'invente jamais un avis, un chiffre, un client, une année.
- Pas de lien, pas de pièce jointe, pas d'emoji, pas de MAJUSCULES, pas de points d'exclamation en série dans un premier mail.
- Évite les mots qui déclenchent les filtres anti-spam : gratuit, offre exceptionnelle, promotion, urgent, garanti, 100 %, cliquez, gagnez.
- Toujours une ligne pour ne plus être contacté en bas du mail (prospection B2B : obligation légale)."""
