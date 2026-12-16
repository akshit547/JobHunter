import pytest

from app import chat, matching, profile, resume


@pytest.fixture
def loaded(client, sample_pdf):
    client.post("/api/profile/resume", files={"file": ("cv.pdf", sample_pdf, "application/pdf")})
    client.post("/api/jobs/refresh")
    return client


def test_score_has_reasons_and_missing_skills(loaded):
    job = {"title": "Backend Intern", "company": "X", "location": "Bengaluru", "level": "intern",
           "description": "Python, FastAPI, SQL, Kubernetes and Go", "posted_at": ""}
    m = matching.score(job)
    assert 0 <= m["score"] <= 100
    assert set(m["matched_skills"]) >= {"Python", "FastAPI", "SQL"}
    assert set(m["missing_skills"]) == {"Kubernetes", "Go"}
    assert any("3 of 5" in r for r in m["reasons"])
    assert any("Internship" in r for r in m["reasons"])
    assert any("Bengaluru" in r for r in m["reasons"])
    assert any(r.startswith("Missing") for r in m["reasons"])


def test_better_fit_scores_higher(loaded):
    good = {"title": "Python Backend Intern", "level": "intern", "location": "Bengaluru",
            "description": "Build REST APIs with Python, FastAPI, SQL, Docker, Git. Data structures."}
    bad = {"title": "Senior iOS Engineer", "level": "senior", "location": "London",
           "description": "Swift, iOS, Objective-C, 7 years mobile"}
    assert matching.score(good)["score"] > matching.score(bad)["score"] + 25


def test_empty_profile_prompts_upload(client):
    m = matching.score({"title": "Intern", "description": "Python", "level": "intern"})
    assert "Upload your resume" in m["reasons"][0]


def test_parse_query():
    f = chat.parse("remote backend internships with Python in Pune this week")
    assert f["level"] == "intern" and f["remote"] and f["city"] == "pune" and f["days"] == 7
    assert "Python" in f["skills"]
    assert chat.parse("refresh jobs")["intent"] == "refresh"
    assert chat.parse("what are my deadlines")["intent"] == "tracker"
    assert chat.parse("Bangalore fresher roles")["city"] == "bengaluru"


def test_chat_search_filters(loaded):
    r = loaded.post("/api/chat", json={"message": "data analyst internships in Hyderabad"}).json()
    assert r["jobs"] and r["jobs"][0]["job"]["title"] == "Data Analyst Intern"
    for item in r["jobs"]:
        assert item["job"]["level"] == "intern"
    r = loaded.post("/api/chat", json={"message": "remote jobs"}).json()
    assert r["jobs"] and all(i["job"]["remote"] for i in r["jobs"])
    assert any(a["text"].startswith("Remote jobs from") for a in r["attribution"])
    r = loaded.post("/api/chat", json={"message": "matches for me"}).json()
    scores = [i["match"]["score"] for i in r["jobs"]]
    assert scores == sorted(scores, reverse=True)


def test_chat_company_filter(loaded):
    r = loaded.post("/api/chat", json={"message": "jobs at Kiteway (sample)"}).json()
    assert r["jobs"] and all(i["job"]["company"] == "Kiteway (sample)" for i in r["jobs"])


def test_chat_no_jobs_yet(client):
    r = client.post("/api/chat", json={"message": "python internships"}).json()
    assert "Refresh" in r["reply"] and r["jobs"] == []


def test_history_and_skill_gaps(loaded):
    loaded.post("/api/chat", json={"message": "help"})
    h = loaded.get("/api/chat/history").json()["messages"]
    assert h[0]["role"] == "user" and h[1]["role"] == "bot"
    gaps = loaded.get("/api/jobs/skill-gaps").json()["gaps"]
    assert gaps and all(g["skill"] not in ("Python", "SQL") for g in gaps)
    lst = loaded.get("/api/jobs").json()
    assert lst["total"] >= 8 and "match" in lst["jobs"][0]


def test_share_extract_includes_match(loaded):
    r = loaded.post("/api/share/extract", json={"text": "We're hiring Python interns at Acme in Pune. Skills: Python, Kubernetes. Apply by 30 Dec."}).json()
    assert r["match"] and "Kubernetes" in r["match"]["missing_skills"]


def test_thin_non_tech_posting_does_not_outrank_real_fit(loaded):
    hr = {"title": "Graduate HR Generalist", "level": "entry", "location": "Remote", "remote": True,
          "description": "Support recruiting. Familiarity with operating systems is a plus."}
    sde = {"title": "SDE I", "level": "entry", "location": "Bengaluru",
           "description": "Java, Python, SQL, REST APIs, Docker, Git, data structures, AWS"}
    assert matching.score(sde)["score"] > matching.score(hr)["score"] + 10
    assert "Title fits your target roles" in matching.score(sde)["reasons"]
