import json

from app import db, dedupe, filters, ingest
from app.sources import all_sources, by_name
from app.sources.ats import load_companies


def test_india_eligibility():
    assert filters.india_eligible("Bengaluru, Karnataka", False)
    assert filters.india_eligible("Gurgaon", False)
    assert not filters.india_eligible("Indianapolis, Indiana", False)
    assert not filters.india_eligible("London, UK", False)
    assert filters.india_eligible("Remote", True, "Worldwide")
    assert filters.india_eligible("Remote", True, "India, Singapore")
    assert filters.india_eligible("Remote", True, "APAC")
    assert not filters.india_eligible("Remote", True, "USA Only")
    assert filters.india_eligible("Remote", True, "")


def test_level_detection():
    assert filters.level("Software Engineer Intern") == "intern"
    assert filters.level("SDE-1 Backend") == "entry"
    assert filters.level("Associate Product Manager") == "entry"
    assert filters.level("Senior Software Engineer") == "senior"
    assert filters.level("Software Engineer II") == "senior"
    assert filters.level("Software Engineer", description="We want 0-1 years of experience") == "entry"
    assert filters.level("Software Engineer", description="5+ years building systems") == "senior"
    assert filters.level("Software Engineer") == "unknown"
    assert filters.level("Developer", hint="Entry Level") == "entry"


def test_dedupe_prefers_ats():
    a = {"source": "adzuna", "title": "Software Engineer Intern - Backend", "company": "Nimbus Labs Pvt Ltd", "location": "Bangalore", "remote": False, "salary": "₹30k"}
    g = {"source": "greenhouse", "title": "Software Engineer Intern (Backend)", "company": "Nimbus Labs", "location": "Bengaluru, India", "remote": False}
    assert dedupe.key(a) == dedupe.key(g)
    out = dedupe.dedupe([a, g])
    assert len(out) == 1 and out[0]["source"] == "greenhouse"
    assert out[0]["also_on"] == ["adzuna"] and out[0]["salary"] == "₹30k"


def test_every_source_normalizes_sample():
    for s in all_sources():
        jobs = s.run()  # offline mode -> sample payloads
        assert jobs, s.name
        for j in jobs:
            assert j["title"] and j["company"] and j["url"], (s.name, j)
            assert j["attribution"], s.name


def test_refresh_filters_and_dedupes(client):
    r = client.post("/api/jobs/refresh").json()
    by = {x["source"]: x for x in r["sources"]}
    assert all(x["status"] in ("ok", "cached") for x in r["sources"])
    with db.get() as c:
        rows = db.rows(c.execute("SELECT title, company, source, also_on, level, location FROM jobs"))
    titles = {x["title"] for x in rows}
    assert "Senior Staff Engineer" not in titles           # senior dropped
    assert "Graduate Engineer - Data" not in titles         # Indiana dropped
    assert "Junior Data Engineer" not in titles             # USA-only remote dropped
    assert "Account Executive" not in titles
    assert "Junior Backend Engineer (Node.js)" in titles    # worldwide remote kept
    assert "Graduate Software Engineer" in titles           # India-allowed remote kept
    nimbus = [x for x in rows if x["company"] == "Nimbus Labs (sample)" and "Software Engineer Intern" in x["title"]]
    assert len(nimbus) == 1 and nimbus[0]["source"] == "greenhouse" and json.loads(nimbus[0]["also_on"]) == ["adzuna"]
    # second refresh is idempotent
    r2 = client.post("/api/jobs/refresh").json()
    assert r2["new"] == 0
    assert client.get("/api/jobs").json()["jobs"]


def test_source_status_endpoint(client):
    r = client.get("/api/jobs/sources").json()
    assert len(r["sources"]) == 9 and "Offline" in r["mode"]


def test_missing_key_skips_source(monkeypatch):
    monkeypatch.setenv("JOBPILOT_OFFLINE", "0")
    from app import config
    config.reload()
    import pytest
    from app.sources import SourceSkipped
    with pytest.raises(SourceSkipped):
        by_name("adzuna").run()
    with pytest.raises(SourceSkipped):
        by_name("jooble").run()


def test_http_cache(monkeypatch):
    from app.sources import base
    calls = []

    class R:
        status_code = 200
        headers = {}
        def raise_for_status(self): pass
        def json(self): return {"ok": len(calls)}

    def fake(method, url, **kw):
        calls.append(url)
        return R()

    monkeypatch.setattr(base.httpx, "request", fake)
    a = base.fetch_json("GET", "https://example.test/x", ttl=3600, min_interval=0)
    b = base.fetch_json("GET", "https://example.test/x", ttl=3600, min_interval=0)
    assert a == b and len(calls) == 1
    base.fetch_json("GET", "https://example.test/x", ttl=0, min_interval=0)
    assert len(calls) == 2


def test_companies_yaml_has_50_plus():
    cs = load_companies()
    assert len(cs) >= 50
    assert {c["ats"] for c in cs} == {"greenhouse", "lever", "ashby", "smartrecruiters"}
