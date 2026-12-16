"""Match score (0-100) between your profile and a job, with human-readable reasons.

score = 40·skills + 25·semantic + 10·role + 10·level + 10·location + 5·recency

- skills    : matched / (mentioned + 1.5) over the job's detected skills (soft skills
              ignored). The +1.5 prior means a posting that names one skill you have
              doesn't count as a "perfect" match. The rest = missing skills.
- role      : does the job title share a meaningful word with your target roles
              (e.g. "software", "backend", "data")? Stops an HR posting ranking high
              just because it's an internship in your city.
- semantic  : cosine similarity of profile-text and job-text embeddings, rescaled
              to 0..1 with backend-specific bounds (MiniLM and the lite model have
              different typical ranges).
- level     : internship/fresher vs what you said you want.
- location  : preferred city, or remote when you accept remote.
- recency   : fresher postings rank a bit higher.
Every component produces a reason string, so the number is never a black box.
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

import numpy as np

from . import dedupe, embeddings, resume, skills as skillmod

WEIGHTS = {"skills": 40, "semantic": 25, "role": 10, "level": 10, "location": 10, "recency": 5}
SKILL_PRIOR = 1.5
ROLE_GENERIC = {"intern", "internship", "interns", "fresher", "freshers", "role", "roles", "junior", "jr", "associate",
                "trainee", "graduate", "new", "grad", "entry", "level", "i", "1", "and", "or", "the", "of"}
ROLE_SYNONYMS = {"sde": ["software", "engineer", "developer"], "swe": ["software", "engineer"], "developer": ["engineer", "sde"],
                 "engineer": ["developer", "sde"], "ml": ["machine", "learning", "ai"], "ai": ["ml", "machine", "learning"],
                 "backend": ["back", "server", "platform"], "frontend": ["front", "ui", "web"], "fullstack": ["full", "stack"]}


def _role_tokens(text: str) -> set[str]:
    import re
    toks = {t for t in re.findall(r"[a-z0-9+#]+", text.lower()) if t not in ROLE_GENERIC}
    for t in list(toks):
        toks.update(ROLE_SYNONYMS.get(t, []))
    return toks
SEM_BOUNDS = {"st": (0.15, 0.60), "lite": (0.02, 0.25)}
_profile_cache: dict[str, Any] = {}


def invalidate_profile_cache() -> None:
    _profile_cache.clear()


def _profile() -> dict[str, Any]:
    if "p" not in _profile_cache:
        from . import profile as profmod

        p = profmod.get()
        text = resume.profile_text(p)
        has_content = bool(p.get("skills") or p.get("projects") or p.get("experience"))
        _profile_cache["p"] = p
        _profile_cache["skills"] = {s.lower() for s in p.get("skills") or []}
        _profile_cache["vec"] = embeddings.embed([text])[0] if text.strip() else None
        _profile_cache["backend"] = embeddings.backend()
        _profile_cache["has_content"] = has_content
    return _profile_cache


def _sem_scale(cos: float) -> float:
    lo, hi = SEM_BOUNDS["st" if _profile_cache.get("backend", "lite").startswith("st") else "lite"]
    return float(np.clip((cos - lo) / (hi - lo), 0, 1))


def _days_ago(date_s: str) -> int | None:
    try:
        return (dt.date.today() - dt.date.fromisoformat(date_s[:10])).days
    except Exception:
        return None


def score(job: dict[str, Any], vec: np.ndarray | None = None) -> dict[str, Any]:
    P = _profile()
    p = P["p"]
    prefs = p.get("preferences") or {}
    reasons: list[str] = []

    # skills
    job_sk = job.get("skills")
    if isinstance(job_sk, str):
        job_sk = json.loads(job_sk or "[]")
    if job_sk is None:
        job_sk = skillmod.extract(f"{job.get('title', '')}\n{job.get('description', '')}")
    req = [s for s in job_sk if s not in skillmod.SOFT]
    matched = [s for s in req if s.lower() in P["skills"]]
    missing = [s for s in req if s.lower() not in P["skills"]]
    if req:
        # confidence-weighted coverage: 1-of-1 (0.4) should not beat 7-of-8 (0.74)
        s_skill = len(matched) / (len(req) + SKILL_PRIOR)
        if matched:
            reasons.append(f"You have {len(matched)} of {len(req)} skills it mentions ({', '.join(matched[:5])})")
    else:
        s_skill = 0.2
        reasons.append("Posting lists no technical skills")

    # semantic
    s_sem = 0.5
    if P["vec"] is not None:
        if vec is None and job.get("embedding") is not None and job.get("emb_model") == P["backend"]:
            vec = embeddings.from_blob(job["embedding"])
        if vec is None:
            vec = embeddings.embed([f"{job.get('title', '')}. {job.get('company', '')}. {(job.get('description') or '')[:2000]}"])[0]
        cos = embeddings.cosine(P["vec"], vec)
        s_sem = _sem_scale(cos)
        if s_sem >= 0.6:
            reasons.append("Description closely matches your projects and experience")
        elif s_sem >= 0.3:
            reasons.append("Description partly overlaps with your background")

    # role
    targets = prefs.get("roles") or []
    if targets:
        common = _role_tokens(job.get("title", "")) & _role_tokens(" ".join(targets))
        s_role = 1.0 if common else 0.0
        if common:
            reasons.append("Title fits your target roles")
    else:
        s_role = 0.5

    # level
    lv = job.get("level") or ""
    want = set(prefs.get("job_types") or ["internship", "fresher"])
    if lv == "intern" and "internship" in want:
        s_lvl = 1.0
        reasons.append("Internship — what you're looking for")
    elif lv == "entry" and "fresher" in want:
        s_lvl = 1.0
        reasons.append("Entry-level / fresher role")
    else:
        s_lvl = 0.5

    # location
    loc = (job.get("location") or "").lower()
    prefs_loc = [l.lower() for l in prefs.get("locations") or []]
    city = dedupe.city(loc, bool(job.get("remote")))
    alias = {"bangalore": "bengaluru", "gurgaon": "gurugram", "new delhi": "delhi"}
    pref_norm = {alias.get(l, l) for l in prefs_loc}
    if city and city != "remote" and city in pref_norm:
        s_loc = 1.0
        reasons.append(f"In {city.title()}, one of your preferred cities")
    elif (job.get("remote") or city == "remote") and prefs.get("remote_ok", True):
        s_loc = 1.0
        reasons.append("Remote, and you're open to remote")
    elif not prefs_loc:
        s_loc = 0.7
    else:
        s_loc = 0.4

    # recency
    d = _days_ago(job.get("posted_at") or "")
    if d is None:
        s_rec = 0.5
    elif d <= 14:
        s_rec = 1.0
        reasons.append("Posted in the last two weeks" if d > 1 else "Posted in the last day")
    elif d <= 30:
        s_rec = 0.6
    else:
        s_rec = 0.2

    comps = {"skills": s_skill, "semantic": s_sem, "role": s_role, "level": s_lvl, "location": s_loc, "recency": s_rec}
    total = round(sum(WEIGHTS[k] * v for k, v in comps.items()))
    if not P["has_content"]:
        reasons.insert(0, "Upload your resume or add skills in Profile for a personalised score")
    if missing:
        reasons.append(f"Missing: {', '.join(missing[:5])}")
    return {"score": int(total), "reasons": reasons, "matched_skills": matched, "missing_skills": missing,
            "components": {k: round(v, 2) for k, v in comps.items()}}


def score_text(text: str) -> dict[str, Any]:
    from . import filters

    return score({"title": text[:120], "description": text, "level": filters.level(text[:200], description=text)})


def skill_gaps(jobs: list[dict], top: int = 40, limit: int = 12) -> list[dict]:
    ranked = sorted(jobs, key=lambda j: score(j)["score"], reverse=True)[:top]
    counts: dict[str, int] = {}
    for j in ranked:
        for s in score(j)["missing_skills"]:
            counts[s] = counts.get(s, 0) + 1
    return [{"skill": k, "count": v} for k, v in sorted(counts.items(), key=lambda kv: -kv[1])[:limit]]
