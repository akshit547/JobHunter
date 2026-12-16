"""Job aggregators. Each one has terms we follow:

| Source    | Key? | Terms we honour |
|-----------|------|-----------------|
| Adzuna    | app_id + app_key | "Jobs by Adzuna" attribution + link; free-tier limits; cached 6h |
| Jooble    | api key          | show source, link to Jooble's URL; cached 6h |
| Remotive  | none | link back to Remotive URL and name Remotive as source; ≤ 4 fetches/day (12h cache) |
| Jobicy    | none | link back + credit Jobicy; don't poll more than hourly (6h cache) |
| Himalayas | none | credit Himalayas + link to job page; ≤ 20 per request; cached 6h |
"""
from __future__ import annotations

import datetime as dt

from .. import config
from ..filters import strip_html
from .base import Source, job, load_sample


def _unix_date(v) -> str:
    try:
        return dt.datetime.fromtimestamp(int(v), dt.timezone.utc).date().isoformat()
    except Exception:
        return str(v or "")[:10]


class Adzuna(Source):
    QUERIES = ["intern", "internship", "fresher", "graduate trainee", "entry level software"]

    def __init__(self):
        super().__init__(name="adzuna", label="Adzuna", attribution_url="https://www.adzuna.in",
                         terms_note="Needs ADZUNA_APP_ID/KEY; 'Jobs by Adzuna' attribution", min_interval=1.0)

    def enabled(self):
        s = config.settings
        return (bool(s.adzuna_id and s.adzuna_key), "ADZUNA_APP_ID / ADZUNA_APP_KEY not set")

    def fetch_raw(self):
        s = config.settings
        out = []
        for q in self.QUERIES:
            data = self.get("https://api.adzuna.com/v1/api/jobs/in/search/1",
                            params={"app_id": s.adzuna_id, "app_key": s.adzuna_key, "results_per_page": 50,
                                    "what": q, "max_days_old": 30, "content-type": "application/json"})
            out += [(it, {}) for it in data.get("results", [])]
        return out

    def sample_raw(self):
        return [(it, {}) for it in load_sample("adzuna")["results"]]

    def normalize(self, it, _):
        sal = ""
        if it.get("salary_min"):
            sal = f"₹{int(it['salary_min']):,}" + (f"–{int(it['salary_max']):,}" if it.get("salary_max") else "")
        loc = (it.get("location") or {}).get("display_name", "")
        return job(source_id=str(it.get("id")), title=strip_html(it.get("title", "")),
                   company=(it.get("company") or {}).get("display_name", ""), location=f"{loc}, India" if "india" not in loc.lower() else loc,
                   level_hint=it.get("contract_time", ""), employment_type=it.get("contract_time", ""),
                   url=it.get("redirect_url", ""), description=strip_html(it.get("description", "")),
                   posted_at=(it.get("created") or "")[:10], salary=sal, attribution="Jobs by Adzuna")


class Jooble(Source):
    QUERIES = ["intern", "fresher software", "graduate trainee"]

    def __init__(self):
        super().__init__(name="jooble", label="Jooble", attribution_url="https://jooble.org",
                         terms_note="Needs JOOBLE_API_KEY; source credited", min_interval=1.0)

    def enabled(self):
        return (bool(config.settings.jooble_key), "JOOBLE_API_KEY not set")

    def fetch_raw(self):
        from .base import fetch_json
        out = []
        for q in self.QUERIES:
            data = fetch_json("POST", f"https://jooble.org/api/{config.settings.jooble_key}", ttl=self.ttl,
                              min_interval=self.min_interval, json_body={"keywords": q, "location": "India", "page": "1"},
                              stats=self.stats)
            out += [(it, {}) for it in data.get("jobs", [])]
        return out

    def sample_raw(self):
        return [(it, {}) for it in load_sample("jooble")["jobs"]]

    def normalize(self, it, _):
        loc = it.get("location", "")
        return job(source_id=str(it.get("id")), title=strip_html(it.get("title", "")), company=it.get("company", ""),
                   location=loc if "india" in loc.lower() else f"{loc}, India", level_hint=it.get("type", ""),
                   employment_type=it.get("type", ""), url=it.get("link", ""), description=strip_html(it.get("snippet", "")),
                   posted_at=(it.get("updated") or "")[:10], salary=it.get("salary", ""),
                   attribution=f"Source: Jooble{(' / ' + it['source']) if it.get('source') else ''}")


