"""Share to JobPilot: turn a pasted/shared hiring post into structured fields.

Input is only text the user pasted or shared from their phone — JobPilot never
fetches LinkedIn/X pages. Pipeline:
1. Rule-based extraction (regex + small heuristics) — always runs, works offline.
2. Optional LLM pass fills fields the rules missed. Every LLM value is checked
   against the original text (it must appear there) so nothing is invented.
"""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from . import filters, llm, skills

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>()\"']+", re.I)
FREE_MAIL = {"gmail", "yahoo", "outlook", "hotmail", "rediffmail", "proton", "protonmail", "icloud", "live", "ymail"}
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
DEADLINE_CUE = r"(?:deadline|last date(?: to apply)?|apply (?:by|before|till|until)|applications? (?:close|closes|closing)(?: on)?|closing date|due(?: date)?|before|till|until|by)"
DATE_PATTERNS = [
    re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]*" + MON + r"[,\s\-/.]*(\d{4})?", re.I),          # 20th Dec 2026
    re.compile(MON + r"[\s.]*(\d{1,2})(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?", re.I),                    # Dec 20, 2026
    re.compile(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})"),                                          # 20/12/2026 (Indian d/m/y)
    re.compile(r"(\d{4})-(\d{2})-(\d{2})"),                                                         # 2026-12-20
]
ROLE_PATTERNS = [
    re.compile(r"(?:role|position|job title|designation|opening)\s*[:\-–]\s*([^\n|•]{3,80})", re.I),
    re.compile(r"(?:hiring|looking for|seeking|opening for|openings? for|vacancy for|we need)\s+(?:an?\s+|for\s+(?:an?\s+)?|multiple\s+|\d+\s+)?([A-Z][\w+#./&\- ]{2,70}?(?:intern(?:s|ship)?|engineer|developer|analyst|designer|scientist|manager|associate|trainee|sde[- ]?\d?|fresher|executive|consultant)(?:\s+(?:intern(?:s|ship)?|trainees?))?)\b", re.I),
    re.compile(r"\b((?:[A-Z][\w+#./&-]*\s){0,5}(?:Intern(?:ship)?|Engineer|Developer|Analyst|Trainee|SDE[- ]?\d?))\b"),
]
COMPANY_PATTERNS = [
    re.compile(r"(?:company|organi[sz]ation|employer)\s*[:\-–]\s*([^\n|•,]{2,60})", re.I),
    re.compile(r"\b([A-Z][\w&.]*(?:[ ][A-Z][\w&.]*){0,3})[ ]+(?:is|are)[ ]+hiring\b"),
    re.compile(r"\b(?:join|at|@)[ ]+((?:[A-Z][\w&.]*)(?:[ ][A-Z][\w&.]*){0,3})"),
]
CONTACT_NAME_PATTERNS = [
    re.compile(r"(?i:dm|ping|message|reach out to|contact|connect with|email|send (?:your )?(?:resume|cv)s? to)\s*[:\-–]?\s+(?:@)?([A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2})\b"),
    re.compile(r"(?:regards|thanks|cheers|best),?\s*\n\s*([A-Z][a-z]+(?:\s[A-Z][a-z]+){1,2})", re.I),
]
BAD_ENTITY = {"we", "our", "the", "us", "you", "your", "this", "india", "remote", "hiring", "linkedin", "apply", "join", "dm", "team",
              "the team", "hr", "interns", "freshers", "immediate", "urgent", "hybrid", "bangalore", "bengaluru", "pune", "hyderabad"}


def _year_for(month: int, day: int, today: dt.date) -> int:
    y = today.year
    try:
        if dt.date(y, month, day) < today - dt.timedelta(days=7):
            y += 1  # "20 Jan" written in December means next January
    except ValueError:
        pass
    return y


def _parse_date(s: str, today: dt.date) -> dt.date | None:
    for i, pat in enumerate(DATE_PATTERNS):
        m = pat.search(s)
        if not m:
            continue
        try:
            if i == 0:
                d, mon, y = int(m.group(1)), MONTHS[m.group(2)[:3].lower()], m.group(3)
            elif i == 1:
                mon, d, y = MONTHS[m.group(1)[:3].lower()], int(m.group(2)), m.group(3)
            elif i == 2:
                d, mon, y = int(m.group(1)), int(m.group(2)), m.group(3)
                if len(y) == 2:
                    y = "20" + y
            else:
                y, mon, d = m.group(1), int(m.group(2)), int(m.group(3))
            year = int(y) if y else _year_for(mon, d, today)
            return dt.date(year, mon, d)
        except (ValueError, KeyError):
            continue
    return None


def find_deadline(text: str, today: dt.date | None = None) -> str:
    today = today or dt.date.today()
    # prefer a date that follows a deadline cue word
    for m in re.finditer(DEADLINE_CUE + r"\s*[:\-–]?\s*(?:on\s+|is\s+)?(.{0,40})", text, re.I):
        d = _parse_date(m.group(1), today)
        if d:
            return d.isoformat()
    return ""


