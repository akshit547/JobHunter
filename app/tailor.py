"""Truthful resume tailoring for one job, with a before/after diff.

What tailoring is allowed to do (all from your own profile):
1. Reorder Skills so the ones the job mentions come first.
2. Reorder Projects / Experience by relevance to the job description.
3. Rewrite the summary from a template that only uses profile facts.
4. Optionally let the LLM re-word a bullet to foreground relevant keywords —
   every re-worded line must pass truthguard.violations() or the original is kept.
What it must never do: add a skill, number, employer, title or project you don't have.
Missing skills are listed as advice ("learn / mention if true"), never inserted.
"""
from __future__ import annotations

import difflib
import io
import json
from typing import Any

from . import db, embeddings, llm, matching, profile as profmod, resume as resmod, skills as skillmod, truthguard


def render_text(p: dict[str, Any]) -> str:
    """Plain-text resume. Base and tailored versions use the same renderer so the diff is meaningful."""
    e = p.get("education") or {}
    lines = [p.get("name") or "Your Name"]
    contact = " | ".join(x for x in [p.get("email"), p.get("phone"), *(p.get("links") or [])] if x)
    if contact:
        lines.append(contact)
    if p.get("headline"):
        lines += ["", "SUMMARY", p["headline"]]
    lines += ["", "EDUCATION", " ".join(x for x in [e.get("degree"), e.get("branch")] if x) +
              (f", {e['college']}" if e.get("college") else "") +
              (f" ({e['grad_year']})" if e.get("grad_year") else "") + (f" — CGPA {e['cgpa']}" if e.get("cgpa") else "")]
    if p.get("skills"):
        lines += ["", "SKILLS", ", ".join(p["skills"])]
    for title, key in (("EXPERIENCE", "experience"), ("PROJECTS", "projects"), ("CERTIFICATIONS", "certifications"),
                       ("ACHIEVEMENTS", "achievements")):
        if p.get(key):
            lines += ["", title] + [f"• {x}" for x in p[key]]
    return "\n".join(lines).strip()


def _source_text(p: dict[str, Any]) -> str:
    return render_text(p) + "\n" + profmod.resume_text()


def _relevance(items: list[str], job_text: str, job_skills: set[str]) -> list[tuple[float, str]]:
    if not items:
        return []
    jv = embeddings.embed([job_text[:3000]])[0]
    iv = embeddings.embed(items)
    out = []
    for item, v in zip(items, iv):
        sk = set(skillmod.extract(item)) & job_skills
        out.append((len(sk) + 2 * embeddings.cosine(jv, v), item))
    return out


