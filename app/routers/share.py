from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import contacts, embeddings, ingest, share, tracker

router = APIRouter(prefix="/api/share", tags=["share"])


class ShareIn(BaseModel):
    text: str = Field(min_length=10, max_length=20000)


class Contact(BaseModel):
    name: str = ""
    email: str = ""
    phone: str = ""
    profile_url: str = ""


class SaveIn(BaseModel):
    role: str
    company: str
    location: str = ""
    deadline: str = ""
    apply_url: str = ""
    text: str = ""
    skills: list[str] = []
    contact: Contact = Contact()


@router.post("/extract")
def extract(body: ShareIn) -> dict[str, Any]:
    out = share.extract(body.text)
    try:
        from .. import matching
        out["match"] = matching.score_text(f"{out['role']}\n{body.text}")
    except Exception:
        out["match"] = None
    return out


@router.post("/save")
def save(body: SaveIn) -> dict[str, Any]:
    if not body.role.strip() or not body.company.strip():
        raise HTTPException(422, "role and company are required")
    # store as a job too, so it's searchable and deduped against API jobs
    job = {"source": "share", "source_id": "", "title": body.role.strip(), "company": body.company.strip(),
           "location": body.location, "remote": "remote" in body.location.lower(), "url": body.apply_url,
           "description": body.text, "deadline": body.deadline, "attribution": "Shared by you",
           "level": share.filters.level(body.role, description=body.text), "also_on": []}
    job["source_id"] = str(abs(hash(job["title"] + job["company"])))
    ingest.store([job])
    from .. import db, dedupe
    with db.get() as c:
        r = c.execute("SELECT id FROM jobs WHERE dedupe_key=?", (dedupe.key(job),)).fetchone()
    job_id = r["id"] if r else None

    contact_id = None
    ct = body.contact
    if ct.name or ct.email or ct.phone or ct.profile_url:
        contact_id = contacts.create(name=ct.name, email=ct.email, phone=ct.phone, profile_url=ct.profile_url,
                                     company=body.company, notes=f"From shared post: {body.role}",
                                     source_text=body.text[:2000])["id"]
    app = tracker.create(job_id=job_id, title=body.role, company=body.company, url=body.apply_url,
                         deadline=body.deadline, source="shared post", contact_id=contact_id)
    if app.get("deadline") != body.deadline and body.deadline:
        app = tracker.update(app["id"], deadline=body.deadline)
    return {"application": app, "contact_id": contact_id, "job_id": job_id}
