"""Auto-apply agent, run on your command ("apply to my top 5 matches").

For each suitable job (match score >= threshold, not applied yet, deadline not passed,
at most 10 per run) the agent:
1. adds it to the tracker,
2. tailors your resume for it (truthful, see tailor.py) and saves the version,
3. picks the channel:
   - EMAIL  — the job came from a post you shared that names a recruiter email:
              writes the application email with the tailored resume attached.
              If you switched on "auto-send" (Profile), it sends right away (max 10/day,
              Gmail send-only); otherwise it waits in Applications → Ready for one-tap send.
   - PORTAL — employer career sites (Greenhouse, Lever, Ashby, SmartRecruiters, aggregators):
              their submit endpoints need the employer's own API key, and bots that fill
              their forms break the sites' terms and hit CAPTCHAs. So the agent builds an
              application kit (tailored PDF + copy-paste answers + apply link); you press
              Submit on the site and tap "Mark applied".
Nothing is ever sent to an address JobPilot guessed, and no fact is invented.
"""
from __future__ import annotations

import json
from typing import Any

from . import contacts, db, drafts, jobs as jobsmod, matching, profile as profmod, tailor, tracker

MAX_PER_RUN = 10
DEFAULT_MIN_SCORE = 55


def auto_send_enabled() -> bool:
    return db.setting("auto_send") == "1"


def candidates(min_score: int = DEFAULT_MIN_SCORE) -> list[tuple[dict, dict]]:
    today = tracker.today().isoformat()
    with db.get() as c:
        done = {r[0] for r in c.execute("SELECT job_id FROM applications WHERE job_id IS NOT NULL AND status != 'saved'")}
    out = []
    for j in jobsmod.all_active():
        if j["id"] in done or (j.get("deadline") and j["deadline"][:10] < today):
            continue
        m = matching.score(j)
        if m["score"] >= min_score:
            out.append((j, m))
    out.sort(key=lambda t: -t[1]["score"])
    return out


def _kit(job: dict, version_id: int) -> dict[str, Any]:
    p = profmod.get()
    e = p.get("education") or {}
    m = matching.score(job)
    why = (f"I'm a {e.get('degree') or 'B.Tech'} {e.get('branch') or ''} student"
           + (f" at {e['college']}" if e.get("college") else "")
           + (f" and I have worked with {', '.join(m['matched_skills'][:4])}" if m["matched_skills"] else "")
           + (f"; for example: {p['projects'][0]}" if p.get("projects") else "") + ".").replace("  ", " ")
    return {"channel": "portal", "apply_url": job.get("url", ""), "resume_pdf": f"/api/resume/versions/{version_id}/pdf",
            "answers": {"Full name": p.get("name", ""), "Email": p.get("email", ""), "Phone": p.get("phone", ""),
                        "College": e.get("college", ""), "Degree": f"{e.get('degree', '')} {e.get('branch', '')}".strip(),
                        "Graduation year": e.get("grad_year", ""), "CGPA": e.get("cgpa", ""),
                        "LinkedIn / GitHub / Portfolio": ", ".join(p.get("links") or []),
                        "Why are you a good fit?": why}}


def run(n: int = 5, min_score: int = DEFAULT_MIN_SCORE, send: bool | None = None) -> dict[str, Any]:
    n = max(1, min(int(n), MAX_PER_RUN))
    send = auto_send_enabled() if send is None else send
    picked = candidates(min_score)[:n]
    results = []
    for job, m in picked:
        app = tracker.create(job_id=job["id"])
        version = tailor.tailor(job)
        item: dict[str, Any] = {"application_id": app["id"], "job_id": job["id"], "title": job["title"],
                                "company": job["company"], "score": m["score"], "resume_version_id": version["id"],
                                "changes": version["changes"], "missing_skills": version["missing_skills"]}
        contact = contacts.get(app["contact_id"]) if app.get("contact_id") else None
        if contact and contact.get("email"):
            tracker.update(app["id"], resume_version_id=version["id"], kit=json.dumps({"channel": "email"}))
            d = drafts.create("application", app["id"], contact["id"])
            item.update(channel="email", draft_id=d["id"], to=d["to_email"])
            if send:
                try:
                    d = drafts.send(d["id"])
                    item["result"] = "sent" if d["status"] == "sent" else "simulated (Gmail not connected)"
                except ValueError as e:
                    item["result"] = f"waiting for you: {e}"
            else:
                item["result"] = "email ready — review and tap Send"
        else:
            kit = _kit(job, version["id"])
            tracker.update(app["id"], resume_version_id=version["id"], kit=json.dumps(kit))
            item.update(channel="portal", result="kit ready — open the link, paste answers, submit, then Mark applied",
                        apply_url=kit["apply_url"])
        results.append(item)
    return {"count": len(results), "min_score": min_score, "auto_send": send, "sent_today": drafts.sent_today(),
            "daily_cap": drafts.DAILY_CAP, "results": results}
