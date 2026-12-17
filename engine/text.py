"""Nettoyage de texte : noms d'entreprises, adresses, comparaison floue."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

LEGAL_FORMS = {
    "sarl", "sas", "sasu", "eurl", "sa", "snc", "sci", "scop", "selarl", "selas", "selafa",
    "sarlu", "ei", "eirl", "ste", "societe", "sté", "earl", "gaec", "scm", "scp", "sel",
    "micro", "entreprise", "ets", "etablissements", "etablissement", "et", "cie",
}
SMALL_WORDS = {
    "de", "du", "des", "la", "le", "les", "et", "en", "au", "aux", "à", "a", "d", "l",
    "sur", "sous", "pour", "par", "chez", "un", "une",
}
KEEP_UPPER = {"rge", "sarl", "sas", "sasu", "eurl", "sci", "btp", "pac", "vmc", "tp", "ii", "iii", "iv", "abc", "gmp"}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def norm(s: str | None) -> str:
    """Forme de comparaison : minuscules, sans accents ni ponctuation."""
    if not s:
        return ""
    s = strip_accents(s.lower())
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def core_name(s: str | None) -> str:
    """Nom sans formes juridiques ni mots vides, pour rapprocher deux sources."""
    words = [w for w in norm(s).split() if w not in LEGAL_FORMS and w not in SMALL_WORDS]
    return " ".join(words)


def similarity(a: str | None, b: str | None) -> float:
    ca, cb = core_name(a), core_name(b)
    if not ca or not cb:
        return 0.0
    if ca == cb:
        return 1.0
    if ca in cb or cb in ca:
        return 0.9
    ta, tb = set(ca.split()), set(cb.split())
    jac = len(ta & tb) / max(1, len(ta | tb))
    return max(jac, SequenceMatcher(None, ca, cb).ratio())


def smart_title(s: str | None) -> str:
    """'PLOMBERIE DU SUD-OUEST SARL' -> 'Plomberie du Sud-Ouest SARL'."""
    if not s:
        return ""
    s = re.sub(r"\s+", " ", s.strip())
    if not s:
        return ""
    # Ne retouche pas un nom déjà en casse mixte (ex. 'GreenWatt')
    letters = [c for c in s if c.isalpha()]
    if letters and not all(c.isupper() for c in letters) and not all(c.islower() for c in letters):
        return s

    def fix(word: str, first: bool) -> str:
        low = word.lower()
        bare = strip_accents(low).strip(".,()'’")
        if bare in KEEP_UPPER:
            return word.upper()
        if not first and bare in SMALL_WORDS:
            return low
        # d'artagnan, l'atelier
        m = re.match(r"^([dl])['’](.+)$", low)
        if m:
            head = m.group(1).upper() if first else m.group(1)
            return head + "'" + m.group(2)[:1].upper() + m.group(2)[1:]
        parts = low.split("-")
        out = []
        for i, p in enumerate(parts):
            bare_p = strip_accents(p)
            if i > 0 and (bare_p in SMALL_WORDS or bare_p in {"les", "lez", "sur", "sous"}):
                out.append(p)
            elif i > 0 and re.match(r"^[dl]['’]", p):
                out.append(p[:2] + p[2:3].upper() + p[3:])
            else:
                out.append(p[:1].upper() + p[1:])
        return "-".join(out)

    parts = s.split(" ")
    return " ".join(fix(w, i == 0) for i, w in enumerate(parts))


def person_name(prenoms: str | None, nom: str | None) -> str:
    """Premier prénom + nom, proprement : ('LAURENCE PAULE', 'PUCHAUD (DUPONT)') -> 'Laurence Puchaud'."""
    first = (prenoms or "").strip().split(" ")[0] if prenoms else ""
    nom = re.sub(r"\s*\(.*?\)\s*", " ", nom or "").strip()
    full = f"{first} {nom}".strip()
    return smart_title(full)


def same_words(a: str | None, b: str | None) -> bool:
    """'PERRIN EMMANUEL' et 'Emmanuel Perrin' : mêmes mots, ordre différent."""
    wa, wb = norm(a).split(), norm(b).split()
    return bool(wa) and sorted(wa) == sorted(wb)


def clean_address(s: str | None) -> str:
    if not s:
        return ""
    s = re.sub(r"\s+", " ", s).strip()
    return smart_title(s)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", norm(s)).strip("-")
