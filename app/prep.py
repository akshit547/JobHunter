"""Prep tab: interview topics, DSA practice log, campus drives.

Interview topics are a curated syllabus per role track (what Indian campus and
off-campus interviews for that track typically cover) plus the skills the job
description itself mentions. We don't claim to know a company's actual questions.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from typing import Any

from . import db, profile as profmod, skills as skillmod, tracker

TRACKS: dict[str, dict[str, Any]] = {
    "sde": {"match": r"software|sde|swe|developer|backend|full ?stack|engineer",
            "topics": ["Arrays, strings, hashing", "Two pointers & sliding window", "Linked lists, stacks, queues",
                       "Trees & BST, recursion", "Graphs: BFS/DFS, shortest paths", "Dynamic programming (1D/2D)",
                       "Binary search on answer", "OOP: SOLID, design a parking lot / library", "DBMS: normalisation, joins, indexing, transactions",
                       "Operating systems: processes, threads, deadlock, paging", "Computer networks: TCP/UDP, HTTP, DNS",
                       "Explain your projects end-to-end (design, trade-offs, what you'd change)"]},
    "frontend": {"match": r"front ?end|ui|react|web developer",
                 "topics": ["JavaScript: closures, event loop, promises", "DOM, events, browser rendering", "React: state, hooks, rendering",
                            "CSS layout: flexbox, grid, responsive design", "Web performance & accessibility basics", "Build a small UI component live"]},
    "data": {"match": r"data|analyst|analytics|business intelligence|bi\b",
             "topics": ["SQL: joins, GROUP BY, window functions", "Statistics: distributions, hypothesis tests, A/B tests",
                        "Pandas: groupby, merge, cleaning", "Excel / dashboards (Power BI, Tableau)", "Product metrics & case questions",
                        "Explain an analysis you did and what decision it changed"]},
    "ml": {"match": r"machine learning|ml\b|ai\b|data scien|deep learning|nlp|vision",
           "topics": ["Bias-variance, overfitting, regularisation", "Linear/logistic regression, trees, ensembles",
                      "Evaluation: precision/recall, ROC-AUC, cross-validation", "Neural nets, backprop, CNN/RNN/transformers basics",
                      "Feature engineering & data leakage", "Python + NumPy coding round", "Walk through an ML project end-to-end"]},
    "devops": {"match": r"devops|sre|cloud|infrastructure|platform",
               "topics": ["Linux commands, processes, permissions", "Networking: DNS, load balancers, TLS", "Docker & Kubernetes basics",
                          "CI/CD pipelines", "AWS/GCP core services", "Monitoring & incident handling"]},
    "qa": {"match": r"qa|test|quality",
           "topics": ["Test case design, boundary values", "Manual vs automation testing", "Selenium / test frameworks",
                      "API testing (Postman, REST)", "Bug life cycle & reporting"]},
}
GENERAL = ["Tell me about yourself (60–90 s)", "Why this company / role?", "A challenge you faced and how you handled it"]


def track_for(text: str) -> str:
    t = text.lower()
    for name in ("ml", "data", "frontend", "devops", "qa", "sde"):
        if re.search(TRACKS[name]["match"], t):
            return name
    return "sde"


def topics_for(title: str, description: str = "") -> dict[str, Any]:
    tr = track_for(title)
    sk = [s for s in skillmod.extract(f"{title}\n{description}") if s not in skillmod.SOFT]
    have = {s.lower() for s in profmod.get().get("skills") or []}
    return {"track": tr, "topics": TRACKS[tr]["topics"],
            "job_skills": [{"skill": s, "have": s.lower() in have} for s in sk], "general": GENERAL}


def overview() -> list[dict[str, Any]]:
    """Topics for every application that is at the test/interview stage."""
    from . import jobs as jobsmod
    out = []
    for a in tracker.list_all():
        if a["status"] not in ("oa", "interview"):
            continue
        j = jobsmod.get(a["job_id"]) if a.get("job_id") else None
        out.append({"application_id": a["id"], "title": a["title"], "company": a["company"], "status": a["status"],
                    **topics_for(a["title"], (j or {}).get("description", ""))})
    return out


# --- DSA log -----------------------------------------------------------------
DSA_FIELDS = {"title", "url", "topic", "difficulty", "status", "notes", "solved_on"}


def dsa_add(**f) -> dict[str, Any]:
    data = {k: v for k, v in f.items() if k in DSA_FIELDS and v not in (None, "")}
    if not data.get("title"):
        raise ValueError("title required")
    with db.get() as c:
        cur = c.execute(f"INSERT INTO dsa_log ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})", list(data.values()))
        rid = cur.lastrowid
        return db.row(c.execute("SELECT * FROM dsa_log WHERE id=?", (rid,)).fetchone())


def dsa_delete(rid: int) -> None:
    with db.get() as c:
        c.execute("DELETE FROM dsa_log WHERE id=?", (rid,))


def dsa_list() -> list[dict[str, Any]]:
    with db.get() as c:
        return db.rows(c.execute("SELECT * FROM dsa_log ORDER BY solved_on DESC, id DESC"))


def dsa_stats() -> dict[str, Any]:
    rows = dsa_list()
    by_topic: dict[str, int] = {}
    by_diff: dict[str, int] = {}
    days = set()
    for r in rows:
        if r["status"] == "solved":
            by_topic[r["topic"] or "Other"] = by_topic.get(r["topic"] or "Other", 0) + 1
            by_diff[r["difficulty"]] = by_diff.get(r["difficulty"], 0) + 1
            days.add(r["solved_on"][:10])
    today = tracker.today()
    streak, d = 0, today if today.isoformat() in days else today - dt.timedelta(days=1)
    while d.isoformat() in days:
        streak += 1
        d -= dt.timedelta(days=1)
    week = sum(1 for r in rows if r["status"] == "solved" and r["solved_on"][:10] >= (today - dt.timedelta(days=6)).isoformat())
    revisit = [r for r in rows if r["status"] == "revisit"]
    return {"total": sum(by_topic.values()), "streak": streak, "last_7_days": week, "by_topic": by_topic,
            "by_difficulty": by_diff, "revisit": revisit[:10]}


# --- Campus drives -------------------------------------------------------------
DRIVE_FIELDS = {"company", "role", "drive_date", "register_by", "ctc", "min_cgpa", "branches", "status", "notes"}


def drive_save(rid: int | None = None, **f) -> dict[str, Any]:
    data = {k: v for k, v in f.items() if k in DRIVE_FIELDS and v is not None}
    if "min_cgpa" in data:
        data["min_cgpa"] = float(data["min_cgpa"]) if str(data["min_cgpa"]).strip() else None
    with db.get() as c:
        if rid:
            c.execute(f"UPDATE drives SET {', '.join(f'{k}=?' for k in data)} WHERE id=?", [*data.values(), rid])
        else:
            if not data.get("company"):
                raise ValueError("company required")
            rid = c.execute(f"INSERT INTO drives ({', '.join(data)}) VALUES ({', '.join('?' * len(data))})",
                            list(data.values())).lastrowid
    return next(d for d in drives() if d["id"] == rid)


def drive_delete(rid: int) -> None:
    with db.get() as c:
        c.execute("DELETE FROM drives WHERE id=?", (rid,))


def eligibility(d: dict[str, Any], p: dict[str, Any]) -> tuple[bool | None, str]:
    e = p.get("education") or {}
    reasons = []
    ok: bool | None = True
    try:
        cg = float(e.get("cgpa") or "nan")
    except ValueError:
        cg = float("nan")
    if d.get("min_cgpa") is not None:
        if cg != cg:  # NaN: unknown
            ok, reasons = None, ["add your CGPA in Profile to check"]
        elif cg < d["min_cgpa"]:
            ok = False
            reasons.append(f"needs CGPA {d['min_cgpa']}, you have {cg}")
    br = [b.strip().lower() for b in (d.get("branches") or "").split(",") if b.strip()]
    mine = (e.get("branch") or "").lower()
    aliases = {"it": "information technology", "cse": "computer science", "ece": "electronics"}
    if br and mine and not any(aliases.get(b, b) in mine or b in mine for b in br):
        ok = False
        reasons.append(f"open to {d['branches']} only")
    return ok, "; ".join(reasons) or ("eligible" if ok else "")


def drives() -> list[dict[str, Any]]:
    p = profmod.get()
    with db.get() as c:
        rows = db.rows(c.execute("SELECT * FROM drives ORDER BY COALESCE(NULLIF(register_by,''), drive_date, '9999')"))
    for r in rows:
        r["eligible"], r["eligibility_note"] = eligibility(r, p)
    return rows


def drive_reminders() -> list[dict[str, Any]]:
    t = tracker.today()
    lo, hi = t.isoformat(), (t + dt.timedelta(days=3)).isoformat()
    return [d for d in drives() if d["status"] == "upcoming" and d["eligible"] is not False and
            ((d["register_by"] and lo <= d["register_by"][:10] <= hi) or (d["drive_date"] and lo <= d["drive_date"][:10] <= hi))]
