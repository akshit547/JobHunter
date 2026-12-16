"""Resume PDF -> text -> structured profile.

1. Text extraction: pdfplumber (layout-aware) with pypdf as fallback.
2. Parsing: regex for contact info + heading-based section splitting.
   Optionally an LLM refines the result (llm.extract_json), but the regex
   parser always runs first so the app works with no API key.
Nothing is invented: every field is copied from the resume text, and the
user can edit all of it in the Profile tab.
"""
from __future__ import annotations

import io
import re
from typing import Any

from . import skills as skillmod

SECTION_ALIASES = {
    "education": ["education", "academic details", "academics", "qualifications", "academic qualifications"],
    "experience": ["experience", "work experience", "internships", "internship", "professional experience", "employment"],
    "projects": ["projects", "academic projects", "personal projects", "key projects"],
    "skills": ["skills", "technical skills", "skills & tools", "technologies", "tech stack", "core competencies"],
    "certifications": ["certifications", "certificates", "courses", "certifications & courses"],
    "achievements": ["achievements", "awards", "honors", "accomplishments", "extra-curricular", "extracurricular activities", "positions of responsibility"],
    "summary": ["summary", "objective", "profile", "about me", "career objective"],
}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}\b")
URL_RE = re.compile(r"(?<![\w.@/-])(?:https?://)?(?:www\.)?(linkedin\.com/in/[\w-]+|github\.com/[\w-]+|leetcode\.com/(?:u/)?[\w-]+|[\w-]+\.(?:dev|me|io|vercel\.app|netlify\.app)(?:/[\w-]*)?)(?![\w@])", re.I)
CGPA_RE = re.compile(r"(?:cgpa|gpa|cpi|sgpa)\s*[:\-]?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:/\s*10)?", re.I)
YEAR_RANGE_RE = re.compile(r"(20\d{2})\s*[-–—to]+\s*(20\d{2}|present|current|now)", re.I)
DEGREE_RE = re.compile(r"\b(B\.?\s?Tech|B\.?E\.?|B\.?Sc|BCA|M\.?Tech|MCA|M\.?Sc|Bachelor of [A-Za-z ]+|Master of [A-Za-z ]+)\b", re.I)
BRANCH_RE = re.compile(r"\b(Information Technology|Computer Science(?: and Engineering| & Engineering)?|Electronics and Communication|Electrical|Mechanical|Civil|Chemical|Data Science|Artificial Intelligence[\w &]*)\b", re.I)


def extract_text(pdf_bytes: bytes) -> str:
    text = ""
    try:
        import pdfplumber

        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    except Exception:
        text = ""
    if len(text.strip()) < 30:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(pdf_bytes))
            text = "\n".join((p.extract_text() or "") for p in reader.pages)
        except Exception:
            pass
    return _clean(text)


def _clean(text: str) -> str:
    text = text.replace("\u2022", "•").replace("\uf0b7", "•").replace("\x00", "")
    text = re.sub(r"\(cid:\d+\)", "•", text)  # unmapped glyphs, usually bullets
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _heading_of(line: str) -> str | None:
    l = line.strip().strip(":").strip().lower()
    l = re.sub(r"[^a-z &-]", "", l).strip()
    if not l or len(l) > 40:
        return None
    for key, names in SECTION_ALIASES.items():
        if l in names:
            return key
    return None


def split_sections(text: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"header": []}
    current = "header"
    for line in text.splitlines():
        h = _heading_of(line)
        if h:
            current = h
            sections.setdefault(current, [])
            continue
        if line.strip():
            sections.setdefault(current, []).append(line.strip())
    return sections


def _items(lines: list[str]) -> list[str]:
    """Group bullet lines into items: a line starting with a bullet, or a short
    title-ish line, starts a new item; continuation lines are appended."""
    items: list[str] = []
    for ln in lines:
        starts_new = ln.startswith(("•", "-", "*", "●", "▪")) or not items
        clean = ln.lstrip("•-*●▪ ").strip()
        if starts_new:
            items.append(clean)
        elif len(items[-1]) < 300:
            items[-1] += " " + clean
        else:
            items.append(clean)
    return [i for i in items if i]