def tailor(job: dict[str, Any]) -> dict[str, Any]:
    base = profmod.get()
    p = json.loads(json.dumps({k: v for k, v in base.items() if not k.startswith("_")}))
    job_text = f"{job.get('title', '')}\n{job.get('description', '')}"
    job_skills = set(skillmod.extract(job_text)) - skillmod.SOFT
    source = _source_text(base)
    changes: list[str] = []

    # 1. skills: relevant first (stable order otherwise)
    have = p.get("skills") or []
    front = [s for s in have if s in job_skills]
    if front and have[: len(front)] != front:
        p["skills"] = front + [s for s in have if s not in job_skills]
        changes.append(f"Moved {', '.join(front[:6])} to the front of Skills (the job mentions them)")

    # 2. reorder projects / experience by relevance
    for key, label in (("projects", "Projects"), ("experience", "Experience")):
        items = p.get(key) or []
        if len(items) > 1:
            ranked = [it for _, it in sorted(_relevance(items, job_text, job_skills), key=lambda t: -t[0])]
            if ranked != items:
                p[key] = ranked
                changes.append(f"Reordered {label}: “{ranked[0][:60]}” now first")

    # 3. summary from facts only
    e = p.get("education") or {}
    rel = front[:4] or have[:4]
    if rel or e.get("degree"):
        summary = (f"{e.get('degree') or 'B.Tech'} {e.get('branch') or ''} student"
                   + (f" at {e['college']}" if e.get("college") else "")
                   + (f", graduating {e['grad_year']}" if e.get("grad_year") else "")
                   + (f", with hands-on work in {', '.join(rel)}" if rel else "") + ".").replace("  ", " ")
        if p.get("headline") and p["headline"] not in summary:
            summary = f"{summary} {p['headline']}"
        summary, _ = truthguard.safe(summary, source, p.get("headline", ""))
        if summary != p.get("headline"):
            p["headline"] = summary
            changes.append("Summary rewritten around the job's skills (facts from your profile only)")

    # 4. optional LLM re-wording, guarded line by line
    rejected = []
    if llm.provider() != "mock":
        for key in ("experience", "projects"):
            new_items = []
            for item in p.get(key) or []:
                out = llm.complete(
                    "Rewrite this resume bullet to foreground what matters for the job below. Keep every fact; "
                    "do not add numbers, tools, employers or claims. One line, max 30 words. Reply with the bullet only.\n\n"
                    f"BULLET: {item}\n\nJOB: {job.get('title', '')} — skills mentioned: {', '.join(sorted(job_skills))}",
                    max_tokens=200)
                cand = (out or "").strip().lstrip("•-* ").strip()
                if cand and cand != item:
                    ok, why = truthguard.safe(cand, source, item)
                    if why:
                        rejected.append({"original": item, "rewrite": cand, "reasons": why})
                    elif ok != item:
                        changes.append(f"Re-worded: “{item[:50]}…”")
                    new_items.append(ok)
                else:
                    new_items.append(item)
            p[key] = new_items

    missing = sorted(job_skills - {s for s in have})
    before, after = render_text(base), render_text(p)
    diff = [{"op": ln[0], "line": ln[2:]} for ln in difflib.ndiff(before.splitlines(), after.splitlines()) if ln[0] in " +-"]
    label = f"{job.get('company', '')} — {job.get('title', '')}"[:120]
    with db.get() as c:
        cur = c.execute("INSERT INTO resume_versions (job_id, label, content, text, changes) VALUES (?,?,?,?,?)",
                        (job.get("id"), label, json.dumps(p), after, json.dumps(changes)))
        vid = cur.lastrowid
    return {"id": vid, "label": label, "changes": changes or ["Your resume already fits this job; no changes needed"],
            "missing_skills": missing, "rejected_rewrites": rejected, "diff": diff, "text": after,
            "match_before": matching.score(job)["score"]}


def get(vid: int) -> dict[str, Any] | None:
    with db.get() as c:
        r = db.row(c.execute("SELECT * FROM resume_versions WHERE id=?", (vid,)).fetchone())
    if r:
        r["content"] = json.loads(r["content"])
        r["changes"] = json.loads(r["changes"] or "[]")
    return r


def list_all() -> list[dict[str, Any]]:
    with db.get() as c:
        return db.rows(c.execute("SELECT id, job_id, label, created_at FROM resume_versions ORDER BY id DESC"))


def pdf_bytes(p: dict[str, Any]) -> bytes:
    """Clean one-column A4 PDF of a profile/tailored version (reportlab)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"{p.get('name', 'Resume')} - Resume")
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3, textColor="#0f766e")
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=12.5)
    story = [Paragraph(escape(p.get("name") or "Your Name"), ParagraphStyle("n", parent=ss["Title"], fontSize=17, spaceAfter=2, alignment=0))]
    for i, block in enumerate(render_text(p).split("\n\n")):
        lines = block.splitlines()
        if i == 0:
            if len(lines) > 1:
                story.append(Paragraph(escape(lines[1]), body))
            continue
        story.append(Paragraph(escape(lines[0].title()), h))
        for ln in lines[1:]:
            story.append(Paragraph(escape(ln), body))
    story.append(Spacer(1, 4))
    doc.build(story)
    return buf.getvalue()


def version_pdf(vid: int | None) -> tuple[bytes, str]:
    if not vid:
        p = profmod.get()
        return pdf_bytes(p), "resume.pdf"
    v = get(vid)
    if not v:
        raise KeyError(vid)
    safe_name = "".join(ch for ch in (v["content"].get("name") or "resume") if ch.isalnum() or ch in " _-").strip().replace(" ", "_")
    return pdf_bytes(v["content"]), f"{safe_name or 'resume'}_v{vid}.pdf"
