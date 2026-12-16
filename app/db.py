"""SQLite storage. Plain sqlite3 + hand-written SQL (no ORM) to keep it transparent.

Tables
- profile        single row (id=1) holding the editable profile as JSON
- jobs           normalized postings from every source (dedupe_key is unique)
- http_cache     raw API responses with fetch time (TTL enforced by sources/base.py)
- source_runs    last fetch status per source (shown in UI, used for rate limiting)
- applications   tracker rows (status pipeline, deadline, follow-up date)
- events         status-change history for an application
- contacts       referral contacts (from shared posts or added by hand)
- chat           chat history
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    data TEXT NOT NULL,
    resume_text TEXT DEFAULT '',
    resume_file TEXT DEFAULT '',
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    source_id TEXT NOT NULL,
    dedupe_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    location TEXT DEFAULT '',
    remote INTEGER DEFAULT 0,
    level TEXT DEFAULT '',
    employment_type TEXT DEFAULT '',
    url TEXT DEFAULT '',
    description TEXT DEFAULT '',
    posted_at TEXT DEFAULT '',
    deadline TEXT DEFAULT '',
    salary TEXT DEFAULT '',
    attribution TEXT DEFAULT '',
    also_on TEXT DEFAULT '[]',
    skills TEXT DEFAULT '[]',
    embedding BLOB,
    emb_model TEXT DEFAULT '',
    fetched_at TEXT DEFAULT (datetime('now')),
    active INTEGER DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_jobs_source ON jobs(source);
CREATE TABLE IF NOT EXISTS http_cache (
    key TEXT PRIMARY KEY,
    body TEXT NOT NULL,
    fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS source_runs (
    source TEXT PRIMARY KEY,
    last_run REAL,
    status TEXT,
    count INTEGER DEFAULT 0,
    message TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    company TEXT NOT NULL,
    url TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'saved',
    deadline TEXT DEFAULT '',
    applied_at TEXT DEFAULT '',
    follow_up_at TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    source TEXT DEFAULT '',
    contact_id INTEGER,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    detail TEXT DEFAULT '',
    at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT DEFAULT '',
    company TEXT DEFAULT '',
    role TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    profile_url TEXT DEFAULT '',
    status TEXT DEFAULT 'to_contact',
    notes TEXT DEFAULT '',
    source_text TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    payload TEXT DEFAULT '',
    at TEXT DEFAULT (datetime('now'))
);
"""


def connect() -> sqlite3.Connection:
    s = config.settings
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(s.db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def get() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with get() as c:
        c.executescript(SCHEMA)


def row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


def rows(rs) -> list[dict[str, Any]]:
    return [dict(r) for r in rs]


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)
