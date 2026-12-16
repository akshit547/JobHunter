"""Phase 2 routes: resume tailoring, drafts + Gmail, auto-apply, settings, prep, stats."""
from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .. import autoapply, db, drafts, gmail, jobs, prep, stats, tailor, tracker

router = APIRouter(prefix="/api", tags=["phase2"])


def _404(e):
    raise HTTPException(404, "not found") from e


# --- resume tailoring -------------------------------------------------------
class TailorIn(BaseModel):
    job_id: Optional[int] = None
    application_id: Optional[int] = None


@router.post("/resume/tailor")
def tailor_resume(body: TailorIn) -> dict[str, Any]:
    job_id = body.job_id
    app = None
    if body.application_id:
        app = tracker.get(body.application_id) or _404(KeyError())
        job_id = app.get("job_id")
    job = jobs.get(job_id) if job_id else None
    if not job and app:
        job = {"id": None, "title": app["title"], "company": app["company"], "description": app.get("notes", "")}
    if not job:
        raise HTTPException(404, "job not found")
    out = tailor.tailor(job)
    if app:
        tracker.update(app["id"], resume_version_id=out["id"])
    return out


@router.get("/resume/versions")
def versions() -> dict[str, Any]:
    return {"versions": tailor.list_all()}


@router.get("/resume/versions/{vid}")
def version(vid: int) -> dict[str, Any]:
    return tailor.get(vid) or _404(KeyError())


@router.get("/resume/versions/{vid}/pdf")
def version_pdf(vid: int) -> Response:
    try:
        data, name = tailor.version_pdf(vid)
    except KeyError as e:
        _404(e)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


@router.get("/resume/base/pdf")
def base_pdf() -> Response:
    data, name = tailor.version_pdf(None)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{name}"'})


# --- drafts -----------------------------------------------------------------
class DraftIn(BaseModel):
    kind: str = Field(pattern="^(application|referral)$")
    application_id: int
    contact_id: Optional[int] = None
    to_email: str = ""


class DraftPatch(BaseModel):
    to_email: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None


@router.get("/drafts")
def list_drafts(status: Optional[str] = None) -> dict[str, Any]:
    return {"drafts": drafts.list_all(status), "sent_today": drafts.sent_today(), "daily_cap": drafts.DAILY_CAP,
            "gmail": gmail.connected()}


@router.post("/drafts")
def create_draft(body: DraftIn) -> dict[str, Any]:
    try:
        return drafts.create(body.kind, body.application_id, body.contact_id, body.to_email)
    except KeyError as e:
        _404(e)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.patch("/drafts/{did}")
def patch_draft(did: int, body: DraftPatch) -> dict[str, Any]:
    try:
        return drafts.update(did, **body.model_dump())
    except KeyError as e:
        _404(e)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.post("/drafts/{did}/send")
def send_draft(did: int) -> dict[str, Any]:
    try:
        return drafts.send(did)
    except KeyError as e:
        _404(e)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.delete("/drafts/{did}")
def delete_draft(did: int) -> dict[str, bool]:
    with db.get() as c:
        c.execute("DELETE FROM drafts WHERE id=? AND status IN ('draft','failed')", (did,))
    return {"ok": True}


# --- gmail ------------------------------------------------------------------
@router.get("/gmail/status")
def gmail_status() -> dict[str, Any]:
    return {"configured": gmail.configured(), "connected": gmail.connected(), "redirect_uri": gmail.redirect_uri(),
            "scope": gmail.SCOPE}


@router.get("/gmail/connect")
def gmail_connect():
    if not gmail.configured():
        raise HTTPException(400, "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env first (see README)")
    return RedirectResponse(gmail.auth_url())


@router.get("/gmail/callback", include_in_schema=False)
def gmail_callback(code: str = "", state: str = "", error: str = ""):
    if error:
        return HTMLResponse(f"<p>Gmail not connected: {error}. <a href='/#profile'>Back</a></p>", status_code=400)
    try:
        gmail.handle_callback(code, state)
    except Exception as e:
        return HTMLResponse(f"<p>Gmail connection failed: {str(e)[:200]}. <a href='/#profile'>Back</a></p>", status_code=400)
    return RedirectResponse("/#profile")


