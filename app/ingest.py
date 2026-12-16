"""Fetch -> normalise -> filter -> dedupe -> enrich -> store.

Runs all sources in parallel threads (different hosts, so per-host rate limits
still hold), then writes in one transaction. Re-running is cheap because every
HTTP call is cached per its source's TTL.
"""
from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from . import db, dedupe, embeddings, filters, skills
from .sources import SourceSkipped, all_sources

log = logging.getLogger("jobpilot.ingest")
STALE_DAYS = 30


def _run_source(src):
    t0 = time.time()
    try:
        jobs = src.run()
        errs = getattr(src, "errors", [])
        msg = f"{len(jobs)} fetched"
        if src.stats.requests == 0 and src.stats.cache_hits:
            status = "cached"
            msg += " (from cache)"
        else:
            status = "ok"
        if errs:
            msg += f"; {len(errs)} boards failed"
        return src, jobs, status, msg
    except SourceSkipped as e:
        return src, [], "skipped", str(e)
    except Exception as e:
        log.warning("source %s failed: %s", src.name, e)
        return src, [], "error", f"{e.__class__.__name__}: {str(e)[:120]}"
    finally:
        log.info("source %s took %.1fs", src.name, time.time() - t0)


def refresh(names: list[str] | None = None) -> dict:
    srcs = [s for s in all_sources() if not names or s.name in names]
    with ThreadPoolExecutor(max_workers=len(srcs) or 1) as ex:
        results = list(ex.map(_run_source, srcs))

    collected, report = [], []
    for src, jobs, status, msg in results:
        kept = []
        for j in jobs:
            if not j["title"] or not j["company"]:
                continue
            ok, lv = filters.keep(j)
            if ok:
                j["level"] = lv
                kept.append(j)
        collected += kept
        report.append({"source": src.name, "status": status, "fetched": len(jobs), "kept": len(kept),
                       "message": msg + (f", {len(kept)} India intern/entry" if jobs else "")})
        with db.get() as c:
            c.execute("INSERT OR REPLACE INTO source_runs (source, last_run, status, count, message) VALUES (?,?,?,?,?)",
                      (src.name, time.time(), status, len(kept), msg))

    unique = dedupe.dedupe(collected)
    new = store(unique)
    with db.get() as c:
        c.execute("UPDATE jobs SET active=0 WHERE fetched_at < datetime('now', ?) AND source != 'share'", (f"-{STALE_DAYS} days",))
    return {"sources": report, "kept": len(unique), "new": new}


def store(jobs: list[dict]) -> int:
    """Upsert by dedupe key, respecting source priority. Returns number of new rows."""
    if not jobs:
        return 0
    backend = embeddings.backend()
    texts = [f"{j['title']}. {j['company']}. {j.get('description', '')[:2000]}" for j in jobs]
    vecs = embeddings.embed(texts)
    new = 0
    with db.get() as c:
        for j, v in zip(jobs, vecs):
            k = dedupe.key(j)
            sk = skills.extract(f"{j['title']}\n{j.get('description', '')}")
            cur = c.execute("SELECT id, source, also_on FROM jobs WHERE dedupe_key=?", (k,)).fetchone()
            fields = dict(dedupe_key=k, source=j["source"], source_id=j["source_id"], title=j["title"], company=j["company"],
                          location=j.get("location", ""), remote=int(bool(j.get("remote"))), level=j.get("level", ""),
                          employment_type=j.get("employment_type", ""), url=j.get("url", ""),
                          description=j.get("description", "")[:20000], posted_at=j.get("posted_at", ""),
                          deadline=j.get("deadline", ""), salary=j.get("salary", ""), attribution=j.get("attribution", ""),
                          skills=json.dumps(sk), embedding=embeddings.to_blob(v), emb_model=backend)
            if cur is None:
                fields["also_on"] = json.dumps(j.get("also_on", []))
                cols = ", ".join(fields)
                c.execute(f"INSERT INTO jobs ({cols}) VALUES ({', '.join('?' * len(fields))})", list(fields.values()))
                new += 1
                continue
            also = set(json.loads(cur["also_on"] or "[]")) | set(j.get("also_on", []))
            if dedupe.priority(j["source"]) <= dedupe.priority(cur["source"]):
                if j["source"] != cur["source"]:
                    also.add(cur["source"])
                also.discard(j["source"])
                fields["also_on"] = json.dumps(sorted(also))
                sets = ", ".join(f"{k2}=?" for k2 in fields)
                c.execute(f"UPDATE jobs SET {sets}, fetched_at=datetime('now'), active=1 WHERE id=?", [*fields.values(), cur["id"]])
            else:  # lower-priority duplicate: just note where else it's listed
                also.add(j["source"])
                also.discard(cur["source"])
                c.execute("UPDATE jobs SET also_on=?, fetched_at=datetime('now'), active=1 WHERE id=?", (json.dumps(sorted(also)), cur["id"]))
    return new


def reembed_if_needed() -> int:
    """If the embedding backend changed (e.g. sentence-transformers installed later), recompute vectors."""
    backend = embeddings.backend()
    with db.get() as c:
        rs = c.execute("SELECT id, title, company, description FROM jobs WHERE emb_model != ? OR embedding IS NULL", (backend,)).fetchall()
    if not rs:
        return 0
    vecs = embeddings.embed([f"{r['title']}. {r['company']}. {(r['description'] or '')[:2000]}" for r in rs])
    with db.get() as c:
        for r, v in zip(rs, vecs):
            c.execute("UPDATE jobs SET embedding=?, emb_model=? WHERE id=?", (embeddings.to_blob(v), backend, r["id"]))
    return len(rs)
