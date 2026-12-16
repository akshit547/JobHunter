import datetime as dt

from app import share

TODAY = dt.date(2026, 12, 16)

LINKEDIN_POST = """Priya Sharma • 2nd
Talent Acquisition at Nimbus Labs
We're hiring Backend Developer Interns at Nimbus Labs! 🚀
Location: Bengaluru (Hybrid)
Stipend: ₹30,000/month
Skills: Python, Django, SQL, Git
Batch: 2026 / 2027 graduates
Last date to apply: 31st December 2026
Apply here: https://forms.gle/abc123XYZ
Or DM me / send your resume to priya.sharma@nimbuslabs.in
#hiring #internship"""

WHATSAPP_POST = """*Opening for SDE Intern* at Kiteway
6 months, Pune, stipend 25k
Apply before 20 Jan.
Contact Rahul Verma - 98765 43210
https://kiteway.example/careers/sde-intern"""

TWEET = """Orbitly is hiring ML interns (remote, India). Reach out to Ananya Rao, ananya@gmail.com. Applications close 05/01/2027"""


def test_linkedin_style_post():
    x = share.extract(LINKEDIN_POST, TODAY)
    assert "Backend Developer Intern" in x["role"]
    assert x["company"] == "Nimbus Labs"
    assert x["deadline"] == "2026-12-31"
    assert x["contact"]["email"] == "priya.sharma@nimbuslabs.in"
    assert x["contact"]["name"] == "Priya Sharma"
    assert x["apply_url"] == "https://forms.gle/abc123XYZ"
    assert "Bengaluru" in x["location"]
    assert "Python" in x["skills"] and "Django" in x["skills"]
    assert x["level"] == "intern"
    assert "30,000" in x["salary"]


def test_whatsapp_style_post_year_rollover():
    x = share.extract(WHATSAPP_POST, TODAY)
    assert x["role"].lower().startswith("sde intern")
    assert x["company"] == "Kiteway"
    assert x["deadline"] == "2027-01-20"  # written in December -> next January
    assert x["contact"]["name"] == "Rahul Verma"
    assert x["contact"]["phone"].replace(" ", "") == "9876543210"
    assert x["apply_url"].startswith("https://kiteway.example")
    assert "Pune" in x["location"]


def test_tweet_style_post_indian_date_format():
    x = share.extract(TWEET, TODAY)
    assert x["company"] == "Orbitly"
    assert "ML intern" in x["role"]
    assert x["deadline"] == "2027-01-05"  # dd/mm/yyyy
    assert x["contact"]["name"] == "Ananya Rao"
    assert "Remote" in x["location"]


def test_missing_fields_produce_warnings():
    x = share.extract("Great opportunity, apply soon to grow your career with us today!!", TODAY)
    assert any("role" in w for w in x["warnings"])
    assert any("deadline" in w.lower() for w in x["warnings"])


def test_llm_values_must_appear_in_text(monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "extract_json", lambda *a, **k: {"role": "Quantum Wizard", "company": "Kiteway", "contact_name": "Made Up Person"})
    monkeypatch.setattr(llm, "provider", lambda: "anthropic")
    x = share.extract(WHATSAPP_POST, TODAY)
    assert x["role"].lower().startswith("sde intern")   # invented role rejected
    assert x["contact"]["name"] == "Rahul Verma"


def test_share_save_creates_application_and_contact(client):
    x = client.post("/api/share/extract", json={"text": LINKEDIN_POST}).json()
    body = {"role": x["role"], "company": x["company"], "location": x["location"], "deadline": x["deadline"],
            "apply_url": x["apply_url"], "contact": x["contact"], "text": x["text"], "skills": x["skills"]}
    r = client.post("/api/share/save", json=body).json()
    assert r["application"]["status"] == "saved" and r["application"]["deadline"] == x["deadline"]
    assert r["contact_id"] and r["job_id"]
    # saving again doesn't duplicate
    r2 = client.post("/api/share/save", json=body).json()
    assert r2["application"]["id"] == r["application"]["id"] and r2["contact_id"] == r["contact_id"]
