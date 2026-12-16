"""Read-side helpers for stored jobs."""
from __future__ import annotations

import json
from typing import Any

from . import db


def to_api(r: dict) -> dict[str, Any]:
    out = {k: v for k, v in r.items() if k not in ("embedding", "emb_model", "description")}
    out["also_on"] = json.loads(r.get("also_on") or "[]")
    out["skills"] = json.loads(r.get("skills") or "[]")
    out["remote"] = bool(r.get("remote"))
    out["snippet"] = (r.get("description") or "")[:280]
    return out


def all_active() -> list[dict]:
    with db.get() as c:
        return db.rows(c.execute("SELECT * FROM jobs WHERE active=1"))


def get(job_id: int) -> dict | None:
    with db.get() as c:
        return db.row(c.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone())


def count() -> int:
    with db.get() as c:
        return c.execute("SELECT COUNT(*) FROM jobs WHERE active=1").fetchone()[0]
