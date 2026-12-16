"""Referral contacts (people who might refer you). Simple CRUD."""
from __future__ import annotations

from typing import Any

from . import db

FIELDS = {"name", "company", "role", "email", "phone", "profile_url", "status", "notes", "source_text"}
STATUSES = {"to_contact", "asked", "referred", "declined"}


def list_all() -> list[dict[str, Any]]:
    with db.get() as c:
        return db.rows(c.execute("SELECT * FROM contacts ORDER BY id DESC"))


def create(**f) -> dict[str, Any]:
    data = {k: (v or "") for k, v in f.items() if k in FIELDS}
    if not (data.get("name") or data.get("email") or data.get("phone") or data.get("profile_url")):
        raise ValueError("a contact needs at least a name, email, phone or profile link")
    if data.get("status") and data["status"] not in STATUSES:
        raise ValueError("bad status")
    with db.get() as c:
        # same email or profile already saved -> reuse
        for key in ("email", "profile_url"):
            if data.get(key):
                r = c.execute(f"SELECT id FROM contacts WHERE {key}=?", (data[key],)).fetchone()
                if r:
                    return get(r["id"])
        cols = list(data)
        cur = c.execute(f"INSERT INTO contacts ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(data.values()))
        cid = cur.lastrowid
    return get(cid)


def get(cid: int) -> dict[str, Any] | None:
    with db.get() as c:
        return db.row(c.execute("SELECT * FROM contacts WHERE id=?", (cid,)).fetchone())


def update(cid: int, **f) -> dict[str, Any]:
    data = {k: v for k, v in f.items() if k in FIELDS and v is not None}
    if data.get("status") and data["status"] not in STATUSES:
        raise ValueError("bad status")
    if not get(cid):
        raise KeyError(cid)
    if data:
        with db.get() as c:
            c.execute(f"UPDATE contacts SET {', '.join(f'{k}=?' for k in data)} WHERE id=?", [*data.values(), cid])
    return get(cid)


def delete(cid: int) -> None:
    with db.get() as c:
        c.execute("DELETE FROM contacts WHERE id=?", (cid,))
