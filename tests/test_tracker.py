import datetime as dt

import pytest

from app import tracker

DAY = dt.date(2026, 12, 16)


@pytest.fixture
def fixed_today(monkeypatch):
    state = {"d": DAY}
    monkeypatch.setattr(tracker, "today", lambda: state["d"])
    return state


def test_status_flow_sets_follow_up(fixed_today):
    a = tracker.create(title="SDE Intern", company="Acme")
    assert a["status"] == "saved" and a["follow_up_at"] == ""
    a = tracker.update(a["id"], status="applied")
    assert a["applied_at"] == "2026-12-16" and a["follow_up_at"] == "2026-12-23"
    assert tracker.reminders()["follow_ups"] == []
    fixed_today["d"] = DAY + dt.timedelta(days=7)
    due = tracker.reminders()["follow_ups"]
    assert [x["id"] for x in due] == [a["id"]]
    a = tracker.followed_up(a["id"])
    assert a["follow_up_at"] == "2026-12-30"
    assert tracker.reminders()["follow_ups"] == []
    a = tracker.update(a["id"], status="rejected")
    assert a["follow_up_at"] == ""
    kinds = [e["kind"] for e in a["events"]]
    assert kinds == ["created", "status", "followed_up", "status"]


def test_deadline_reminders(fixed_today):
    soon = tracker.create(title="A", company="X", deadline="2026-12-18")
    later = tracker.create(title="B", company="Y", deadline="2027-01-30")
    missed = tracker.create(title="C", company="Z", deadline="2026-12-15")
    applied = tracker.create(title="D", company="W", deadline="2026-12-17", status="applied")
    ids = {x["id"] for x in tracker.reminders()["deadlines"]}
    assert ids == {soon["id"], missed["id"]}
    assert later["id"] not in ids and applied["id"] not in ids


def test_invalid_status_and_required_fields():
    with pytest.raises(ValueError):
        tracker.create(title="", company="X")
    a = tracker.create(title="T", company="C")
    with pytest.raises(ValueError):
        tracker.update(a["id"], status="ghosted")


def test_api_save_job_once(client):
    client.post("/api/jobs/refresh")
    job = client.get("/api/jobs").json()["jobs"][0]["job"]
    r1 = client.post("/api/applications", json={"job_id": job["id"]}).json()
    r2 = client.post("/api/applications", json={"job_id": job["id"]}).json()
    assert r1["id"] == r2["id"] and r1["title"] == job["title"] and r1["url"] == job["url"]
    r = client.patch(f"/api/applications/{r1['id']}", json={"status": "interview", "notes": "Round 1 on Friday"}).json()
    assert r["status"] == "interview" and r["follow_up_at"]
    lst = client.get("/api/applications").json()
    assert lst["counts"]["interview"] == 1
    assert client.patch("/api/applications/999", json={"status": "offer"}).status_code == 404
    assert client.post("/api/applications", json={"title": "x"}).status_code == 422
    assert client.delete(f"/api/applications/{r1['id']}").json()["ok"]


def test_contacts_api(client):
    c = client.post("/api/contacts", json={"name": "Neha Gupta", "company": "Acme", "email": "neha@acme.example"}).json()
    dup = client.post("/api/contacts", json={"name": "N. Gupta", "email": "neha@acme.example"}).json()
    assert dup["id"] == c["id"]
    assert client.post("/api/contacts", json={"company": "OnlyCompany"}).status_code == 422
    r = client.patch(f"/api/contacts/{c['id']}", json={"status": "asked"}).json()
    assert r["status"] == "asked"
    assert client.patch(f"/api/contacts/{c['id']}", json={"status": "nope"}).status_code == 422
    assert len(client.get("/api/contacts").json()["contacts"]) == 1


def test_chat_tracker_intent(client, monkeypatch):
    tracker.create(title="SDE Intern", company="Acme", deadline=(dt.date.today() + dt.timedelta(days=1)).isoformat())
    r = client.post("/api/chat", json={"message": "what are my deadlines?"}).json()
    assert "SDE Intern @ Acme" in r["reply"]
