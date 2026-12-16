from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile

from .. import config, llm, profile

router = APIRouter(prefix="/api/profile", tags=["profile"])

MAX_PDF = 5 * 1024 * 1024


@router.get("")
def get_profile() -> dict[str, Any]:
    return profile.get()


@router.put("")
def put_profile(data: dict[str, Any]) -> dict[str, Any]:
    return profile.save(data)


@router.post("/resume")
async def upload_resume(file: UploadFile = File(...)) -> dict[str, Any]:
    raw = await file.read()
    if len(raw) > MAX_PDF:
        raise HTTPException(413, "PDF too large (max 5 MB)")
    if not raw.startswith(b"%PDF"):
        raise HTTPException(400, "Please upload a PDF file")
    up = config.settings.upload_dir
    up.mkdir(parents=True, exist_ok=True)
    name = "resume.pdf"  # single user: keep only the latest; never the user-supplied path
    (up / name).write_bytes(raw)
    try:
        return profile.ingest_resume(raw, file.filename or name)
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/resume/text")
def resume_text() -> dict[str, str]:
    return {"text": profile.resume_text()}


@router.get("/status")
def status() -> dict[str, Any]:
    return {"llm": llm.status()}
