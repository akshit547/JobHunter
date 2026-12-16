from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from .. import config, db, ingest, jobs
from ..sources import all_sources

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


@router.post("/refresh")
def refresh(sources: str = Query("", description="comma-separated source names; empty = all")) -> dict[str, Any]:
    names = [s.strip() for s in sources.split(",") if s.strip()] or None
    return ingest.refresh(names)


@router.get("/sources")
def source_status() -> dict[str, Any]:
    with db.get() as c:
        runs = {r["source"]: dict(r) for r in c.execute("SELECT * FROM source_runs")}
    out = []
    for s in all_sources():
        ok, why = s.enabled()
        r = runs.get(s.name, {})
        out.append({"name": s.label, "id": s.name, "kind": s.kind, "enabled": ok or config.settings.offline,
                    "note": why if not ok else s.terms_note, "attribution_url": s.attribution_url,
                    "last_status": r.get("status", ""), "count": r.get("count", 0)})
    mode = "Offline mode: bundled sample data." if config.settings.offline else "Live mode."
    return {"sources": out, "total_jobs": jobs.count(), "mode": mode}


@router.get("")
def list_jobs(limit: int = 50) -> dict[str, Any]:
    rows = sorted(jobs.all_active(), key=lambda r: r.get("posted_at") or "", reverse=True)[:limit]
    return {"jobs": [jobs.to_api(r) for r in rows]}


@router.get("/{job_id}")
def get_job(job_id: int) -> dict[str, Any]:
    r = jobs.get(job_id)
    if not r:
        raise HTTPException(404, "job not found")
    out = jobs.to_api(r)
    out["description"] = r["description"]
    return out
