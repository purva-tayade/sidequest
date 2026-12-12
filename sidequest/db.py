"""SQLite tracker: dedupes jobs across runs and records each job's progress."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT, apply_url TEXT, title TEXT, company TEXT, location TEXT,
    posted_at TEXT, source TEXT, ats TEXT, date_verified INTEGER,
    description TEXT,
    manual_reason TEXT,              -- NULL => auto-apply eligible
    sponsorship TEXT,                -- sponsors | does_not_sponsor | unknown
    sponsorship_evidence TEXT,
    keywords_json TEXT,
    match_before REAL, match_after REAL,
    omitted_keywords TEXT,
    resume_path TEXT,
    status TEXT DEFAULT 'new',       -- new | rejected | eligible | tailored | applied | skipped | out_of_area | expired
    applied_at TEXT,
    first_seen TEXT DEFAULT (datetime('now')),
    updated TEXT DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS companies (
    name TEXT PRIMARY KEY, country TEXT, verdict TEXT, confidence TEXT, evidence TEXT, sources TEXT,
    checked TEXT DEFAULT (datetime('now'))
);
"""


COMPANY_SUFFIX = re.compile(r"\b(inc|llc|ltd|corp|corporation|co|company|plc|gmbh)\b")


def role_key(company: str | None, title: str | None) -> tuple[str, str]:
    """Same company and same title = the same role, even when it is posted once per city or under several links."""
    def norm(text: str) -> str:
        return " ".join(re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).split())
    return " ".join(COMPANY_SUFFIX.sub(" ", norm(company)).split()), norm(title)


NOW = "strftime('%Y-%m-%d %H:%M:%f','now')"  # UTC with milliseconds: website sync sends rows changed since its last run


class DB:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        # Agents run in worker threads; one lock serializes every use of the connection.
        self.conn = sqlite3.connect(path, check_same_thread=False, timeout=30)  # the worker and a daily run may overlap
        self.lock = threading.RLock()
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(jobs)")}
        if "applied_at" not in cols:
            self.conn.execute("ALTER TABLE jobs ADD COLUMN applied_at TEXT")
            self.conn.commit()

    def add_job(self, job: Job) -> bool:
        """Insert if new. Returns True when the job wasn't seen before."""
        with self.lock:
            return self._add_job(job)

    def _add_job(self, job: Job) -> bool:
        cur = self.conn.execute(
            """INSERT OR IGNORE INTO jobs (id,url,apply_url,title,company,location,posted_at,source,ats,
               date_verified,description,manual_reason,updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,""" + NOW + ")",
            (job.id, job.url, job.apply_url, job.title, job.company, job.location, job.posted_at,
             job.source, job.ats, int(job.date_verified), job.description, job.manual_reason()),
        )
        self.conn.commit()
        return cur.rowcount == 1

    def update(self, job_id: str, **fields):
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.lock:
            self.conn.execute(f"UPDATE jobs SET {cols}, updated={NOW} WHERE id=?", (*fields.values(), job_id))
            self.conn.commit()

    def skip_repeats_of_applied(self) -> list[sqlite3.Row]:
        """Move open listings of a role you've applied to (same company and title, e.g. the same job posted
        for another city) to skipped, so they stop showing up as jobs to apply to. Returns the jobs moved."""
        with self.lock:
            applied = {role_key(r["company"], r["title"])
                       for r in self.conn.execute("SELECT company, title FROM jobs WHERE status='applied'")}
            repeats = [r for r in self.conn.execute(
                "SELECT * FROM jobs WHERE status IN ('new','eligible','tailored')").fetchall()
                if role_key(r["company"], r["title"]) in applied]
            for r in repeats:
                self.update(r["id"], status="skipped")
        return repeats

    def jobs(self, where: str = "1=1", params: tuple = (), order: str = "posted_at DESC") -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(f"SELECT * FROM jobs WHERE {where} ORDER BY {order}", params).fetchall()

    def company(self, name: str, country: str):
        with self.lock:
            return self.conn.execute(
                "SELECT * FROM companies WHERE name=? AND country=? AND checked > datetime('now','-30 days')",
                (name.lower(), country.lower()),
            ).fetchone()

    def save_company(self, name: str, country: str, verdict):
        with self.lock:
            self._save_company(name, country, verdict)

    def _save_company(self, name: str, country: str, verdict):
        self.conn.execute(
            "INSERT OR REPLACE INTO companies (name,country,verdict,confidence,evidence,sources) VALUES (?,?,?,?,?,?)",
            (name.lower(), country.lower(), verdict.verdict, verdict.confidence, verdict.evidence,
             json.dumps(verdict.sources)),
        )
        self.conn.commit()