def _clean_entity(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip(" .,:;!-–|•@#")
    s = re.split(r"\s+(?:in|at|for|with|located|based|to|is|and|–|-)\s+", s, maxsplit=1)[0] if len(s.split()) > 4 else s
    return s.strip(" .,:;!-–")


def _first(patterns, text, validator=lambda s: True) -> str:
    for p in patterns:
        for m in p.finditer(text):
            v = _clean_entity(m.group(1))
            if v and v.lower() not in BAD_ENTITY and validator(v):
                return v
    return ""


def _company_from_email(emails: list[str]) -> str:
    for e in emails:
        dom = e.split("@", 1)[1].split(".")[0].lower()
        if dom not in FREE_MAIL:
            return dom.capitalize()
    return ""


def _linkedin_author(text: str) -> str:
    """LinkedIn copy often starts with 'Name • 2nd' or 'Name\\nTitle at Company'."""
    lines = [l.strip() for l in text.strip().splitlines() if l.strip()][:3]
    if not lines:
        return ""
    m = re.match(r"^([A-Z][a-z]+(?:\s[A-Z][a-z.]+){1,2})\s*(?:•|·|\(|$)", lines[0])
    if m and (len(lines[0]) < 50) and "hiring" not in lines[0].lower():
        return m.group(1)
    return ""


def rule_extract(text: str, today: dt.date | None = None) -> dict[str, Any]:
    emails = sorted(set(EMAIL_RE.findall(text)), key=text.index)
    phones = [p for p in PHONE_RE.findall(text)]
    urls = [u.rstrip(".,)") for u in URL_RE.findall(text)]
    profile = next((u for u in urls if re.search(r"linkedin\.com/in/|x\.com/|twitter\.com/", u, re.I)), "")
    apply_url = next((u for u in urls if u != profile and not re.search(r"linkedin\.com/(in|feed|posts)/|lnkd\.in/?$", u, re.I)), "")
    role = _first(ROLE_PATTERNS, text, lambda v: len(v) <= 70 and not v.lower().startswith(("we ", "our ")))
    company = _first(COMPANY_PATTERNS, text, lambda v: v.lower() not in role.lower() and len(v) <= 50) or _company_from_email(emails)
    loc_m = filters.INDIA_RE.findall(text)
    location = ", ".join(dict.fromkeys(m.title() for m in loc_m))[:80]
    if re.search(r"\bremote\b|work from home|wfh", text, re.I):
        location = (location + ", Remote").strip(", ")
    name = _first(CONTACT_NAME_PATTERNS, text) or _linkedin_author(text)
    stipend = ""
    sm = re.search(r"(stipend|ctc|salary|package)\s*[:\-–]?\s*((?:₹|rs\.?|inr)?\s*[\d,.]+\s*(?:k|lpa|l|lakhs?|/month|per month|pm)?(?:\s*[-–to]+\s*(?:₹|rs\.?|inr)?\s*[\d,.]+\s*(?:k|lpa|l|lakhs?|/month|per month|pm)?)?)", text, re.I)
    if sm:
        stipend = f"{sm.group(1).title()} {sm.group(2).strip()}"
    return {
        "role": role,
        "company": company,
        "location": location,
        "deadline": find_deadline(text, today),
        "apply_url": apply_url,
        "salary": stipend,
        "contact": {"name": name, "email": emails[0] if emails else "", "phone": phones[0] if phones else "", "profile_url": profile},
        "skills": skills.extract(text),
        "level": filters.level(role or text[:200], description=text),
    }


def _appears(v: str, text: str) -> bool:
    if not v:
        return False
    low = text.lower()
    words = [w for w in re.findall(r"[a-z0-9+#]+", v.lower()) if len(w) > 2]
    return bool(words) and sum(w in low for w in words) / len(words) >= 0.7


def extract(text: str, today: dt.date | None = None) -> dict[str, Any]:
    text = text.strip()[:15000]
    out = rule_extract(text, today)
    out["method"] = "rule-based"
    ai = llm.extract_json(
        "From this hiring post extract JSON with keys role, company, location, deadline (YYYY-MM-DD or empty), "
        "apply_url, contact_name, contact_email, contact_phone. Today's date is "
        f"{(today or dt.date.today()).isoformat()}.\n\nPOST:\n{text}"
    )
    if ai:
        used = False
        for k in ("role", "company", "location", "apply_url"):
            v = str(ai.get(k) or "").strip()
            if v and _appears(v, text) and (not out[k] or k in ("role", "company")):
                used = used or v != out[k]
                out[k] = v
        for k in ("name", "email", "phone"):
            v = str(ai.get(f"contact_{k}") or "").strip()
            if v and not out["contact"][k] and _appears(v, text):
                out["contact"][k] = v
                used = True
        dl = str(ai.get("deadline") or "")
        if dl and not out["deadline"] and re.fullmatch(r"\d{4}-\d{2}-\d{2}", dl):
            # accept only if the text contains a date-like token at all
            if any(p.search(text) for p in DATE_PATTERNS):
                out["deadline"] = dl
                used = True
        if used:
            out["method"] = f"rule-based + {llm.provider()}"
    warnings = []
    if not out["role"]:
        warnings.append("Couldn't find the role — please type it.")
    if not out["company"]:
        warnings.append("Couldn't find the company — please type it.")
    if not out["deadline"]:
        warnings.append("No deadline mentioned; JobPilot will remind you to follow up instead.")
    if out["deadline"] and out["deadline"] < dt.date.today().isoformat():
        warnings.append("The deadline looks like it has already passed.")
    out["warnings"] = warnings
    out["text"] = text
    return out
