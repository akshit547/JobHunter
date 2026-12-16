"""Application tracker: a small state machine plus date rules.

Pipeline:  saved -> applied -> oa (online test) -> interview -> offer
                                  any stage  -> rejected
Rules
- moving to "applied" stamps applied_at=today and schedules follow_up_at=today+7
- marking a follow-up done pushes follow_up_at another 7 days
- offer / rejected clear the follow-up
- reminders(): deadlines in the next 3 days (or missed in the last 2) for jobs not yet
  applied, and follow-ups that are due
Every change is written to `events` so the history is visible.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from . import db

STATUSES = ["saved", "applied", "oa", "interview", "offer", "rejected"]
ACTIVE = {"applied", "oa", "interview"}
FOLLOW_UP_DAYS = 7
DEADLINE_WINDOW = 3
EDITABLE = {"title", "company", "url", "status", "deadline", "applied_at", "follow_up_at", "notes", "source", "contact_id",
            "resume_version_id", "replied_at", "kit"}


def today() -> dt.date:
    return dt.date.today()


def _iso(d: dt.date) -> str:
    return d.isoformat()


def _event(c, app_id: int, kind: str, detail: str = "") -> None:
    c.execute("INSERT INTO events (application_id, kind, detail) VALUES (?,?,?)", (app_id, kind, detail))


def get(app_id: int) -> dict[str, Any] | None:
    with db.get() as c:
        a = db.row(c.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone())
        if a:
            a["events"] = db.rows(c.execute("SELECT kind, detail, at FROM events WHERE application_id=? ORDER BY id", (app_id,)))
    return a


def list_all() -> list[dict[str, Any]]:
    with db.get() as c:
        return db.rows(c.execute(
            "SELECT * FROM applications ORDER BY CASE status WHEN 'offer' THEN 0 WHEN 'interview' THEN 1 WHEN 'oa' THEN 2 "
            "WHEN 'applied' THEN 3 WHEN 'saved' THEN 4 ELSE 5 END, COALESCE(NULLIF(deadline,''),'9999'), updated_at DESC"))


def counts() -> dict[str, int]:
    with db.get() as c:
        rs = c.execute("SELECT status, COUNT(*) n FROM applications GROUP BY status").fetchall()
    return {s: 0 for s in STATUSES} | {r["status"]: r["n"] for r in rs}


def create(job_id: int | None = None, **fields) -> dict[str, Any]:
    data = {k: v for k, v in fields.items() if k in EDITABLE and v is not None}
    with db.get() as c:
        if job_id:
            existing = c.execute("SELECT id FROM applications WHERE job_id=?", (job_id,)).fetchone()
            if existing:
                return get(existing["id"])  # saving twice is a no-op
            j = c.execute("SELECT title, company, url, deadline, source FROM jobs WHERE id=?", (job_id,)).fetchone()
            if not j:
                raise ValueError("job not found")
            for k in ("title", "company", "url", "deadline", "source"):
                data.setdefault(k, j[k])
        if not data.get("title") or not data.get("company"):
            raise ValueError("title and company are required")
        status = data.get("status") or "saved"
        if status not in STATUSES:
            raise ValueError(f"unknown status {status}")
        data["status"] = status
        if status in ACTIVE:
            data.setdefault("applied_at", _iso(today()))
            data.setdefault("follow_up_at", _iso(today() + dt.timedelta(days=FOLLOW_UP_DAYS)))
        cols = ["job_id", *data]
        cur = c.execute(f"INSERT INTO applications ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        [job_id, *data.values()])
        _event(c, cur.lastrowid, "created", status)
        new_id = cur.lastrowid
    return get(new_id)


def update(app_id: int, **fields) -> dict[str, Any]:
    cur = get(app_id)
    if not cur:
        raise KeyError(app_id)
    data = {k: v for k, v in fields.items() if k in EDITABLE and v is not None}
    new_status = data.get("status")
    if new_status and new_status not in STATUSES:
        raise ValueError(f"unknown status {new_status}")
    with db.get() as c:
        if new_status and new_status != cur["status"]:
            if new_status == "applied" or (new_status in ACTIVE and not cur["applied_at"]):
                data.setdefault("applied_at", cur["applied_at"] or _iso(today()))
            if new_status in ACTIVE and "follow_up_at" not in fields:
                data["follow_up_at"] = _iso(today() + dt.timedelta(days=FOLLOW_UP_DAYS))
            if new_status in ("offer", "rejected"):
                data["follow_up_at"] = ""
            _event(c, app_id, "status", f"{cur['status']} → {new_status}")
        if data:
            sets = ", ".join(f"{k}=?" for k in data)
            c.execute(f"UPDATE applications SET {sets}, updated_at=datetime('now') WHERE id=?", [*data.values(), app_id])
    return get(app_id)


def followed_up(app_id: int) -> dict[str, Any]:
    if not get(app_id):
        raise KeyError(app_id)
    with db.get() as c:
        nxt = _iso(today() + dt.timedelta(days=FOLLOW_UP_DAYS))
        c.execute("UPDATE applications SET follow_up_at=?, updated_at=datetime('now') WHERE id=?", (nxt, app_id))
        _event(c, app_id, "followed_up", f"next {nxt}")
    return get(app_id)


def delete(app_id: int) -> None:
    with db.get() as c:
        c.execute("DELETE FROM applications WHERE id=?", (app_id,))


def reminders() -> dict[str, list[dict[str, Any]]]:
    t = today()
    lo, hi = _iso(t - dt.timedelta(days=2)), _iso(t + dt.timedelta(days=DEADLINE_WINDOW))
    with db.get() as c:
        deadlines = db.rows(c.execute(
            "SELECT * FROM applications WHERE status='saved' AND deadline != '' AND substr(deadline,1,10) BETWEEN ? AND ? "
            "ORDER BY deadline", (lo, hi)))
        follow = db.rows(c.execute(
            "SELECT * FROM applications WHERE status IN ('applied','oa','interview') AND follow_up_at != '' "
            "AND substr(follow_up_at,1,10) <= ? ORDER BY follow_up_at", (_iso(t),)))
    return {"deadlines": deadlines, "follow_ups": follow}
