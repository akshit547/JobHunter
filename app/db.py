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
Phase 2:
- resume_versions  tailored resumes (JSON content + plain text), one per job; id 0 = "base resume"
- drafts           application / referral emails (draft -> sent | simulated | failed)
- dsa_log          practice problems
- drives           campus placement drives
- settings         key/value app settings (auto-send switch, Gmail token)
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
CREATE TABLE IF NOT EXISTS resume_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id INTEGER,
    label TEXT NOT NULL,
    content TEXT NOT NULL,
    text TEXT NOT NULL,
    changes TEXT DEFAULT '[]',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    application_id INTEGER,
    contact_id INTEGER,
    to_email TEXT DEFAULT '',
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    resume_version_id INTEGER,
    status TEXT DEFAULT 'draft',
    error TEXT DEFAULT '',
    sent_at TEXT DEFAULT '',
    message_id TEXT DEFAULT '',
    created_at TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS dsa_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    url TEXT DEFAULT '',
    topic TEXT DEFAULT '',
    difficulty TEXT DEFAULT 'medium',
    status TEXT DEFAULT 'solved',
    notes TEXT DEFAULT '',
    solved_on TEXT DEFAULT (date('now'))
);
CREATE TABLE IF NOT EXISTS drives (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT DEFAULT '',
    drive_date TEXT DEFAULT '',
    register_by TEXT DEFAULT '',
    ctc TEXT DEFAULT '',
    min_cgpa REAL,
    branches TEXT DEFAULT '',
    status TEXT DEFAULT 'upcoming',
    notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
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


# Columns added after the first release: (table, column, type). init() adds any that are missing,
# so an existing data/jobpilot.db upgrades in place without losing anything.
MIGRATIONS = [
    ("applications", "resume_version_id", "INTEGER"),
    ("applications", "replied_at", "TEXT DEFAULT ''"),
    ("applications", "kit", "TEXT DEFAULT ''"),
]


def init() -> None:
    with get() as c:
        c.executescript(SCHEMA)
        for table, col, typ in MIGRATIONS:
            cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")


def setting(key: str, default: str = "") -> str:
    with get() as c:
        r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_setting(key: str, value: str) -> None:
    with get() as c:
        c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value))


def row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


def rows(rs) -> list[dict[str, Any]]:
    return [dict(r) for r in rs]


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)
