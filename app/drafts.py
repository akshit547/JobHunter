"""Application and referral email drafts + the guarded send path.

Drafts are built from templates filled with profile facts. An LLM (if set) may
polish the wording, but the polished text must pass truthguard (allowing only the
job's title/company and the recipient's name as extra facts) or the template stays.

Sending rules (enforced here, not just in the UI):
- max DAILY_CAP (10) emails per calendar day, counting simulated sends
- recipient must be an email address JobPilot got from a post you shared or a contact
  you added — never guessed or scraped
- each send is one explicit action: the Send button, or the auto-apply command with
  the "auto-send" switch that you turned on yourself
- no Gmail connected → "simulated": written to data/outbox/*.eml and labelled NOT SENT
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from . import config, contacts, db, gmail, llm, matching, profile as profmod, tailor, tracker, truthguard

DAILY_CAP = 10
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")


def _first_name(name: str) -> str:
    return (name or "").split()[0] if name and name.split() else ""


def _facts(p: dict[str, Any]) -> dict[str, str]:
    e = p.get("education") or {}
    return {"name": p.get("name") or "", "degree": e.get("degree") or "B.Tech", "branch": e.get("branch") or "",
            "college": e.get("college") or "", "year": e.get("grad_year") or "", "phone": p.get("phone") or "",
            "links": " | ".join(p.get("links") or [])}


def _intro(f: dict[str, str]) -> str:
    s = f"I'm {f['name'] or 'a student'}, a {f['degree']} {f['branch']} student".replace("  ", " ")
    if f["college"]:
        s += f" at {f['college']}"
    if f["year"]:
        s += f" (graduating {f['year']})"
    return s + "."


def _signature(f: dict[str, str]) -> str:
    return "\n".join(x for x in [f["name"], f["phone"], f["links"]] if x)


def application_text(job: dict[str, Any], version: dict[str, Any] | None, recipient: str = "") -> tuple[str, str]:
    p = version["content"] if version else profmod.get()
    f = _facts(p)
    m = matching.score(job)
    proj = (p.get("projects") or [""])[0]
    exp = (p.get("experience") or [""])[0]
    lines = [f"Hi {_first_name(recipient) or 'Hiring Team'},", "",
             f"{_intro(f)} I'd like to apply for the {job['title']} role at {job['company']}.", ""]
    if m["matched_skills"]:
        lines.append(f"The role mentions {', '.join(m['matched_skills'][:5])}, which I have worked with.")
    if exp:
        lines.append(f"Experience: {exp}")
    if proj:
        lines.append(f"Project: {proj}")
    lines += ["", "My resume is attached. I'd be glad to share anything else that helps.", "", "Thank you for your time,",
              _signature(f)]
    subject = f"Application for {job['title']} — {f['name'] or 'B.Tech student'}"
    return subject, "\n".join(lines)


def referral_text(job: dict[str, Any], contact: dict[str, Any]) -> tuple[str, str]:
    p = profmod.get()
    f = _facts(p)
    m = matching.score(job)
    lines = [f"Hi {_first_name(contact.get('name', '')) or 'there'},", "",
             f"{_intro(f)} I came across the {job['title']} opening at {job['company']} and I think it fits my background"
             + (f" ({', '.join(m['matched_skills'][:4])})." if m["matched_skills"] else "."), "",
             "Would you be open to referring me, or pointing me to the right person? I've attached my resume, and I'm happy to "
             "send a short summary you can forward.", ""]
    if job.get("url"):
        lines += [f"Job link: {job['url']}", ""]
    lines += ["Thanks a lot for considering it,", _signature(f)]
    return f"Referral request: {job['title']} at {job['company']}", "\n".join(lines)


def _polish(body: str, job: dict[str, Any], recipient: str) -> str:
    if llm.provider() == "mock":
        return body
    out = llm.complete("Polish this email so it reads naturally and concisely. Keep every fact exactly, add no new facts, "
                       "numbers, skills or claims. Keep the greeting and signature. Reply with the email body only.\n\n" + body,
                       max_tokens=800)
    if not out:
        return body
    source = tailor._source_text(profmod.get()) + "\n" + body
    polished, _ = truthguard.safe(out.strip(), source, body, allow=f"{job['title']} {job['company']} {recipient}")
    return polished


def _job_for_app(app: dict[str, Any]) -> dict[str, Any]:
    from . import jobs as jobsmod
    j = jobsmod.get(app["job_id"]) if app.get("job_id") else None
    return j or {"title": app["title"], "company": app["company"], "url": app.get("url", ""), "description": ""}


def create(kind: str, application_id: int, contact_id: int | None = None, to_email: str = "") -> dict[str, Any]:
    app = tracker.get(application_id)
    if not app:
        raise KeyError(application_id)
    job = _job_for_app(app)
    contact = contacts.get(contact_id or app.get("contact_id") or 0) if (contact_id or app.get("contact_id")) else None
    to = to_email or (contact or {}).get("email", "")
    vid = app.get("resume_version_id")
    version = tailor.get(vid) if vid else None
    if kind == "application":
        subject, body = application_text(job, version, (contact or {}).get("name", ""))
    elif kind == "referral":
        if not contact:
            raise ValueError("a referral needs a contact")
        subject, body = referral_text(job, contact)
    else:
        raise ValueError("kind must be application or referral")
    body = _polish(body, job, (contact or {}).get("name", ""))
    with db.get() as c:
        cur = c.execute("INSERT INTO drafts (kind, application_id, contact_id, to_email, subject, body, resume_version_id) "
                        "VALUES (?,?,?,?,?,?,?)", (kind, application_id, (contact or {}).get("id"), to, subject, body, vid))
        did = cur.lastrowid
    return get(did)


def get(did: int) -> dict[str, Any] | None:
    with db.get() as c:
        return db.row(c.execute("SELECT * FROM drafts WHERE id=?", (did,)).fetchone())


def list_all(status: str | None = None) -> list[dict[str, Any]]:
    with db.get() as c:
        q = "SELECT d.*, a.title, a.company FROM drafts d LEFT JOIN applications a ON a.id=d.application_id"
        if status:
            return db.rows(c.execute(q + " WHERE d.status=? ORDER BY d.id DESC", (status,)))
        return db.rows(c.execute(q + " ORDER BY d.id DESC"))


def update(did: int, **f) -> dict[str, Any]:
    d = get(did)
    if not d:
        raise KeyError(did)
    if d["status"] not in ("draft", "failed"):
        raise ValueError("already sent")
    data = {k: v for k, v in f.items() if k in ("to_email", "subject", "body") and v is not None}
    if data:
        with db.get() as c:
            c.execute(f"UPDATE drafts SET {', '.join(f'{k}=?' for k in data)} WHERE id=?", [*data.values(), did])
    return get(did)


def sent_today() -> int:
    with db.get() as c:
        return c.execute("SELECT COUNT(*) FROM drafts WHERE status IN ('sent','simulated') AND substr(sent_at,1,10)=?",
                         (tracker.today().isoformat(),)).fetchone()[0]


def send(did: int) -> dict[str, Any]:
    d = get(did)
    if not d:
        raise KeyError(did)
    if d["status"] in ("sent", "simulated"):
        return d
    if not EMAIL_RE.match(d["to_email"] or ""):
        raise ValueError("Add a valid recipient email before sending")
    if sent_today() >= DAILY_CAP:
        raise ValueError(f"Daily limit reached ({DAILY_CAP} emails). Try again tomorrow.")
    pdf, fname = tailor.version_pdf(d["resume_version_id"])
    msg = gmail.build_message(d["to_email"], d["subject"], d["body"], (pdf, fname))
    now = dt.datetime.now().isoformat(timespec="seconds")
    try:
        if gmail.connected():
            mid, status = gmail.send(msg), "sent"
        else:
            out = config.settings.data_dir / "outbox"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"draft-{did}.eml").write_bytes(msg.as_bytes())
            mid, status = f"outbox/draft-{did}.eml", "simulated"
    except Exception as e:
        with db.get() as c:
            c.execute("UPDATE drafts SET status='failed', error=? WHERE id=?", (str(e)[:300], did))
        raise ValueError(f"Send failed: {e}")
    with db.get() as c:
        c.execute("UPDATE drafts SET status=?, sent_at=?, message_id=?, error='' WHERE id=?", (status, now, mid, did))
    if d["kind"] == "application" and d["application_id"]:
        app = tracker.get(d["application_id"])
        if app and app["status"] == "saved":
            tracker.update(d["application_id"], status="applied", resume_version_id=d["resume_version_id"])
    if d["kind"] == "referral" and d["contact_id"]:
        contacts.update(d["contact_id"], status="asked")
    return get(did)
