"""Score de qualité (0-100) et raisons lisibles, pour chaque campagne.

Les raisons servent deux fois : elles te disent pourquoi appeler ce prospect en premier,
et l'IA de l'app s'en sert comme accroche personnalisée dans les mails et les scripts.
"""

from __future__ import annotations

from datetime import date

from .contacts import cert_body, url_host
from .sectors import BY_KEY

MONTHS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
          "novembre", "décembre"]


def months_since(iso: str | None, today: date | None = None) -> int | None:
    if not iso or len(iso) < 7:
        return None
    try:
        y, m = int(iso[:4]), int(iso[5:7])
    except ValueError:
        return None
    t = today or date.today()
    return (t.year - y) * 12 + (t.month - m)


def month_label(iso: str) -> str:
    try:
        return f"{MONTHS[int(iso[5:7]) - 1]} {iso[:4]}"
    except (ValueError, IndexError):
        return iso[:4]


def grade(score: int) -> str:
    return "A" if score >= 75 else "B" if score >= 60 else "C"


def _clamp(x: float) -> int:
    return max(0, min(100, round(x)))


WEB_POINTS = {
    "none": (25, "Aucun site internet"),
    "domain": (22, "A un nom de domaine mais aucun site dessus"),
    "social": (20, "Seulement une page Facebook / Instagram, pas de site"),
    "directory": (18, "Seulement une fiche annuaire, pas de vrai site"),
    "free": (14, "Site gratuit pas professionnel, mal référencé"),
    "probable": (-5, ""),
    "unknown": (12, ""),
    "site": (-15, ""),
}


def score_site(p: dict, today: date | None = None) -> tuple[int, str, list[str], list[str]]:
    """Campagne sites vitrines (à distance). Renvoie (score, note, raisons, alertes).

    Barème (≈ 100 max) : présence web 25, joignabilité 21, jeunesse de l'entreprise 12, équipe 6,
    RGE 11, métier 5, base 20. Les malus (réseau, site existant, injoignable) font tomber en C.
    """
    s = 20.0
    why: list[str] = []
    warn: list[str] = []

    wk = p.get("webKind") or "unknown"
    pts, label = WEB_POINTS.get(wk, (0, ""))
    body = cert_body(p.get("web", "")) if wk == "directory" else ""
    if body:
        label = f"Pas de site à lui : seule sa fiche {body} apparaît"
        warn.append("Site non déclaré : vérifie en 10 secondes sur Google avant d'appeler")
    s += pts
    if wk == "free" and p.get("web"):
        label = f"Site gratuit ({url_host(p['web'])}) : pas pro, mal référencé"
    if wk == "domain" and p.get("email"):
        label = f"A le nom de domaine {p['email'].split('@')[-1]} mais aucun site dessus"
    if label:
        why.append(label)
    if wk == "probable":
        dom = url_host(p["web"]) if p.get("web") else (p.get("email") or "@").split("@")[-1]
        warn.append(f"Un site existe peut-être sur {dom} : vérifie avant d'appeler")
    elif wk == "unknown":
        warn.append("Présence web à vérifier (bouton « Trouver les contacts »)")
    elif wk == "site":
        warn.append(f"A déjà un site ({url_host(p.get('web', ''))}) : angle refonte uniquement")

    if p.get("maybeSite") and wk in {"none", "directory", "social", "free"}:
        s -= 8
        warn.append(f"Le domaine {p['maybeSite']} existe : vérifie que ce n'est pas son site")

    # Joignabilité
    if p.get("tel"):
        if p.get("mob"):
            s += 12
            why.append("Mobile direct : tu tombes sur le patron")
        elif (p.get("telKind") or "fixe") == "fixe":
            s += 7
        else:
            s += 3
    elif wk == "unknown":
        s -= 4
        warn.append("Téléphone et email à trouver avant de le contacter")
    else:
        s -= 12
        warn.append("Pas de téléphone trouvé")
    if p.get("email"):
        s += 6
        if p.get("tel"):
            s += 3
            why.append("Joignable par téléphone et par email")
    elif p.get("tel"):
        s -= 3

    # Jeunesse : une entreprise qui démarre cherche des clients et n'a pas encore ses habitudes
    ms = months_since(p.get("created"), today)
    if ms is not None:
        if ms <= 6:
            s += 12
            why.append(f"Entreprise toute neuve (créée en {month_label(p['created'])}) : cherche ses premiers clients")
        elif ms <= 18:
            s += 9
            why.append(f"Jeune entreprise (créée en {month_label(p['created'])})")
        elif ms <= 36:
            s += 6
            why.append(f"Entreprise de {ms // 12} ans : en pleine croissance")
        elif ms <= 60:
            s += 3
        elif ms >= 240:
            s -= 4
    if p.get("staffCode") in {"01", "02", "03"}:
        s += 6
        why.append(f"Équipe de {p.get('staff', '').replace(' salariés', '')} salariés : a les moyens d'investir")
    elif p.get("staffCode") == "11":
        s += 4
        why.append("Équipe de 10 à 19 salariés : a les moyens d'investir")

    if p.get("rge"):
        s += 5
        why.append("Certifié RGE, travaille chez les particuliers")
        mr = months_since(p.get("rgeSince"), today)
        if mr is not None and mr <= 18:
            s += 4
            why.append(f"Certification RGE obtenue en {month_label(p['rgeSince'])} : investit dans sa boîte")
        if len(p["rge"]) >= 3:
            s += 2
            why.append(f"{len(p['rge'])} spécialités RGE : de quoi remplir un site")
    sec = BY_KEY.get(p.get("sec") or "")
    if sec:
        s += sec.value / 2
        if sec.value >= 8 and wk in {"none", "domain", "social", "directory", "free"}:
            why.append("Métier où les clients cherchent un pro sur Google")
    if p.get("network"):
        s -= 40
        warn.append("Semble faire partie d'un réseau : " + p["network"])

    sc = _clamp(s)
    return sc, grade(sc), why, warn


