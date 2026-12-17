"""Fichiers pour l'app : un fichier JSON par chasse (« lot »), plus un index.

Format d'un lot : un tableau JSON, un prospect par ligne (lisible et facile à relire avant publication).
L'index liste les lots publiés : l'app les charge tous et y ajoute l'état stocké en base
(statut, notes, relances), qui ne touche jamais ces fichiers.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from . import config


def write_batch(records: list[dict], batch: str, folder: Path | None = None) -> Path:
    folder = folder or (config.OUT / "batches")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{batch}.json"
    lines = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in records)
    path.write_text("[\n" + lines + "\n]\n", "utf-8")
    return path


def read_batch(path: Path) -> list[dict]:
    return json.loads(Path(path).read_text("utf-8"))


def pack(batch_files: list[Path], index_file: Path | None, out_dir: Path) -> Path:
    """Prépare out/app/data/ : copie les lots et met à jour l'index existant de l'app."""
    data = out_dir / "data"
    data.mkdir(parents=True, exist_ok=True)
    index = {"files": []}
    if index_file and Path(index_file).exists():
        index = json.loads(Path(index_file).read_text("utf-8"))
    known = {f["f"] for f in index.get("files", [])}
    for bf in batch_files:
        recs = read_batch(bf)
        name = Path(bf).name
        (data / name).write_text(Path(bf).read_text("utf-8"), "utf-8")
        entry = {
            "f": "data/" + name,
            "camp": recs[0]["camp"] if recs else "",
            "n": len(recs),
            "a": sum(r.get("grade") == "A" for r in recs),
            "at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        if entry["f"] in known:
            index["files"] = [e if e["f"] != entry["f"] else entry for e in index["files"]]
        else:
            index["files"].append(entry)
    (data / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1) + "\n", "utf-8")
    return data / "index.json"


def to_csv(records: list[dict], path: Path) -> Path:
    cols = ["grade", "score", "name", "job", "boss", "tel", "tel2", "email", "web", "webKind", "addr", "cp", "city",
            "dist", "hours", "siret", "created", "staff", "why", "warn"]
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(cols)
        for r in records:
            w.writerow([" | ".join(r[c]) if isinstance(r.get(c), list) else r.get(c, "") for c in cols])
    return path


def load_ids(path: Path | None) -> set[str]:
    """Lit une liste d'identifiants : tableau JSON, ou export db_list / db_query (JSON ou JSON par ligne)."""
    if not path or not Path(path).exists():
        return set()
    text = Path(path).read_text("utf-8").strip()
    if not text:
        return set()
    items: list = []
    try:
        v = json.loads(text)
        items = v if isinstance(v, list) else v.get("documents") or v.get("results") or [v]
    except ValueError:
        for line in text.splitlines():
            line = line.strip().rstrip(",")
            if line.startswith("{") or line.startswith("["):
                try:
                    items.append(json.loads(line))
                except ValueError:
                    pass
    out: set[str] = set()

    def walk(x) -> None:
        if isinstance(x, str):
            out.add(x)
        elif isinstance(x, list):
            for y in x:
                walk(y)
        elif isinstance(x, dict):
            data = x.get("data") if isinstance(x.get("data"), dict) else x
            for key in ("ids", "keys", "id", "key", "siret", "email", "telE164", "tel"):
                if key in data:
                    walk(data[key])

    walk(items)
    return {s.strip() for s in out if s and isinstance(s, str)}
