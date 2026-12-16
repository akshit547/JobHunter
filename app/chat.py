"""Chat search: natural-language request -> filters -> ranked jobs + a reply.

Parsing is deterministic (keyword rules), so it works without an LLM:
- intent  : refresh | tracker | help | search
- filters : level (intern / fresher), remote, city, company, skills, recency
- free text: everything else becomes a semantic query

Ranking = 0.55·match score + 0.45·query relevance, where relevance mixes
embedding similarity with keyword hits in the title. "Matches for me"-style
queries rank by match score alone. If an LLM is configured it writes a short
summary line, grounded only in the jobs returned.
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import db, dedupe, embeddings, filters, jobs as jobsmod, llm, matching, skills as skillmod, tracker

CITY_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "new delhi": "delhi", "ncr": "delhi", "delhi ncr": "delhi"}
GENERIC = re.compile(r"\b(match(es|ing)?|for me|my profile|suit(s|able)?|recommend(ed|ations)?|best|top|good)\b", re.I)
STOP = set("find show me get any some jobs job roles role openings opening positions position for in at with the a an of and or "
           "please looking i want need that which near around based remote internship internships intern interns fresher freshers "
           "entry level new grad graduate this week today recent latest all".split())
SOURCES_ATTRIB = {
    "adzuna": ("Jobs by Adzuna", "https://www.adzuna.in"),
    "remotive": ("Remote jobs from Remotive", "https://remotive.com"),
    "jobicy": ("Remote jobs from Jobicy", "https://jobicy.com"),
    "himalayas": ("Remote jobs from Himalayas", "https://himalayas.app"),
    "jooble": ("Jobs from Jooble", "https://jooble.org"),
}


QUERY_SYNONYMS = {"backend": ["back-end", "server", "api", "sde", "software engineer"], "frontend": ["front-end", "ui", "react", "web"],
                  "fullstack": ["full stack", "full-stack"], "software": ["sde", "developer", "engineer"], "sde": ["software engineer", "developer"],
                  "data": ["analyst", "analytics", "sql"], "ml": ["machine learning", "ai"], "ai": ["machine learning", "ml", "llm"],
                  "devops": ["cloud", "sre", "infrastructure"], "web": ["frontend", "full stack"], "developer": ["engineer", "sde"]}


def parse(message: str) -> dict[str, Any]:
    m = message.lower().strip()
    f: dict[str, Any] = {"intent": "search", "level": None, "remote": False, "city": None, "company": None,
                         "skills": [], "days": None, "generic": bool(GENERIC.search(m)), "text": message}
    am = re.search(r"\b(auto[- ]?apply|apply (?:to|for)\b|apply$|apply (?:me|on my behalf))", m)
    if am and not re.search(r"\b(how|should|can i|tips?)\b", m):
        f["intent"] = "autoapply"
        nm = re.search(r"\b(?:top|best|first)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:jobs?|matches|roles|applications|internships|openings)\b", m)
        f["n"] = min(int(nm.group(1) or nm.group(2)), 10) if nm else (10 if re.search(r"\ball\b", m) else 5)
        sm = re.search(r"(?:above|over|score|>=?)\s*(\d{2})", m)
        f["min_score"] = int(sm.group(1)) if sm else None
        return f
    if re.search(r"\b(stats|statistics|reply rate|how am i doing|analytics)\b", m):
        f["intent"] = "stats"
        return f
    if re.search(r"\b(refresh|update|fetch|reload|sync)\b.*\b(jobs?|listings?|sources?)\b|^refresh\b", m):
        f["intent"] = "refresh"
    elif re.search(r"\b(my applications?|tracker|deadlines?|follow[- ]?ups?|what('s| is) due|status of my)\b", m):
        f["intent"] = "tracker"
    elif re.fullmatch(r"(help|hi|hello|hey|what can you do\??)", m):
        f["intent"] = "help"
    if re.search(r"\bintern(s|ship|ships)?\b|\btrainee\b", m):
        f["level"] = "intern"
    elif re.search(r"\b(fresher|freshers|entry|new grad|graduate|junior|full[- ]time)\b", m):
        f["level"] = "entry"
    f["remote"] = bool(re.search(r"\b(remote|wfh|work from home)\b", m))
    cm = filters.INDIA_RE.search(m)
    if cm and cm.group(1) != "india":
        f["city"] = CITY_ALIASES.get(cm.group(1), cm.group(1))
    if re.search(r"\b(this week|last 7 days|past week|recent|latest|new)\b", m):
        f["days"] = 7
    f["skills"] = skillmod.extract(message)
    # company: any stored company name (without "(…)" / legal suffixes) appearing as words in the message
    with db.get() as c:
        companies = [r[0] for r in c.execute("SELECT DISTINCT company FROM jobs WHERE active=1")]
    best = ""
    for comp in companies:
        base = re.sub(r"\(.*?\)", "", comp).strip().lower()
        if len(base) >= 3 and re.search(r"\b" + re.escape(base) + r"\b", m) and len(base) > len(best):
            best, f["company"] = base, comp
    words = [w for w in re.findall(r"[a-z0-9+#.]+", m) if w not in STOP and len(w) > 1]
    f["keywords"] = words
    f["expanded"] = sorted({syn for w in words for syn in QUERY_SYNONYMS.get(w, [])} - set(words))
    return f


def _passes(j: dict, f: dict) -> bool:
    if f["level"] and j.get("level") != f["level"]:
        return False
    if f["remote"] and not j.get("remote") and "remote" not in (j.get("location") or "").lower():
        return False
    if f["city"]:
        c = dedupe.city(j.get("location") or "", bool(j.get("remote")))
        if c != f["city"] and not (f["remote"] and c == "remote"):
            return False
    if f["company"] and j.get("company") != f["company"]:
        return False
    if f["days"] and j.get("posted_at"):
        d = matching._days_ago(j["posted_at"])
        if d is not None and d > f["days"]:
            return False
    return True


def search(f: dict, limit: int = 8) -> tuple[list[dict], int]:
    rows = [j for j in jobsmod.all_active() if _passes(j, f)]
    if not rows:
        return [], 0
    query_terms = f["keywords"] + [s.lower() for s in f["skills"]]
    qvec = embeddings.embed([f["text"]])[0] if query_terms and not f["generic"] else None
    backend = embeddings.backend()
    scored = []
    for j in rows:
        m = matching.score(j)
        if qvec is not None:
            vec = embeddings.from_blob(j["embedding"]) if j.get("embedding") is not None and j.get("emb_model") == backend else None
            sem = matching._sem_scale(embeddings.cosine(qvec, vec)) if vec is not None else 0.3
            hay = f"{j['title']} {j['company']}".lower()
            body = (j.get("description") or "").lower()
            kw = sum(2 if t in hay else (1 if t in body else 0) for t in query_terms) / (2 * len(query_terms))
            if kw == 0 and f.get("expanded"):  # synonyms count at half weight
                kw = 0.5 * sum(t in hay or t in body for t in f["expanded"]) / len(f["expanded"])
            js = json.loads(j.get("skills") or "[]")
            sk = sum(s in js for s in f["skills"]) / len(f["skills"]) if f["skills"] else kw
            rel = 0.4 * sem + 0.35 * kw + 0.25 * sk
            if kw == 0 and sk == 0 and sem < 0.2:
                continue  # unrelated to what was asked
            rank = 0.55 * m["score"] / 100 + 0.45 * rel
        else:
            rank = m["score"] / 100
        scored.append((rank, j, m))
    scored.sort(key=lambda t: t[0], reverse=True)
    return [{"job": jobsmod.to_api(j), "match": m} for _, j, m in scored[:limit]], len(scored)


def _describe(f: dict) -> str:
    bits = []
    if f["level"]:
        bits.append("internships" if f["level"] == "intern" else "fresher roles")
    if f["skills"]:
        bits.append("with " + ", ".join(f["skills"][:3]))
    if f["company"]:
        bits.append("at " + f["company"])
    if f["city"]:
        bits.append("in " + f["city"].title())
    if f["remote"]:
        bits.append("remote")
    return " ".join(bits) or "roles"


def respond(message: str) -> dict[str, Any]:
    f = parse(message)
    if f["intent"] == "help":
        return {"reply": "Try: “backend internships in Pune”, “remote React fresher roles”, “jobs at Stripe”, "
                         "“matches for me this week”, “apply to my top 5 matches”, “my stats”, “my deadlines”, or paste any hiring post. "
                         "Use 🔄 Refresh jobs to pull the latest listings.", "jobs": []}
    if f["intent"] == "autoapply":
        from . import autoapply
        ms = f["min_score"] if f["min_score"] is not None else int(db.setting("min_score", str(autoapply.DEFAULT_MIN_SCORE)))
        if jobsmod.count() == 0:
            return {"reply": "No jobs stored yet — refresh jobs first, then ask me to apply.", "jobs": []}
        r = autoapply.run(f["n"], ms)
        if not r["count"]:
            return {"reply": f"No new jobs scored {ms}+ for you. Try “apply to top 5 above 45”, refresh jobs, or improve your profile.", "jobs": []}
        lines = [f"Done — prepared {r['count']} application(s) scoring {ms}+, each with a tailored resume:"]
        for it in r["results"]:
            icon = "📧" if it["channel"] == "email" else "🧾"
            lines.append(f"{icon} {it['title']} @ {it['company']} ({it['score']}) — {it['result']}")
        if not r["auto_send"] and any(it["channel"] == "email" for it in r["results"]):
            lines.append("Emails wait for your tap in Applications → Ready. Turn on auto-send in Profile to skip that.")
        lines.append(f"Emails sent today: {r['sent_today']}/{r['daily_cap']}. Portal jobs: open Applications → Ready, use the kit, submit, tap Mark applied.")
        return {"reply": "\n".join(lines), "jobs": [], "autoapply": r}
    if f["intent"] == "stats":
        from . import stats
        st = stats.compute()
        if not st["sent"]:
            return {"reply": "No applications sent yet, so no stats. Apply to a few and mark replies with “Got a reply”.", "jobs": []}
        lines = [f"{st['sent']} sent, {st['replies']} replies ({st['reply_rate']}% reply rate)."]
        for g in st["by_source"][:4]:
            lines.append(f"• {g['name']}: {g['replies']}/{g['sent']} replied ({g['reply_rate']}%){' — small sample' if g['small_sample'] else ''}")
        for g in st["by_resume"]:
            lines.append(f"• {g['name']}: {g['reply_rate']}% reply rate over {g['sent']}")
        return {"reply": "\n".join(lines), "jobs": []}
    if f["intent"] == "refresh":
        from . import ingest
        r = ingest.refresh()
        return {"reply": f"Refreshed. {r['kept']} India-eligible intern/entry jobs stored ({r['new']} new).", "jobs": []}
    if f["intent"] == "tracker":
        rem = tracker.reminders()
        cnt = tracker.counts()
        parts = [f"Tracker: {cnt['saved']} saved, {cnt['applied']} applied, {cnt['oa']} tests, {cnt['interview']} interviews, {cnt['offer']} offers."]
        for a in rem["deadlines"]:
            parts.append(f"⏰ {a['title']} @ {a['company']} — deadline {a['deadline'][:10]}")
        for a in rem["follow_ups"]:
            parts.append(f"📨 Follow up: {a['title']} @ {a['company']} (applied {a['applied_at'][:10]})")
        if len(parts) == 1:
            parts.append("Nothing due right now.")
        return {"reply": "\n".join(parts), "jobs": []}

    if jobsmod.count() == 0:
        return {"reply": "I don't have any jobs stored yet. Tap 🔄 Refresh jobs (or say “refresh jobs”) and ask again.", "jobs": []}
    results, total = search(f)
    if not results:
        reply = f"No {_describe(f)} found in the {jobsmod.count()} stored jobs. Try fewer filters, or refresh jobs."
    else:
        what = _describe(f)
        if total == 1:
            what = re.sub(r"^(internships|fresher roles|roles)", lambda mm: {"internships": "internship", "fresher roles": "fresher role", "roles": "role"}[mm.group(1)], what)
        reply = (f"Found {total} {what}. Here are the top {len(results)}, ranked by fit:" if total > len(results)
                 else f"Found {total} {what}, ranked by fit:")
        summary = _llm_summary(message, results)
        if summary:
            reply += "\n" + summary
    srcs = {r["job"]["source"] for r in results}
    attribution = [{"text": SOURCES_ATTRIB[s][0], "url": SOURCES_ATTRIB[s][1]} for s in sorted(srcs) if s in SOURCES_ATTRIB]
    return {"reply": reply, "jobs": results, "attribution": attribution, "filters": {k: v for k, v in f.items() if k != "text"}}


def _llm_summary(message: str, results: list[dict]) -> str | None:
    if llm.provider() == "mock":
        return None
    brief = "\n".join(f"- {r['job']['title']} at {r['job']['company']} (score {r['match']['score']}, missing: "
                      f"{', '.join(r['match']['missing_skills'][:3]) or 'none'})" for r in results[:5])
    out = llm.complete(f"The user asked: {message!r}. These are the top results:\n{brief}\n\n"
                       "In at most two short sentences, point out the best option and the most useful skill gap. "
                       "Mention only jobs and skills from the list.", max_tokens=300)
    return out.strip() if out else None


def save_history(role: str, content: str, payload: dict | None = None) -> None:
    with db.get() as c:
        c.execute("INSERT INTO chat (role, content, payload) VALUES (?,?,?)", (role, content, json.dumps(payload or {})))
        c.execute("DELETE FROM chat WHERE id NOT IN (SELECT id FROM chat ORDER BY id DESC LIMIT 100)")


def history(limit: int = 40) -> list[dict]:
    with db.get() as c:
        rs = db.rows(c.execute("SELECT role, content, payload, at FROM chat ORDER BY id DESC LIMIT ?", (limit,)))
    for r in rs:
        r["payload"] = json.loads(r["payload"] or "{}")
    return list(reversed(rs))
