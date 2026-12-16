"""Stats: which sources and which resume versions actually get replies.

An application counts as *sent* once it leaves "saved". It counts as a *reply*
if you tapped "Got a reply" (replied_at) or it reached oa / interview / offer /
rejected — a rejection is still a response, silence is not.
Reply rate = replies / sent. Small numbers are flagged so you don't over-read them.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from . import db, tracker

RESPONSE = {"oa", "interview", "offer", "rejected"}
SOURCE_LABEL = {"greenhouse": "Greenhouse (direct)", "lever": "Lever (direct)", "ashby": "Ashby (direct)",
                "smartrecruiters": "SmartRecruiters (direct)", "shared post": "Shared posts", "share": "Shared posts",
                "adzuna": "Adzuna", "jooble": "Jooble", "remotive": "Remotive", "jobicy": "Jobicy", "himalayas": "Himalayas",
                "": "Added by hand"}


def _bucket(rows: list[dict], key) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for r in rows:
        g = groups.setdefault(key(r), {"name": key(r), "sent": 0, "replies": 0, "interviews": 0, "offers": 0})
        g["sent"] += 1
        if r["replied_at"] or r["status"] in RESPONSE:
            g["replies"] += 1
        if r["status"] in ("interview", "offer"):
            g["interviews"] += 1
        if r["status"] == "offer":
            g["offers"] += 1
    out = []
    for g in groups.values():
        g["reply_rate"] = round(100 * g["replies"] / g["sent"]) if g["sent"] else 0
        g["small_sample"] = g["sent"] < 5
        out.append(g)
    return sorted(out, key=lambda g: (-g["reply_rate"], -g["sent"]))


def compute() -> dict[str, Any]:
    with db.get() as c:
        rows = db.rows(c.execute(
            "SELECT a.status, a.source, COALESCE(a.replied_at,'') replied_at, a.applied_at, a.resume_version_id, "
            "COALESCE(v.label, '') vlabel FROM applications a LEFT JOIN resume_versions v ON v.id=a.resume_version_id "
            "WHERE a.status != 'saved'"))
    counts = tracker.counts()
    by_source = _bucket(rows, lambda r: SOURCE_LABEL.get(r["source"] or "", r["source"]))
    by_version = _bucket(rows, lambda r: f"Tailored: {r['vlabel']}" if r["resume_version_id"] else "Base resume")
    # tailored vs base, the comparison that matters most
    tv = _bucket(rows, lambda r: "Tailored resume" if r["resume_version_id"] else "Base resume")
    today = tracker.today()
    weeks = []
    for i in range(7, -1, -1):
        start = today - dt.timedelta(days=today.weekday() + 7 * i)
        end = start + dt.timedelta(days=6)
        n = sum(1 for r in rows if r["applied_at"] and start.isoformat() <= r["applied_at"][:10] <= end.isoformat())
        weeks.append({"week": start.isoformat(), "applied": n})
    sent = len(rows)
    replies = sum(1 for r in rows if r["replied_at"] or r["status"] in RESPONSE)
    return {"funnel": counts, "sent": sent, "replies": replies, "reply_rate": round(100 * replies / sent) if sent else 0,
            "by_source": by_source, "by_resume": tv, "by_version": by_version, "weekly": weeks}
