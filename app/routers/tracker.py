from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import contacts, tracker

router = APIRouter(prefix="/api", tags=["tracker"])


class AppIn(BaseModel):
    job_id: Optional[int] = None
    title: Optional[str] = None
    company: Optional[str] = None
    url: Optional[str] = None
    status: Optional[str] = None
    deadline: Optional[str] = None
    applied_at: Optional[str] = None
    follow_up_at: Optional[str] = None
    notes: Optional[str] = None
    source: Optional[str] = None
    contact_id: Optional[int] = None


class ContactIn(BaseModel):
    name: Optional[str] = None
    company: Optional[str] = None
    role: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    profile_url: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None


def _fields(m: BaseModel) -> dict:
    return {k: v for k, v in m.model_dump().items() if v is not None}


@router.get("/applications")
def list_apps() -> dict[str, Any]:
    return {"applications": tracker.list_all(), "counts": tracker.counts(), "statuses": tracker.STATUSES}


@router.get("/applications/reminders")
def reminders() -> dict[str, Any]:
    from .. import prep
    return {**tracker.reminders(), "drives": prep.drive_reminders()}


@router.post("/applications")
def create_app(body: AppIn) -> dict[str, Any]:
    f = _fields(body)
    try:
        return tracker.create(job_id=f.pop("job_id", None), **f)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/applications/{app_id}")
def get_app(app_id: int) -> dict[str, Any]:
    a = tracker.get(app_id)
    if not a:
        raise HTTPException(404, "not found")
    return a


@router.patch("/applications/{app_id}")
def update_app(app_id: int, body: AppIn) -> dict[str, Any]:
    f = _fields(body)
    f.pop("job_id", None)
    try:
        return tracker.update(app_id, **f)
    except KeyError:
        raise HTTPException(404, "not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.post("/applications/{app_id}/followed-up")
def followed_up(app_id: int) -> dict[str, Any]:
    try:
        return tracker.followed_up(app_id)
    except KeyError:
        raise HTTPException(404, "not found")


@router.post("/applications/{app_id}/replied")
def replied(app_id: int) -> dict[str, Any]:
    """'Got a reply' — feeds the reply-rate stats (Gmail is send-only, so replies are marked by you)."""
    import datetime as dt
    try:
        return tracker.update(app_id, replied_at=dt.date.today().isoformat())
    except KeyError:
        raise HTTPException(404, "not found")


@router.delete("/applications/{app_id}")
def delete_app(app_id: int) -> dict[str, bool]:
    tracker.delete(app_id)
    return {"ok": True}


@router.get("/contacts")
def list_contacts() -> dict[str, Any]:
    return {"contacts": contacts.list_all()}


@router.post("/contacts")
def create_contact(body: ContactIn) -> dict[str, Any]:
    try:
        return contacts.create(**_fields(body))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.patch("/contacts/{cid}")
def update_contact(cid: int, body: ContactIn) -> dict[str, Any]:
    try:
        return contacts.update(cid, **_fields(body))
    except KeyError:
        raise HTTPException(404, "not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.delete("/contacts/{cid}")
def delete_contact(cid: int) -> dict[str, bool]:
    contacts.delete(cid)
    return {"ok": True}
