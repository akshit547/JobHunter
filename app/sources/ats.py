"""Direct employer job boards (public, documented, no key needed).

- Greenhouse Job Board API  GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true
- Lever Postings API        GET https://api.lever.co/v0/postings/{site}?mode=json
- Ashby Job Posting API     GET https://api.ashbyhq.com/posting-api/job-board/{board}
- SmartRecruiters Posting API GET https://api.smartrecruiters.com/v1/companies/{id}/postings

Which companies to query comes from companies.yaml. These are the best
sources: first-party data, apply link goes straight to the employer.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import yaml

from .. import config
from ..filters import INDIA_RE, strip_html
from .base import Source, job, load_sample


def load_companies(path: Path | None = None, include_unverified: bool = True) -> list[dict]:
    p = path or (config.ROOT / "companies.yaml")
    data = yaml.safe_load(p.read_text()) or {}
    out = []
    for c in data.get("companies", []):
        if c.get("disabled"):
            continue
        if not include_unverified and not c.get("verified"):
            continue
        out.append(c)
    return out


def _iso_ms(ms) -> str:
    try:
        return dt.datetime.fromtimestamp(int(ms) / 1000, dt.timezone.utc).date().isoformat()
    except Exception:
        return ""


class _ATS(Source):
    kind: str = "ats"
    ats: str = ""

    def companies(self) -> list[dict]:
        return [c for c in load_companies() if c.get("ats") == self.ats]

    def enabled(self):
        return (bool(self.companies()), "no companies configured")

    def board_url(self, token: str) -> str:
        raise NotImplementedError

    def items(self, payload) -> list[dict]:
        raise NotImplementedError

    def fetch_raw(self):
        out = []
        self.errors: list[str] = []
        for c in self.companies():
            try:
                payload = self.get(self.board_url(c["token"]))
            except Exception as e:
                self.errors.append(f"{c['name']}: {e.__class__.__name__}")
                continue
            out += [(it, c) for it in self.items(payload)]
        return out

    def sample_raw(self):
        data = load_sample(self.ats)
        return [(it, data["company"]) for it in self.items(data["payload"])]

    def attribution(self, c: dict) -> str:
        return f"{c['name']} careers via {self.label}"


class Greenhouse(_ATS):
    def __init__(self):
        super().__init__(name="greenhouse", label="Greenhouse", min_interval=0.5,
                         terms_note="Public Job Board API; cached 6h")
        self.ats = "greenhouse"

    def board_url(self, token):
        return f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"

    def items(self, payload):
        return payload.get("jobs", [])

    def normalize(self, it, c):
        loc = (it.get("location") or {}).get("name", "")
        offices = ", ".join(o.get("name", "") for o in it.get("offices") or [] if o.get("name"))
        if offices and not INDIA_RE.search(loc) and INDIA_RE.search(offices):
            loc = f"{loc} ({offices})"
        return job(source_id=str(it["id"]), title=it.get("title"), company=c["name"], location=loc,
                   remote="remote" in loc.lower(), url=it.get("absolute_url", ""),
                   description=strip_html(it.get("content", "")), posted_at=(it.get("updated_at") or "")[:10],
                   attribution=self.attribution(c))


class Lever(_ATS):
    def __init__(self):
        super().__init__(name="lever", label="Lever", min_interval=0.5, terms_note="Public Postings API; cached 6h")
        self.ats = "lever"

    def board_url(self, token):
        return f"https://api.lever.co/v0/postings/{token}?mode=json"

    def items(self, payload):
        return payload if isinstance(payload, list) else []

    def normalize(self, it, c):
        cat = it.get("categories") or {}
        locs = cat.get("allLocations") or [cat.get("location", "")]
        loc = ", ".join(l for l in locs if l)
        workplace = (it.get("workplaceType") or "").lower()
        desc = it.get("descriptionPlain") or strip_html(it.get("description", ""))
        for lst in it.get("lists") or []:
            desc += "\n" + lst.get("text", "") + ": " + strip_html(lst.get("content", ""))
        return job(source_id=it["id"], title=it.get("text"), company=c["name"], location=loc,
                   remote=workplace == "remote" or "remote" in loc.lower(), level_hint=cat.get("commitment", ""),
                   employment_type=cat.get("commitment", ""), url=it.get("hostedUrl", ""), description=desc,
                   posted_at=_iso_ms(it.get("createdAt")), regions=it.get("country", "") or "",
                   attribution=self.attribution(c))


class Ashby(_ATS):
    def __init__(self):
        super().__init__(name="ashby", label="Ashby", min_interval=0.5, terms_note="Public Job Posting API; cached 6h")
        self.ats = "ashby"

    def board_url(self, token):
        return f"https://api.ashbyhq.com/posting-api/job-board/{token}"

    def items(self, payload):
        return [j for j in payload.get("jobs", []) if j.get("isListed", True)]

    def normalize(self, it, c):
        locs = [it.get("location", "")] + [s.get("location", "") for s in it.get("secondaryLocations") or []]
        addr = ((it.get("address") or {}).get("postalAddress") or {})
        country = addr.get("addressCountry", "")
        loc = ", ".join(l for l in locs if l)
        if country and country.lower() not in loc.lower():
            loc = f"{loc}, {country}" if loc else country
        return job(source_id=it.get("id") or it.get("jobUrl"), title=it.get("title"), company=c["name"], location=loc,
                   remote=bool(it.get("isRemote")) or (it.get("workplaceType") or "").lower() == "remote",
                   level_hint=it.get("employmentType", ""), employment_type=it.get("employmentType", ""),
                   url=it.get("jobUrl") or it.get("applyUrl", ""),
                   description=it.get("descriptionPlain") or strip_html(it.get("descriptionHtml", "")),
                   posted_at=(it.get("publishedAt") or "")[:10], attribution=self.attribution(c))


class SmartRecruiters(_ATS):
    def __init__(self):
        super().__init__(name="smartrecruiters", label="SmartRecruiters", min_interval=0.5,
                         terms_note="Public Posting API (India-filtered); cached 6h")
        self.ats = "smartrecruiters"

    def board_url(self, token):
        # country filter keeps the payload small and India-focused
        return f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&country=in"

    def items(self, payload):
        return payload.get("content", [])

    def normalize(self, it, c):
        loc_o = it.get("location") or {}
        loc = ", ".join(x for x in (loc_o.get("city"), loc_o.get("region"), loc_o.get("country", "").upper()) if x)
        if loc_o.get("country", "").lower() == "in":
            loc = loc.replace(", IN", ", India")
        token = c["token"]
        # Employers fill experienceLevel inconsistently (e.g. managers tagged entry_level), so only
        # "internship" and clearly senior levels are trusted; entry-level must come from the title.
        lvl_id = (it.get("experienceLevel") or {}).get("id", "")
        hint = {"internship": "intern", "mid_senior_level": "senior", "executive": "senior", "director": "senior"}.get(lvl_id, "")
        return job(source_id=str(it.get("id")), title=it.get("name"), company=c["name"], location=loc,
                   remote=bool(loc_o.get("remote")), level_hint=hint,
                   employment_type=(it.get("typeOfEmployment") or {}).get("label", ""),
                   url=f"https://jobs.smartrecruiters.com/{token}/{it.get('id')}",
                   description=" ".join(filter(None, [(it.get("function") or {}).get("label"), (it.get("department") or {}).get("label")])),
                   posted_at=(it.get("releasedDate") or "")[:10], attribution=self.attribution(c))