def parse(text: str) -> dict[str, Any]:
    sec = split_sections(text)
    header = sec.get("header", [])
    name = ""
    for ln in header[:5]:
        if not EMAIL_RE.search(ln) and not PHONE_RE.search(ln) and 2 <= len(ln.split()) <= 5 and not any(ch.isdigit() for ch in ln):
            name = ln.title() if ln.isupper() else ln
            break
    email = (EMAIL_RE.search(text) or [None])[0] if EMAIL_RE.search(text) else ""
    phone_m = PHONE_RE.search(text)
    links = sorted({m.group(1) for m in URL_RE.finditer(text)})

    edu_lines = sec.get("education", [])
    edu_text = " ".join(edu_lines) or text[:1500]
    degree = (DEGREE_RE.search(edu_text) or [None])[0] if DEGREE_RE.search(edu_text) else ""
    branch_m = BRANCH_RE.search(edu_text)
    cgpa_m = CGPA_RE.search(edu_text) or CGPA_RE.search(text)
    years = YEAR_RANGE_RE.findall(edu_text)
    grad_year = ""
    if years:
        end = years[0][1]
        grad_year = end if end.isdigit() else ""
    college = ""
    for ln in edu_lines:
        if re.search(r"(institute|university|college|iit|nit|iiit|school of)", ln, re.I):
            college = re.split(r"\s{2,}|\|", ln)[0].strip(" ,")
            break

    skill_text = " ".join(sec.get("skills", []))
    found = skillmod.extract(skill_text) if skill_text else []
    # skills mentioned in projects/experience count too, after the explicit list
    for s in skillmod.extract(text):
        if s not in found:
            found.append(s)

    return {
        "name": name,
        "email": email or "",
        "phone": phone_m.group(0) if phone_m else "",
        "links": links,
        "headline": " ".join(sec.get("summary", []))[:300],
        "education": {
            "college": college,
            "degree": degree,
            "branch": branch_m.group(1) if branch_m else "",
            "grad_year": grad_year,
            "cgpa": cgpa_m.group(1) if cgpa_m else "",
            "raw": edu_lines[:8],
        },
        "skills": found,
        "projects": _items(sec.get("projects", []))[:10],
        "experience": _items(sec.get("experience", []))[:10],
        "certifications": _items(sec.get("certifications", []))[:10],
        "achievements": _items(sec.get("achievements", []))[:10],
    }


def default_profile() -> dict[str, Any]:
    return {
        "name": "",
        "email": "",
        "phone": "",
        "links": [],
        "headline": "",
        "education": {"college": "", "degree": "B.Tech", "branch": "Information Technology", "grad_year": "", "cgpa": "", "raw": []},
        "skills": [],
        "projects": [],
        "experience": [],
        "certifications": [],
        "achievements": [],
        "preferences": {
            "roles": ["Software Engineer Intern", "SDE Intern", "Backend Developer"],
            "job_types": ["internship", "fresher"],
            "locations": ["Bengaluru", "Hyderabad", "Pune", "Gurugram", "Noida", "Remote"],
            "remote_ok": True,
            "min_stipend": "",
        },
    }


def merge_into(profile: dict[str, Any], parsed: dict[str, Any]) -> dict[str, Any]:
    """Fill profile from a parsed resume without wiping values the user typed.
    Parsed (resume) values win only where the profile field is empty; lists are unioned."""
    out = dict(profile)
    for k, v in parsed.items():
        if k == "education":
            edu = dict(out.get("education") or {})
            for ek, ev in v.items():
                if ev and not edu.get(ek):
                    edu[ek] = ev
            out["education"] = edu
        elif isinstance(v, list):
            cur = list(out.get(k) or [])
            low = {str(x).lower() for x in cur}
            cur += [x for x in v if str(x).lower() not in low]
            out[k] = cur
        elif v and not out.get(k):
            out[k] = v
    return out


def profile_text(p: dict[str, Any]) -> str:
    """Flatten the profile into one string for embeddings / LLM context."""
    edu = p.get("education") or {}
    prefs = p.get("preferences") or {}
    parts = [
        p.get("headline", ""),
        f"{edu.get('degree','')} {edu.get('branch','')} {edu.get('college','')} graduating {edu.get('grad_year','')}",
        "Skills: " + ", ".join(p.get("skills") or []),
        "Projects: " + " | ".join(p.get("projects") or []),
        "Experience: " + " | ".join(p.get("experience") or []),
        "Target roles: " + ", ".join(prefs.get("roles") or []),
    ]
    return "\n".join(x for x in parts if x.strip())
