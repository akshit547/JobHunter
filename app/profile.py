"""Profile persistence (single user, single row)."""
from __future__ import annotations

import json
from typing import Any

from . import db, llm, resume, skills


def get() -> dict[str, Any]:
    with db.get() as c:
        r = c.execute("SELECT data, resume_text, resume_file, updated_at FROM profile WHERE id=1").fetchone()
    if not r:
        p = resume.default_profile()
        return {**p, "_resume_loaded": False, "_updated_at": None}
    p = {**resume.default_profile(), **json.loads(r["data"])}
    p["_resume_loaded"] = bool(r["resume_text"])
    p["_resume_file"] = r["resume_file"]
    p["_updated_at"] = r["updated_at"]
    return p


def resume_text() -> str:
    with db.get() as c:
        r = c.execute("SELECT resume_text FROM profile WHERE id=1").fetchone()
    return r["resume_text"] if r else ""


def save(data: dict[str, Any], resume_text: str | None = None, resume_file: str | None = None) -> dict[str, Any]:
    clean = {k: v for k, v in data.items() if not k.startswith("_")}
    clean["skills"] = skills.normalize(clean.get("skills") or [])
    with db.get() as c:
        exists = c.execute("SELECT 1 FROM profile WHERE id=1").fetchone()
        if exists:
            c.execute("UPDATE profile SET data=?, updated_at=datetime('now') WHERE id=1", (db.dumps(clean),))
            if resume_text is not None:
                c.execute("UPDATE profile SET resume_text=?, resume_file=? WHERE id=1", (resume_text, resume_file or ""))
        else:
            c.execute("INSERT INTO profile (id, data, resume_text, resume_file) VALUES (1, ?, ?, ?)",
                      (db.dumps(clean), resume_text or "", resume_file or ""))
    # profile changed -> cached match scores are stale
    from . import matching
    matching.invalidate_profile_cache()
    return get()


def ingest_resume(pdf_bytes: bytes, filename: str) -> dict[str, Any]:
    text = resume.extract_text(pdf_bytes)
    if len(text) < 50:
        raise ValueError("Could not read text from this PDF (is it a scanned image?). Fill the profile by hand instead.")
    parsed = resume.parse(text)
    refined = _llm_refine(text)
    if refined:
        parsed = resume.merge_into(parsed, refined)  # regex values first, LLM only fills gaps
    current = get()
    merged = resume.merge_into(current, parsed)
    return save(merged, resume_text=text, resume_file=filename)


def _llm_refine(text: str) -> dict[str, Any] | None:
    out = llm.extract_json(
        "Extract this resume into JSON with keys: name, email, phone, headline, "
        "education {college, degree, branch, grad_year, cgpa}, skills [list], projects [one line each], "
        "experience [one line each], certifications [list], achievements [list]. "
        "Copy facts exactly; do not add anything.\n\nRESUME:\n" + text[:12000]
    )
    if not out:
        return None
    # keep only known keys with the right types
    base = resume.default_profile()
    safe: dict[str, Any] = {}
    for k, v in out.items():
        if k in base and k != "preferences" and type(v) is type(base[k]):
            safe[k] = v
    # LLM skills must actually appear in the resume text (no hallucinated skills)
    if "skills" in safe:
        low = text.lower()
        safe["skills"] = [s for s in safe["skills"] if isinstance(s, str) and s.lower() in low]
    return safe
