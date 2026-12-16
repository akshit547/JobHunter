"""Deduplication: the same opening often appears on the employer's ATS *and*
on several aggregators. We build a fuzzy key from normalised company + title +
city; on a collision the higher-priority source wins (direct ATS > aggregator)
and the other sources are remembered in `also_on`.
"""
from __future__ import annotations

import re

from .filters import INDIA_RE

COMPANY_SUFFIX = re.compile(
    r"\b(private|pvt|limited|ltd|inc|llc|llp|corp|corporation|co|technologies|technology|tech|software|solutions|"
    r"services|india|global|group|labs|hq)\b\.?", re.I)
PRIORITY = {"greenhouse": 0, "lever": 0, "ashby": 0, "smartrecruiters": 0, "share": 1,
            "adzuna": 2, "himalayas": 2, "remotive": 2, "jobicy": 2, "jooble": 3}


def norm_company(c: str) -> str:
    c = COMPANY_SUFFIX.sub(" ", c.lower())
    return re.sub(r"[^a-z0-9]+", "", c)


TITLE_DROP = {"remote", "hybrid", "onsite", "on", "site", "india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai",
              "chennai", "gurugram", "gurgaon", "noida", "delhi", "the", "a", "and", "of", "for", "to", "in", "at", "with"}


def norm_title(t: str) -> str:
    """Order-insensitive token set: 'SWE Intern - Backend' == 'Software Engineer Intern (Backend)'."""
    t = t.lower().replace("internship", "intern")
    t = re.sub(r"\bsde\b|\bswe\b|software development engineer", "software engineer", t)
    toks = re.sub(r"[^a-z0-9+#]+", " ", t).split()
    toks = [x for x in toks if x not in TITLE_DROP and not re.fullmatch(r"20\d\d", x)]
    return " ".join(sorted(set(toks)))


def city(location: str, remote: bool) -> str:
    m = INDIA_RE.search(location or "")
    if m:
        c = m.group(1).lower()
        return {"bangalore": "bengaluru", "gurgaon": "gurugram", "new delhi": "delhi"}.get(c, c)
    return "remote" if remote or "remote" in (location or "").lower() else ""


def key(job: dict) -> str:
    return f"{norm_company(job['company'])}|{norm_title(job['title'])}|{city(job.get('location', ''), job.get('remote', False))}"


def priority(source: str) -> int:
    return PRIORITY.get(source, 5)


def dedupe(jobs: list[dict]) -> list[dict]:
    """In-memory dedupe of one fetch batch (DB-level upsert handles cross-run dupes)."""
    best: dict[str, dict] = {}
    for j in jobs:
        k = key(j)
        j.setdefault("also_on", [])
        cur = best.get(k)
        if cur is None:
            best[k] = j
            continue
        winner, loser = (j, cur) if priority(j["source"]) < priority(cur["source"]) else (cur, j)
        winner["also_on"] = sorted(set(winner.get("also_on", []) + loser.get("also_on", []) + [loser["source"]]) - {winner["source"]})
        if not winner.get("deadline") and loser.get("deadline"):
            winner["deadline"] = loser["deadline"]
        if not winner.get("salary") and loser.get("salary"):
            winner["salary"] = loser["salary"]
        best[k] = winner
    return list(best.values())
