"""SQLite storage. One file (data/copilot.db), plain tables you can open in any SQLite browser.

Companies are linked by their *name* (applications.company = companies.name), so the data stays
readable in SQL and in exports. Renaming a company on the Companies page updates every table.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import date, datetime

import pandas as pd

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    sector TEXT, size TEXT, hq TEXT,
    priority INTEGER,                 -- 1 = dream company … 3 = maybe
    website TEXT, careers_url TEXT,
    ats TEXT, ats_slug TEXT,          -- where the jobs are fetched from (see copilot/fetchers.py)
    linkedin_url TEXT,
    description TEXT, notes TEXT,
    fetch_status TEXT, fetch_error TEXT, last_fetched TEXT, jobs_found INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    company TEXT, title TEXT,
    kind TEXT,                        -- Recruiter / Hiring manager / Referral / Peer / Other
    email TEXT, linkedin_url TEXT,
    last_contact TEXT, next_follow_up TEXT,
    notes TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    role TEXT,
    applied_on TEXT,
    stage TEXT,                       -- furthest stage reached (config: pipeline.stages)
    status TEXT,                      -- Active / Rejected / Ghosted / … (config: pipeline.statuses)
    last_update TEXT,                 -- last time anything happened
    first_response TEXT,              -- date of the first real answer (not the auto-acknowledgement)
    next_step TEXT, next_step_date TEXT,
    link TEXT, contact TEXT, notes TEXT,
    job_id INTEGER,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    company TEXT NOT NULL,
    ats TEXT, ext_id TEXT,
    title TEXT, location TEXT, department TEXT, url TEXT,
    posted_on TEXT, description TEXT,
    first_seen TEXT, last_seen TEXT, closed_on TEXT,
    in_scope INTEGER, score INTEGER, score_reasons TEXT,
    status TEXT DEFAULT 'New',        -- New / Saved / Applied / Dismissed
    UNIQUE (company, ext_id)
);
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    due TEXT, done INTEGER DEFAULT 0,
    company TEXT, application_id INTEGER,
    source TEXT DEFAULT 'manual',     -- manual / inbox / follow-up
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS inbox (
    id INTEGER PRIMARY KEY,
    msg_id TEXT UNIQUE,
    received TEXT, sender TEXT, subject TEXT, snippet TEXT,
    category TEXT, action TEXT, detail TEXT,
    company TEXT, application_id INTEGER,
    state TEXT DEFAULT 'to review'    -- to review / done / ignored
);
"""

SQL_TYPES = {"number": "REAL", "yesno": "INTEGER"}


def connect() -> sqlite3.Connection:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_FILE)
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init() -> None:
    """Create tables, and add a column for every custom application field in the settings."""
    with closing(connect()) as con:
        con.executescript(SCHEMA)
        have = {r[1] for r in con.execute("PRAGMA table_info(applications)")}
        for f in config.app_fields():
            if f["key"] not in have:
                con.execute(f'ALTER TABLE applications ADD COLUMN "{f["key"]}" {SQL_TYPES.get(f.get("type"), "TEXT")}')
        con.commit()


def is_empty() -> bool:
    init()
    return int(scalar("SELECT COUNT(*) FROM applications") or 0) + int(scalar("SELECT COUNT(*) FROM companies") or 0) == 0


def query(sql: str, params: tuple | list = ()) -> pd.DataFrame:
    with closing(connect()) as con:
        return pd.read_sql_query(sql, con, params=params)


def scalar(sql: str, params: tuple | list = ()):
    with closing(connect()) as con:
        row = con.execute(sql, params).fetchone()
        return row[0] if row else None


def execute(sql: str, params: tuple | list = ()) -> None:
    with closing(connect()) as con:
        con.execute(sql, params)
        con.commit()


def columns(table: str) -> list[str]:
    with closing(connect()) as con:
        return [r[1] for r in con.execute(f"PRAGMA table_info({table})")]


def _clean(v):
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    if v is pd.NaT:
        return None
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, bool):
        return int(v)
    if hasattr(v, "item"):          # numpy scalars
        return v.item()
    if isinstance(v, str):
        v = v.strip()
        # dates coming back from the table editor look like 2026-12-17T00:00:00
        if len(v) >= 19 and v[4] == "-" and v[10] == "T" and v[11:19] == "00:00:00":
            return v[:10]
        return v or None
    return v


def insert(table: str, row: dict) -> int:
    cols = set(columns(table))
    row = {k: _clean(v) for k, v in row.items() if k in cols and k != "id"}
    with closing(connect()) as con:
        cur = con.execute(f'INSERT INTO {table} ({", ".join(chr(34) + k + chr(34) for k in row)}) '
                          f'VALUES ({", ".join("?" * len(row))})', list(row.values()))
        con.commit()
        return int(cur.lastrowid)


def update(table: str, row_id: int, changes: dict) -> None:
    cols = set(columns(table))
    changes = {k: _clean(v) for k, v in changes.items() if k in cols and k != "id"}
    if not changes:
        return
    sets = ", ".join(f'"{k}" = ?' for k in changes)
    execute(f"UPDATE {table} SET {sets} WHERE id = ?", [*changes.values(), int(row_id)])


def delete(table: str, row_id: int) -> None:
    execute(f"DELETE FROM {table} WHERE id = ?", [int(row_id)])


def rename_company(old: str, new: str) -> None:
    """Keep every table pointing at the company after a rename."""
    with closing(connect()) as con:
        for t in ("contacts", "applications", "jobs", "tasks", "inbox"):
            con.execute(f"UPDATE {t} SET company = ? WHERE company = ?", [new, old])
        con.commit()


def wipe() -> None:
    with closing(connect()) as con:
        for t in ("inbox", "tasks", "jobs", "applications", "contacts", "companies"):
            con.execute(f"DELETE FROM {t}")
        con.commit()


def today() -> str:
    return date.today().isoformat()
