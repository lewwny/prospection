"""Client HTTP minimal (stdlib) : JSON, réessais, limitation de débit par hôte, cache disque."""

from __future__ import annotations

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
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()
    return config.CACHE / h[:2] / f"{h}.json"


def _cache_get(key: str, ttl_hours: float):
    if ttl_hours <= 0:
        return None
    p = _cache_path(key)
    try:
        if time.time() - p.stat().st_mtime > ttl_hours * 3600:
            return None
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _cache_put(key: str, value: Any) -> None:
    p = _cache_path(key)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(value, ensure_ascii=False), "utf-8")
        tmp.replace(p)
    except OSError:
        pass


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
