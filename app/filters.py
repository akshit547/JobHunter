"""Which postings are worth showing a 3rd-year Indian B.Tech student?

Two independent checks, both explainable:
1. india_eligible  — located in India, or remote with no region restriction / a
   restriction that includes India, APAC or "worldwide".
2. level           — intern / entry, decided from the title first, then
   source-provided hints, then years-of-experience mentioned in the description.
"""
from __future__ import annotations

import html
import re

INDIA_PLACES = [
    "india", "bengaluru", "bangalore", "hyderabad", "pune", "mumbai", "navi mumbai", "chennai", "gurugram", "gurgaon",
    "noida", "greater noida", "delhi", "new delhi", "delhi ncr", "ncr", "kolkata", "ahmedabad", "jaipur", "kochi",
    "cochin", "trivandrum", "thiruvananthapuram", "coimbatore", "indore", "chandigarh", "mohali", "bhubaneswar",
    "nagpur", "vadodara", "mysore", "mysuru", "lucknow", "visakhapatnam", "vizag", "goa", "surat", "jalandhar",
    "ludhiana", "dehradun", "bhopal", "mangalore", "mangaluru", "thane", "karnataka", "maharashtra", "telangana",
    "tamil nadu", "haryana", "uttar pradesh", "kerala", "west bengal", "gujarat", "punjab", "rajasthan",
]
INDIA_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in INDIA_PLACES) + r")\b", re.I)
GLOBAL_RE = re.compile(r"\b(worldwide|anywhere|global|globally|apac|asia|asia[- ]pacific|south asia|emea\s*&\s*apac|international|all countries|any location)\b", re.I)
REMOTE_RE = re.compile(r"\b(remote|work from home|wfh|distributed|anywhere)\b", re.I)

INTERN_RE = re.compile(r"\b(intern|interns|internship|trainee|apprentice(ship)?|co-?op|summer analyst|industrial training|working student|stipend)\b", re.I)
ENTRY_RE = re.compile(
    r"\b(graduate|grad|fresher|freshers|new[- ]grad|entry[- ]level|early[- ]career|junior|jr\.?|campus|university hire|"
    r"associate (software|engineer|developer|data|analyst|product|consultant|qa)|engineer[- ]i\b|sde[- ]?(i|1)\b|"
    r"software (development )?engineer[- ](i|1)\b|developer[- ](i|1)\b|analyst[- ](i|1)\b|level[- ]1|l1\b|graduate engineer trainee)", re.I)
FORCE_ENTRY_RE = re.compile(r"\b(associate product manager|apm|graduate trainee|management trainee)\b", re.I)
SENIOR_RE = re.compile(
    r"\b(senior|sr\.?|staff|principal|lead|leader|manager|director|head|vp|vice president|architect|chief|"
    r"distinguished|expert|consultant ii|(engineer|developer|sde|analyst|scientist)[- ](ii|iii|iv|2|3|4)|"
    r"(ii|iii|iv)$|mid[- ]level|experienced)\b", re.I)
YEARS_RE = re.compile(r"(\d{1,2})\s*(?:\+|plus)?\s*(?:-|–|to)?\s*(\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.I)
FRESH_TEXT_RE = re.compile(r"\b(0\s*[-–to]+\s*[12]\s*(years?|yrs?)|freshers?|recent graduates?|new grads?|no (prior )?experience (required|needed)|graduating in 20\d\d|batch of 20\d\d|20(25|26|27|28) (batch|graduates|passouts?))\b", re.I)


def strip_html(s: str) -> str:
    s = html.unescape(s or "")
    s = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"[ \t\xa0]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def india_eligible(location: str, remote: bool, regions: str = "") -> bool:
    loc = location or ""
    if INDIA_RE.search(loc) and not re.search(r"\bindiana\b", loc, re.I):
        return True
    is_remote = remote or bool(REMOTE_RE.search(loc))
    if not is_remote:
        return False
    restr = (regions or "").strip()
    if not restr:
        # remote with no stated restriction: accept unless location names only other countries/US states
        rest = REMOTE_RE.sub("", loc).strip(" ,-/()|")
        return not rest or bool(GLOBAL_RE.search(rest))
    return bool(INDIA_RE.search(restr) or GLOBAL_RE.search(restr))


def level(title: str, hint: str = "", description: str = "") -> str:
    """Return 'intern', 'entry', 'senior' or 'unknown'."""
    t = title or ""
    if INTERN_RE.search(t):
        return "intern"
    if FORCE_ENTRY_RE.search(t):
        return "entry"
    if SENIOR_RE.search(t):
        return "senior"
    if ENTRY_RE.search(t):
        return "entry"
    h = (hint or "").lower()
    if any(k in h for k in ("intern", "trainee")):
        return "intern"
    if any(k in h for k in ("entry", "junior", "graduate", "fresher", "associate")):
        return "entry"
    if any(k in h for k in ("senior", "mid", "lead", "director", "executive", "manager")):
        return "senior"
    d = description or ""
    if FRESH_TEXT_RE.search(d):
        return "entry"
    mins = [int(a) for a, _ in YEARS_RE.findall(d[:6000]) if a.isdigit() and int(a) < 30]
    if mins and min(mins) >= 3:
        return "senior"
    return "unknown"


def keep(job: dict) -> tuple[bool, str]:
    """Final gate used by ingest. Returns (keep?, level)."""
    lv = level(job.get("title", ""), job.get("level_hint", ""), job.get("description", ""))
    if lv not in ("intern", "entry"):
        return False, lv
    if not india_eligible(job.get("location", ""), bool(job.get("remote")), job.get("regions", "")):
        return False, lv
    return True, lv
