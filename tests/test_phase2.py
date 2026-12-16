import datetime as dt
import email

import pytest

from app import autoapply, db, drafts, gmail, prep, stats, tailor, tracker, truthguard

POST = ("We're hiring Backend Developer Interns at Nimbus Labs! Location: Bengaluru. Skills: Python, FastAPI, SQL, Kubernetes. "
        "Last date to apply: 31st December 2030. Apply: https://forms.gle/abc . Contact Priya Sharma, priya@nimbuslabs.example")


@pytest.fixture
def ready(client, sample_pdf):
    client.post("/api/profile/resume", files={"file": ("cv.pdf", sample_pdf, "application/pdf")})
    client.post("/api/jobs/refresh")
    return client


def _share(client):
    x = client.post("/api/share/extract", json={"text": POST}).json()
    body = {k: x[k] for k in ("role", "company", "location", "deadline", "apply_url", "contact", "text", "skills")}
    return client.post("/api/share/save", json=body).json()


# --- truth guard ------------------------------------------------------------
def test_truthguard_blocks_invented_facts():
    src = "Built CampusCart with React and Node.js, 300+ users. Intern at Local Startup."
    assert truthguard.violations("Built CampusCart using React and Node.js for 300+ users", src) == []
    v = truthguard.violations("Built CampusCart with React, Kubernetes and Go for 5000 users at Google", src)
    assert "number 5000" in v and "skill Kubernetes" in v and "name google" in v
    text, why = truthguard.safe("Led a team of 12 at Microsoft", src, "original")
    assert text == "original" and why


# --- tailoring --------------------------------------------------------------
def test_tailor_reorders_without_inventing(ready):
    job = {"id": None, "title": "Backend Intern", "company": "Acme",
           "description": "We use SQL, Docker, FastAPI and Kubernetes. Python is a plus."}
    out = tailor.tailor(job)
    v = tailor.get(out["id"])["content"]
    assert v["skills"][:4] == ["Python", "SQL", "FastAPI", "Docker"]       # job skills first, user's own order
    assert "Kubernetes" not in v["skills"] and "Kubernetes" in out["missing_skills"]
    assert any(d["op"] == "+" for d in out["diff"]) and any(d["op"] == "-" for d in out["diff"])
    base = set(tailor.render_text(tailor.profmod.get()).split())
    assert truthguard.violations(out["text"], " ".join(base) + tailor.profmod.resume_text()) == []
    pdf, name = tailor.version_pdf(out["id"])
    assert pdf.startswith(b"%PDF") and name.endswith(".pdf")


def test_tailor_rejects_fabricated_llm_rewrite(ready, monkeypatch):
    from app import llm
    monkeypatch.setattr(llm, "provider", lambda: "anthropic")
    monkeypatch.setattr(llm, "complete", lambda *a, **k: "Scaled CampusCart to 50000 users on Kubernetes at Google")
    out = tailor.tailor({"id": None, "title": "SDE Intern", "company": "X", "description": "React, Node.js"})
    v = tailor.get(out["id"])["content"]
    assert not any("50000" in p for p in v["projects"])
    assert out["rejected_rewrites"] and "number 50000" in out["rejected_rewrites"][0]["reasons"]


def test_tailor_api_and_versions(ready):
    job = ready.get("/api/jobs").json()["jobs"][0]["job"]
    r = ready.post("/api/resume/tailor", json={"job_id": job["id"]}).json()
    assert r["id"] and r["changes"]
    assert ready.get(f"/api/resume/versions/{r['id']}/pdf").headers["content-type"] == "application/pdf"
    assert ready.get("/api/resume/base/pdf").content.startswith(b"%PDF")
    assert ready.get("/api/resume/versions").json()["versions"][0]["id"] == r["id"]


# --- drafts & sending -------------------------------------------------------
def test_application_draft_and_simulated_send(ready):
    saved = _share(ready)
    app_id = saved["application"]["id"]
    d = ready.post("/api/drafts", json={"kind": "application", "application_id": app_id}).json()
    assert d["to_email"] == "priya@nimbuslabs.example" and d["body"].startswith("Hi Priya")
    assert "Arjun Mehta" in d["body"] and "Backend Developer Intern" in d["subject"]
    r = ready.post(f"/api/drafts/{d['id']}/send").json()
    assert r["status"] == "simulated"
    raw = (db.config.settings.data_dir / "outbox" / f"draft-{d['id']}.eml").read_bytes()
    msg = email.message_from_bytes(raw)
    assert msg["To"] == "priya@nimbuslabs.example"
    assert any(p.get_content_type() == "application/pdf" for p in msg.walk())
    assert tracker.get(app_id)["status"] == "applied"
    assert ready.patch(f"/api/drafts/{d['id']}", json={"body": "x"}).status_code == 409   # can't edit after sending


def test_daily_cap_and_bad_recipient(ready):
    a = tracker.create(title="T", company="C")
    d = drafts.create("application", a["id"], to_email="not-an-email")
    with pytest.raises(ValueError, match="valid recipient"):
        drafts.send(d["id"])
    for i in range(drafts.DAILY_CAP):
        x = drafts.create("application", tracker.create(title=f"T{i}", company="C")["id"], to_email=f"hr{i}@x.example")
        drafts.send(x["id"])
    y = drafts.create("application", tracker.create(title="Over", company="C")["id"], to_email="hr@x.example")
    with pytest.raises(ValueError, match="Daily limit"):
        drafts.send(y["id"])


def test_referral_draft_marks_contact_asked(ready):
    saved = _share(ready)
    d = drafts.create("referral", saved["application"]["id"], saved["contact_id"])
    assert "referring me" in d["body"]
    drafts.send(d["id"])
    from app import contacts
    assert contacts.get(saved["contact_id"])["status"] == "asked"


