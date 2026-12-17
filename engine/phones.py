"""Numéros de téléphone français : normalisation, type (mobile / fixe / spécial)."""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Phone:
    national: str  # "06 12 34 56 78"
    e164: str  # "+33612345678"
    kind: str  # mobile | fixe | voip | special

    @property
    def is_mobile(self) -> bool:
        return self.kind == "mobile"


_SPLIT = re.compile(r"[/;,|]|\bou\b|\bet\b", re.I)


def _digits(s: str) -> str:
    s = s.strip()
    s = re.sub(r"\(0\)", "", s)  # +33 (0)6 ...
    plus = s.startswith("+") or s.startswith("00")
    d = re.sub(r"\D", "", s)
    if s.startswith("00"):
        d = d[2:]
    if plus or (len(d) == 11 and d.startswith("33")):
        if d.startswith("33") and len(d) == 11:
            return "0" + d[2:]
        return ""  # numéro étranger : ignoré
    return d


def parse_one(raw: str | None) -> Phone | None:
    if not raw:
        return None
    d = _digits(str(raw))
    if len(d) != 10 or not d.startswith("0") or d[1] == "0":
        return None
    if len(set(d[1:])) <= 1:  # 0600000000, 0111111111...
        return None
    p2 = d[1]
    if p2 in "67":
        kind = "mobile"
    elif p2 in "12345":
        kind = "fixe"
    elif p2 == "9":
        kind = "voip"
    else:
        kind = "special"  # 08 : numéros spéciaux / surtaxés
    national = " ".join(d[i : i + 2] for i in range(0, 10, 2))
    return Phone(national=national, e164="+33" + d[1:], kind=kind)


def parse_many(raw: str | None) -> list[Phone]:
    if not raw:
        return []
    out: list[Phone] = []
    seen = set()
    chunks = _SPLIT.split(str(raw))
    # "01 23 45 67 89 06 12 34 56 78" sans séparateur : découpe par blocs de 10 chiffres
    if len(chunks) == 1:
        d = re.sub(r"\D", "", str(raw))
        if len(d) == 20 and d.startswith("0") and d[10] == "0":
            chunks = [d[:10], d[10:]]
    for c in chunks:
        p = parse_one(c)
        if p and p.e164 not in seen:
            seen.add(p.e164)
            out.append(p)
    return out


def best(raw: str | None) -> Phone | None:
    """Le meilleur numéro pour joindre le patron : mobile d'abord, puis fixe, voip, spécial."""
    phones = parse_many(raw)
    order = {"mobile": 0, "fixe": 1, "voip": 2, "special": 3}
    phones.sort(key=lambda p: order[p.kind])
    return phones[0] if phones else None