def score_fid(p: dict, today: date | None = None) -> tuple[int, str, list[str], list[str]]:
    """Campagne Fidelino (terrain autour de chez toi)."""
    s = 30.0
    why: list[str] = []
    warn: list[str] = []
    sec = BY_KEY.get(p.get("sec") or "")
    freq = sec.freq if sec else 0
    s += {3: 22, 2: 14, 1: 6}.get(freq, 0)
    if freq == 3:
        why.append("Clients qui reviennent chaque semaine : la carte de fidélité parle tout de suite")
    elif freq == 2:
        why.append("Clientèle régulière")

    if p.get("osm"):
        s += 10
        why.append("Vraie boutique avec vitrine (repérée sur la carte)")
    elif p.get("hasSign"):
        s += 7
        why.append("Enseigne déclarée : vraie boutique")
    elif p.get("individual"):
        s -= 8
        warn.append("Peut-être une activité à domicile : vérifie l'adresse avant de te déplacer")

    d = p.get("dist")
    if d is not None:
        for lim, pts in ((3, 14), (6, 10), (10, 6), (15, 3)):
            if d <= lim:
                s += pts
                break
        if d <= 6:
            why.append(f"À {d:.1f} km de chez toi".replace(".", ","))

    if p.get("tel"):
        s += 8 if p.get("mob") else 6
        why.append("Téléphone connu : tu peux appeler avant de passer")
    if p.get("hours"):
        s += 4
        why.append("Horaires connus : passe aux heures creuses")

    n = p.get("nbEtab") or 0
    if 2 <= n <= 3 and not p.get("individual"):
        s += 6
        why.append(f"{n} boutiques : un seul rendez-vous, plusieurs cartes")
    else:
        s += 4
        why.append("Commerce indépendant (pas de carte du siège)")
    if p.get("staffCode") in {"01", "02", "03", "11"}:
        s += 4
        why.append(f"Équipe de {p.get('staff', '').replace(' salariés', '')} salariés")
    ms = months_since(p.get("etabCreated") or p.get("created"), today)
    if ms is not None and ms <= 24:
        s += 6
        why.append(f"Ouvert en {month_label(p.get('etabCreated') or p.get('created'))} : doit fidéliser vite")
    if p.get("web") or p.get("fb") or p.get("ig"):
        s += 3
        why.append("Déjà actif en ligne : à l'aise avec le digital")
    if p.get("webKind") in {"none", "social", "directory", "free"}:
        why.append("Pas de vrai site : propose aussi un site vitrine")

    sc = _clamp(s)
    return sc, grade(sc), why, warn