class Remotive(Source):
    def __init__(self):
        super().__init__(name="remotive", label="Remotive", ttl=12 * 3600, min_interval=30,
                         attribution_url="https://remotive.com", terms_note="Free API; credit + link to Remotive; ≤4 calls/day")

    def fetch_raw(self):
        out = []
        for cat in ("software-dev", "data"):
            data = self.get(f"https://remotive.com/api/remote-jobs?category={cat}&limit=200")
            out += [(it, {}) for it in data.get("jobs", [])]
        return out

    def sample_raw(self):
        return [(it, {}) for it in load_sample("remotive")["jobs"]]

    def normalize(self, it, _):
        regions = it.get("candidate_required_location", "")
        return job(source_id=str(it.get("id")), title=it.get("title"), company=it.get("company_name", ""),
                   location=f"Remote ({regions})" if regions else "Remote", remote=True, regions=regions,
                   level_hint=it.get("job_type", ""), employment_type=it.get("job_type", ""), url=it.get("url", ""),
                   description=strip_html(it.get("description", "")), posted_at=(it.get("publication_date") or "")[:10],
                   salary=it.get("salary", ""), attribution="Source: Remotive")


class Jobicy(Source):
    def __init__(self):
        super().__init__(name="jobicy", label="Jobicy", min_interval=5, attribution_url="https://jobicy.com",
                         terms_note="Free API; credit + link to Jobicy; ≤ hourly")

    def fetch_raw(self):
        out = []
        for geo in ("india", "apac", "anywhere"):
            data = self.get(f"https://jobicy.com/api/v2/remote-jobs?count=50&geo={geo}")
            out += [(it, {}) for it in data.get("jobs", [])]
        return out

    def sample_raw(self):
        return [(it, {}) for it in load_sample("jobicy")["jobs"]]

    def normalize(self, it, _):
        geo = it.get("jobGeo", "")
        jt = it.get("jobType", "")
        jt = ", ".join(jt) if isinstance(jt, list) else jt
        return job(source_id=str(it.get("id")), title=strip_html(it.get("jobTitle", "")), company=it.get("companyName", ""),
                   location=f"Remote ({geo})" if geo else "Remote", remote=True, regions=geo,
                   level_hint=f"{it.get('jobLevel', '')} {jt}", employment_type=jt, url=it.get("url", ""),
                   description=strip_html(it.get("jobDescription") or it.get("jobExcerpt", "")),
                   posted_at=(it.get("pubDate") or "")[:10], attribution="Source: Jobicy")


class Himalayas(Source):
    PAGES = 5  # 20 per request (API max) -> 100 newest jobs

    def __init__(self):
        super().__init__(name="himalayas", label="Himalayas", min_interval=2, attribution_url="https://himalayas.app",
                         terms_note="Free API; credit + link to Himalayas; 20/request")

    def fetch_raw(self):
        out = []
        for page in range(self.PAGES):
            data = self.get(f"https://himalayas.app/jobs/api?limit=20&offset={page * 20}")
            items = data.get("jobs", [])
            out += [(it, {}) for it in items]
            if len(items) < 20:
                break
        return out

    def sample_raw(self):
        return [(it, {}) for it in load_sample("himalayas")["jobs"]]

    def normalize(self, it, _):
        regions = ", ".join(it.get("locationRestrictions") or [])
        sen = it.get("seniority") or []
        sen = ", ".join(sen) if isinstance(sen, list) else str(sen)
        sal = ""
        if it.get("minSalary"):
            sal = f"{it.get('currency', '')} {it['minSalary']:,}" + (f"–{it['maxSalary']:,}" if it.get("maxSalary") else "")
        return job(source_id=str(it.get("guid") or it.get("applicationLink")), title=it.get("title"),
                   company=it.get("companyName", ""), location=f"Remote ({regions})" if regions else "Remote",
                   remote=True, regions=regions, level_hint=f"{sen} {it.get('employmentType', '')}",
                   employment_type=it.get("employmentType", ""), url=it.get("guid") or it.get("applicationLink", ""),  # Himalayas page = required link-back
                   description=strip_html(it.get("description") or it.get("excerpt", "")),
                   posted_at=_unix_date(it.get("pubDate")), deadline=_unix_date(it.get("expiryDate")) if it.get("expiryDate") else "",
                   salary=sal, attribution="Source: Himalayas")