def test_real_gmail_path_is_used_when_connected(ready, monkeypatch):
    sent = []
    monkeypatch.setattr(gmail, "connected", lambda: True)
    monkeypatch.setattr(gmail, "send", lambda msg: sent.append(msg) or "gmail-123")
    a = tracker.create(title="T", company="C")
    d = drafts.send(drafts.create("application", a["id"], to_email="hr@c.example")["id"])
    assert d["status"] == "sent" and d["message_id"] == "gmail-123" and sent[0]["To"] == "hr@c.example"


def test_gmail_oauth_is_send_only(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "cid")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "sec")
    db.config.reload()
    url = gmail.auth_url()
    assert "scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fgmail.send&" in url and "readonly" not in url
    with pytest.raises(ValueError, match="state"):
        gmail.handle_callback("code", "wrong-state")


# --- auto-apply -------------------------------------------------------------
def test_autoapply_email_and_portal_channels(ready):
    _share(ready)
    r = autoapply.run(n=10, min_score=0)
    chans = {it["channel"] for it in r["results"]}
    assert chans == {"email", "portal"} and r["count"] <= 10
    email_item = next(it for it in r["results"] if it["channel"] == "email")
    assert email_item["result"].startswith("email ready")          # auto-send off by default
    portal = next(it for it in r["results"] if it["channel"] == "portal")
    app = tracker.get(portal["application_id"])
    import json
    kit = json.loads(app["kit"])
    assert kit["answers"]["Full name"] == "Arjun Mehta" and kit["resume_pdf"].endswith("/pdf")
    assert app["status"] == "saved"                                 # portal jobs are never marked applied by the bot
    # running again doesn't duplicate tracker rows
    before = len(tracker.list_all())
    autoapply.run(n=10, min_score=0)
    assert len(tracker.list_all()) == before


def test_autoapply_auto_send_and_chat_command(ready):
    _share(ready)
    ready.put("/api/settings", json={"auto_send": True})
    r = ready.post("/api/chat", json={"message": "apply to my top 3 matches above 0"}).json()
    assert "prepared" in r["reply"] and r["autoapply"]["count"] == 3
    sent = [it for it in r["autoapply"]["results"] if it["channel"] == "email"]
    for it in sent:
        assert it["result"].startswith("simulated")
    assert ready.post("/api/autoapply", json={"n": 2, "dry_run": True}).json()["preview"] is not None


# --- prep -------------------------------------------------------------------
def test_prep_topics_dsa_streak_and_drives(ready, monkeypatch):
    assert prep.track_for("Data Analyst Intern") == "data"
    assert prep.track_for("ML Intern") == "ml"
    assert prep.track_for("SDE-1") == "sde"
    t = prep.topics_for("Backend Intern", "Python, Kubernetes")
    assert {"skill": "Kubernetes", "have": False} in t["job_skills"]
    today = dt.date(2026, 12, 16)
    monkeypatch.setattr(tracker, "today", lambda: today)
    for d in (0, 1, 2, 4):
        prep.dsa_add(title=f"P{d}", topic="Graphs", solved_on=(today - dt.timedelta(days=d)).isoformat())
    s = prep.dsa_stats()
    assert s["streak"] == 3 and s["total"] == 4 and s["by_topic"]["Graphs"] == 4
    ok = ready.post("/api/prep/drives", json={"company": "Acme", "min_cgpa": "7.5", "branches": "CSE, IT",
                                              "register_by": "2026-12-18"}).json()
    no = ready.post("/api/prep/drives", json={"company": "Strict", "min_cgpa": "9.0"}).json()
    mech = ready.post("/api/prep/drives", json={"company": "Core", "branches": "Mechanical"}).json()
    assert ok["eligible"] is True and no["eligible"] is False and mech["eligible"] is False
    assert [d["company"] for d in prep.drive_reminders()] == ["Acme"]
    assert ready.get("/api/prep").json()["dsa"]["total"] == 4


# --- stats ------------------------------------------------------------------
def test_stats_by_source_and_resume(ready):
    jobs_ = ready.get("/api/jobs").json()["jobs"]
    a1 = tracker.create(job_id=jobs_[0]["job"]["id"])
    a2 = tracker.create(job_id=jobs_[1]["job"]["id"])
    a3 = tracker.create(title="Manual", company="M")
    v = tailor.tailor(jobs_[0]["job"] | {"description": "Python"})
    tracker.update(a1["id"], status="interview", resume_version_id=v["id"])
    tracker.update(a2["id"], status="applied")
    tracker.update(a3["id"], status="applied")
    ready.post(f"/api/applications/{a3['id']}/replied")
    s = ready.get("/api/stats").json()
    assert s["sent"] == 3 and s["replies"] == 2 and s["reply_rate"] == 67
    res = {g["name"]: g for g in s["by_resume"]}
    assert res["Tailored resume"]["reply_rate"] == 100 and res["Base resume"]["reply_rate"] == 50
    assert all(g["small_sample"] for g in s["by_source"])
    assert len(s["weekly"]) == 8


def test_migration_adds_columns_to_old_db(tmp_path, monkeypatch):
    import sqlite3
    monkeypatch.setenv("JOBPILOT_DATA_DIR", str(tmp_path / "old"))
    db.config.reload()
    (tmp_path / "old").mkdir()
    con = sqlite3.connect(tmp_path / "old" / "jobpilot.db")
    con.execute("CREATE TABLE applications (id INTEGER PRIMARY KEY, job_id INTEGER, title TEXT, company TEXT, status TEXT)")
    con.commit(); con.close()
    db.init()
    with db.get() as c:
        cols = {r["name"] for r in c.execute("PRAGMA table_info(applications)")}
    assert {"resume_version_id", "replied_at", "kit"} <= cols
