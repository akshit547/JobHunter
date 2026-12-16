"""Shared plumbing for every job source: polite HTTP with cache + rate limit.

- Cache: responses stored in SQLite `http_cache` keyed by sha256(method+url+body).
  Each source declares a TTL; within the TTL we never re-hit the API.
  API keys are part of the hash input but never stored in clear text.
- Rate limit: a minimum interval between requests to the same host (per process).
- Retries: 2 retries with backoff on 429/5xx, honouring Retry-After.
- Identification: a descriptive User-Agent (APIs like Remotive ask for this).
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from .. import config, db

log = logging.getLogger("jobpilot.sources")

_host_lock = threading.Lock()
_last_hit: dict[str, float] = {}


class SourceSkipped(Exception):
    """Raised when a source can't run (missing key, offline mode...)."""


def _wait_turn(host: str, min_interval: float) -> None:
    with _host_lock:
        now = time.monotonic()
        wait = _last_hit.get(host, 0) + min_interval - now
        _last_hit[host] = max(now, _last_hit.get(host, 0) + min_interval)
    if wait > 0:
        time.sleep(wait)


def _cache_key(method: str, url: str, body: Any) -> str:
    raw = f"{method} {url} {json.dumps(body, sort_keys=True) if body is not None else ''}"
    return hashlib.sha256(raw.encode()).hexdigest()


def cache_get(key: str, ttl: float) -> Any | None:
    with db.get() as c:
        r = c.execute("SELECT body, fetched_at FROM http_cache WHERE key=?", (key,)).fetchone()
    if r and time.time() - r["fetched_at"] < ttl:
        return json.loads(r["body"])
    return None


def cache_put(key: str, data: Any) -> None:
    with db.get() as c:
        c.execute("INSERT OR REPLACE INTO http_cache (key, body, fetched_at) VALUES (?, ?, ?)",
                  (key, json.dumps(data), time.time()))


@dataclass
class FetchStats:
    requests: int = 0
    cache_hits: int = 0


def fetch_json(method: str, url: str, *, ttl: float, min_interval: float = 1.0, params: dict | None = None,
               json_body: Any = None, headers: dict | None = None, stats: FetchStats | None = None,
               timeout: float = 25) -> Any:
    full = str(httpx.URL(url, params=params)) if params else url
    key = _cache_key(method, full, json_body)
    cached = cache_get(key, ttl)
    if cached is not None:
        if stats:
            stats.cache_hits += 1
        return cached
    host = urlparse(full).netloc
    hdrs = {"User-Agent": config.settings.user_agent, "Accept": "application/json", **(headers or {})}
    delay = 2.0
    for attempt in range(3):
        _wait_turn(host, min_interval)
        if stats:
            stats.requests += 1
        resp = httpx.request(method, full, json=json_body, headers=hdrs, timeout=timeout, follow_redirects=True)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            ra = resp.headers.get("Retry-After", "")
            time.sleep(min(float(ra), 30) if ra.isdigit() else delay)
            delay *= 2
            continue
        resp.raise_for_status()
        data = resp.json()
        cache_put(key, data)
        return data
    resp.raise_for_status()  # pragma: no cover


def load_sample(name: str) -> Any:
    """Bundled sample payloads (real API shapes, fictional companies) for offline mode and tests."""
    path = config.ROOT / "app" / "sample_data" / f"{name}.json"
    return json.loads(path.read_text())


@dataclass
class Source:
    """Base class. Subclasses implement `fetch_raw` (network) and `normalize` (one item -> job dict)."""
    name: str = ""
    label: str = ""
    kind: str = "aggregator"          # "ats" (direct employer board) or "aggregator"
    ttl: float = 6 * 3600
    min_interval: float = 1.0
    attribution_url: str = ""
    terms_note: str = ""
    stats: FetchStats = field(default_factory=FetchStats)

    def enabled(self) -> tuple[bool, str]:
        return True, ""

    def fetch_raw(self) -> list[tuple[dict, dict]]:
        """Return [(raw_item, context)] where context carries e.g. the company name."""
        raise NotImplementedError

    def sample_raw(self) -> list[tuple[dict, dict]]:
        raise NotImplementedError

    def normalize(self, item: dict, ctx: dict) -> dict | None:
        raise NotImplementedError

    def get(self, json_url: str, **kw) -> Any:
        return fetch_json("GET", json_url, ttl=self.ttl, min_interval=self.min_interval, stats=self.stats, **kw)

    def run(self) -> list[dict]:
        if config.settings.offline:
            raw = self.sample_raw()
        else:
            ok, why = self.enabled()
            if not ok:
                raise SourceSkipped(why)
            raw = self.fetch_raw()
        jobs = []
        for item, ctx in raw:
            try:
                j = self.normalize(item, ctx)
            except Exception as e:  # one malformed item must not kill the source
                log.debug("normalize failed in %s: %s", self.name, e)
                continue
            if j:
                j["source"] = j.get("source") or self.name
                jobs.append(j)
        return jobs


def job(**kw) -> dict:
    """Normalized job dict with defaults."""
    base = dict(source="", source_id="", title="", company="", location="", remote=False, level_hint="",
                employment_type="", url="", description="", posted_at="", deadline="", salary="", attribution="",
                regions="")
    base.update(kw)
    base["title"] = (base["title"] or "").strip()
    base["company"] = (base["company"] or "").strip()
    return base
