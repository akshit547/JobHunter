from app import resume, skills


def test_extract_and_parse_sample_resume(sample_pdf):
    text = resume.extract_text(sample_pdf)
    assert "Arjun" in text.title()
    p = resume.parse(text)
    assert p["name"] == "Arjun Mehta"
    assert p["email"] == "arjun.mehta@example.com"
    assert p["phone"].replace(" ", "").endswith("9876543210")
    assert p["education"]["cgpa"] == "8.4"
    assert p["education"]["grad_year"] == "2027"
    assert "Information Technology" in p["education"]["branch"]
    assert "National Institute of Technology" in p["education"]["college"]
    for s in ["Python", "Java", "C++", "SQL", "FastAPI", "React", "Docker", "Data Structures & Algorithms"]:
        assert s in p["skills"], s
    assert len(p["projects"]) == 3
    assert any("github.com/arjun-demo" in l for l in p["links"])


def test_skill_extraction_boundaries():
    found = skills.extract("We use JavaScript and React; Java is a plus. Experience with Go, golang.")
    assert "JavaScript" in found and "Java" in found and "React" in found and "Go" in found
    assert "Java" not in skills.extract("JavaScript only")


def test_merge_keeps_user_values():
    prof = resume.default_profile()
    prof["name"] = "Typed Name"
    prof["skills"] = ["Python"]
    merged = resume.merge_into(prof, {"name": "Resume Name", "skills": ["Python", "Java"], "education": {"cgpa": "9"}})
    assert merged["name"] == "Typed Name"
    assert merged["skills"] == ["Python", "Java"]
    assert merged["education"]["cgpa"] == "9"


def test_profile_api_roundtrip(client, sample_pdf):
    r = client.get("/api/profile")
    assert r.status_code == 200 and r.json()["_resume_loaded"] is False
    r = client.post("/api/profile/resume", files={"file": ("cv.pdf", sample_pdf, "application/pdf")})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["_resume_loaded"] and p["name"] == "Arjun Mehta"
    p["headline"] = "Backend-focused IT student"
    p["skills"].append("kubernetes")
    r = client.put("/api/profile", json=p)
    assert r.json()["headline"] == "Backend-focused IT student"
    assert "Kubernetes" in r.json()["skills"]  # normalized to canonical name


def test_rejects_non_pdf(client):
    r = client.post("/api/profile/resume", files={"file": ("x.pdf", b"hello", "application/pdf")})
    assert r.status_code == 400


def test_links_not_taken_from_email_addresses():
    from app.resume import URL_RE
    t = "arjun.mehta@example.com | github.com/arjun-demo | https://www.linkedin.com/in/arjun-demo | site: arjun.dev"
    assert sorted(m.group(1) for m in URL_RE.finditer(t)) == ["arjun.dev", "github.com/arjun-demo", "linkedin.com/in/arjun-demo"]
