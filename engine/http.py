"""Client HTTP minimal (stdlib) : JSON, réessais, limitation de débit par hôte, cache disque."""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import config


class HttpError(RuntimeError):
    def __init__(self, url: str, status: int, body: str = ""):
        super().__init__(f"HTTP {status} sur {url} : {body[:200]}")
        self.url = url
        self.status = status
        self.body = body


class _RateLimiter:
    """Seau à jetons par hôte, partagé entre threads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._next: dict[str, float] = {}

    def wait(self, host: str, rate: float) -> None:
        if rate <= 0:
            return
        gap = 1.0 / rate
        with self._lock:
            now = time.monotonic()
            t = max(now, self._next.get(host, now))
            self._next[host] = t + gap
        delay = t - time.monotonic()
        if delay > 0:
            time.sleep(delay)


_limiter = _RateLimiter()
_RATES = {"recherche-entreprises.api.gouv.fr": config.SIRENE_RATE}


def _cache_path(key: str):
    """Fichier de cache d'une requête : JSON compressé (dix fois plus petit), rangé par préfixe."""
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()
    return config.CACHE / h[:2] / f"{h}.json.gz"


def _cache_get(key: str, ttl_hours: float):
    if ttl_hours <= 0:
        return None
    gz = _cache_path(key)
    for p in (gz, gz.with_suffix("")):  # format compressé, puis l'ancien format .json
        try:
            if time.time() - p.stat().st_mtime > ttl_hours * 3600:
                return None
            raw = p.read_bytes()
            return json.loads(gzip.decompress(raw) if p.suffix == ".gz" else raw)
        except FileNotFoundError:
            continue
        except Exception:  # noqa: BLE001 - un fichier de cache abîmé vaut une absence de cache
            return None
    return None


def _cache_put(key: str, value: Any) -> None:
    p = _cache_path(key)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{threading.get_ident()}.tmp")
        tmp.write_bytes(gzip.compress(json.dumps(value, ensure_ascii=False).encode("utf-8"), compresslevel=6))
        tmp.replace(p)
        p.with_suffix("").unlink(missing_ok=True)  # l'ancien fichier non compressé, s'il existe
    except OSError:
        pass


def purge_cache(max_age_days: float = 8) -> int:
    """Efface les fichiers du cache plus vieux que `max_age_days` jours : le disque ne se remplit jamais.

    Au-delà d'une semaine, presque tout est périmé (registres : 3 à 7 jours) ; le reste se re-télécharge vite.
    """
    if not config.CACHE.exists():
        return 0
    limit = time.time() - max_age_days * 86400
    n = 0
    for p in config.CACHE.rglob("*"):
        try:
            if p.is_file() and p.stat().st_mtime < limit:
                p.unlink()
                n += 1
        except OSError:
            pass
    return n


def build_url(url: str, params: dict | None = None) -> str:
    if not params:
        return url
    clean = {k: v for k, v in params.items() if v is not None and v != ""}
    for k, v in list(clean.items()):
        if isinstance(v, bool):
            clean[k] = "true" if v else "false"
    sep = "&" if "?" in url else "?"
    return url + sep + urllib.parse.urlencode(clean, doseq=True)


def get_json(
    url: str,
    params: dict | None = None,
    *,
    data: bytes | None = None,
    timeout: float = 40,
    retries: int = 4,
    ttl_hours: float | None = None,
    headers: dict | None = None,
) -> Any:
    """GET (ou POST si `data`) et décode du JSON. Réessaie sur 429/5xx/erreurs réseau."""
    full = build_url(url, params)
    ttl = config.CACHE_TTL_HOURS if ttl_hours is None else ttl_hours
    key = full + ("|POST|" + hashlib.sha1(data).hexdigest() if data else "")
    cached = _cache_get(key, ttl)
    if cached is not None:
        return cached

    host = urllib.parse.urlsplit(full).hostname or ""
    hdrs = {"User-Agent": config.USER_AGENT, "Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    last: Exception | None = None
    for attempt in range(retries + 1):
        _limiter.wait(host, _RATES.get(host, 0))
        req = urllib.request.Request(full, data=data, headers=hdrs, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            value = json.loads(raw.decode("utf-8"))
            _cache_put(key, value)
            return value
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:  # noqa: BLE001
                pass
            last = HttpError(full, e.code, body)
            if e.code not in (408, 425, 429, 500, 502, 503, 504) or attempt == retries:
                raise last from None
            retry_after = e.headers.get("Retry-After") if e.headers else None
            wait = float(retry_after) if retry_after and retry_after.isdigit() else 2 ** attempt + random.random()
            time.sleep(min(wait, 30))
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as e:
            last = e
            if attempt == retries:
                break
            time.sleep(2 ** attempt + random.random())
    raise RuntimeError(f"Échec après {retries + 1} essais sur {full} : {last}")