@router.post("/gmail/disconnect")
def gmail_disconnect() -> dict[str, bool]:
    gmail.disconnect()
    return {"ok": True}


# --- settings ---------------------------------------------------------------
class SettingsIn(BaseModel):
    auto_send: Optional[bool] = None
    min_score: Optional[int] = Field(default=None, ge=0, le=100)


@router.get("/settings")
def get_settings() -> dict[str, Any]:
    return {"auto_send": autoapply.auto_send_enabled(),
            "min_score": int(db.setting("min_score", str(autoapply.DEFAULT_MIN_SCORE))),
            "daily_cap": drafts.DAILY_CAP, "max_per_run": autoapply.MAX_PER_RUN}


@router.put("/settings")
def put_settings(body: SettingsIn) -> dict[str, Any]:
    if body.auto_send is not None:
        db.set_setting("auto_send", "1" if body.auto_send else "0")
    if body.min_score is not None:
        db.set_setting("min_score", str(body.min_score))
    return get_settings()


# --- auto-apply -------------------------------------------------------------
class AutoApplyIn(BaseModel):
    n: int = Field(default=5, ge=1, le=10)
    min_score: Optional[int] = Field(default=None, ge=0, le=100)
    dry_run: bool = False


@router.post("/autoapply")
def auto_apply(body: AutoApplyIn) -> dict[str, Any]:
    ms = body.min_score if body.min_score is not None else int(db.setting("min_score", str(autoapply.DEFAULT_MIN_SCORE)))
    if body.dry_run:
        c = autoapply.candidates(ms)[: body.n]
        return {"preview": [{"job_id": j["id"], "title": j["title"], "company": j["company"], "score": m["score"]} for j, m in c]}
    return autoapply.run(body.n, ms)


# --- prep -------------------------------------------------------------------
class DsaIn(BaseModel):
    title: str = Field(min_length=1)
    url: str = ""
    topic: str = ""
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard)$")
    status: str = Field(default="solved", pattern="^(solved|revisit|attempted)$")
    notes: str = ""
    solved_on: str = ""


class DriveIn(BaseModel):
    company: Optional[str] = None
    role: Optional[str] = None
    drive_date: Optional[str] = None
    register_by: Optional[str] = None
    ctc: Optional[str] = None
    min_cgpa: Optional[str] = None
    branches: Optional[str] = None
    status: Optional[str] = Field(default=None, pattern="^(upcoming|registered|appeared|selected|rejected|skipped)$")
    notes: Optional[str] = None


@router.get("/prep")
def prep_overview() -> dict[str, Any]:
    return {"interviews": prep.overview(), "dsa": prep.dsa_stats(), "drives": prep.drives(),
            "tracks": {k: v["topics"] for k, v in prep.TRACKS.items()}}


@router.get("/prep/topics")
def prep_topics(title: str, description: str = "") -> dict[str, Any]:
    return prep.topics_for(title, description)


@router.get("/prep/dsa")
def dsa_list() -> dict[str, Any]:
    return {"items": prep.dsa_list(), "stats": prep.dsa_stats()}


@router.post("/prep/dsa")
def dsa_add(body: DsaIn) -> dict[str, Any]:
    return prep.dsa_add(**body.model_dump())


@router.delete("/prep/dsa/{rid}")
def dsa_del(rid: int) -> dict[str, bool]:
    prep.dsa_delete(rid)
    return {"ok": True}


@router.post("/prep/drives")
def drive_add(body: DriveIn) -> dict[str, Any]:
    try:
        return prep.drive_save(None, **body.model_dump())
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.patch("/prep/drives/{rid}")
def drive_patch(rid: int, body: DriveIn) -> dict[str, Any]:
    try:
        return prep.drive_save(rid, **body.model_dump())
    except StopIteration as e:
        _404(e)


@router.delete("/prep/drives/{rid}")
def drive_del(rid: int) -> dict[str, bool]:
    prep.drive_delete(rid)
    return {"ok": True}


# --- stats ------------------------------------------------------------------
@router.get("/stats")
def get_stats() -> dict[str, Any]:
    return stats.compute()
