"""Sync between this Mac's SQLite tracker and the website's Postgres database.

The agents keep running here, on the local database, exactly as before. Sync copies results up and your
website edits down:

  pull  website -> Mac   your status changes (Applied, Skipped, ...) become local statuses, like Excel edits do
  push  Mac -> website   jobs, sponsorship verdicts, tailored resumes (.docx bytes), daily usage

Ownership: the pipeline owns every job column it already had; the website owns user_status and notes.
Push never overwrites the website's columns, except that applying or skipping on the Mac updates user_status.

The website's "tailor this job" requests wait in tailor_requests; `sidequest worker` runs them here
(on the Claude plan) and pushes the results.

"Auto-fill on my Mac" requests wait in fill_requests; the worker starts `sidequest fill`, which opens each
application form in Chrome on this Mac, fills it, and waits for you to submit it yourself. It never submits.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .db import NOW

log = logging.getLogger("sidequest")

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    url TEXT, apply_url TEXT, title TEXT, company TEXT, location TEXT,
    posted_at TEXT, source TEXT, ats TEXT, date_verified BOOLEAN,
    description TEXT, manual_reason TEXT,
    sponsorship TEXT, sponsorship_evidence TEXT, keywords_json TEXT,
    match_before REAL, match_after REAL, omitted_keywords TEXT,
    resume_file TEXT, status TEXT, applied_at TEXT, first_seen TEXT, updated TEXT,
    user_status TEXT, notes TEXT, user_updated TIMESTAMPTZ,   -- owned by the website
    synced_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs (status);
CREATE TABLE IF NOT EXISTS companies (
    name TEXT, country TEXT, verdict TEXT, confidence TEXT, evidence TEXT, sources TEXT, checked TEXT,
    PRIMARY KEY (name, country)
);
CREATE TABLE IF NOT EXISTS resumes (
    job_id TEXT PRIMARY KEY, filename TEXT NOT NULL, sha1 TEXT NOT NULL, content BYTEA NOT NULL,
    uploaded TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS tailor_requests (
    id BIGSERIAL PRIMARY KEY,
    job_posting_url TEXT NOT NULL,
    personal_writeup TEXT,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | running | done | failed
    error TEXT, job_id TEXT,
    created TIMESTAMPTZ NOT NULL DEFAULT now(), started TIMESTAMPTZ, finished TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS fill_requests (
    id BIGSERIAL PRIMARY KEY,
    job_id TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | open | applied | closed | failed
    error TEXT, filled TEXT,
    created TIMESTAMPTZ NOT NULL DEFAULT now(), started TIMESTAMPTZ, finished TIMESTAMPTZ
);
CREATE TABLE IF NOT EXISTS usage_days (
    day DATE, stage TEXT, calls INT, web_searches INT, output_tokens BIGINT, cost_equiv_usd REAL, seconds REAL,
    PRIMARY KEY (day, stage)
);
CREATE TABLE IF NOT EXISTS sync_log (
    id BIGSERIAL PRIMARY KEY, at TIMESTAMPTZ NOT NULL DEFAULT now(), host TEXT,
    pulled INT, jobs INT, resumes INT, companies INT
);
"""

PIPELINE_COLS = ["url", "apply_url", "title", "company", "location", "posted_at", "source", "ats", "date_verified",
                 "description", "manual_reason", "sponsorship", "sponsorship_evidence", "keywords_json",
                 "match_before", "match_after", "omitted_keywords", "resume_file", "status", "applied_at",
                 "first_seen", "updated"]
# Website status -> local status. "Not applied" undoes an earlier Applied/Skipped.
APPLIED_LIKE = {"Applied", "Interviewing", "Offer", "Rejected"}
LOCAL_TO_USER = {"applied": "Applied", "skipped": "Skipped"}


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


def connect(url: str | None = None):
    import psycopg
    from psycopg.rows import dict_row
    url = url or database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not set (put it in ~/sidequest/.env)")
    # prepare_threshold=None: no server-side prepared statements, so Neon's pooled (PgBouncer) URL works too.
    return psycopg.connect(url, row_factory=dict_row, connect_timeout=15, prepare_threshold=None)


def ensure_schema(pg) -> None:
    with pg.transaction():
        pg.execute(SCHEMA)


class Sync:
    def __init__(self, db, root: Path, pg):
        self.db = db
        self.root = root
        self.pg = pg
        # One record per database, so moving from a local test database to the real one re-sends everything.
        target = hashlib.sha1(f"{pg.info.host}:{pg.info.port}/{pg.info.dbname}".encode()).hexdigest()[:10]
        self.state_path = root / "data" / f"cloud_sync_{target}.json"
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else {}

    def _save_state(self):
        self.state_path.write_text(json.dumps(self.state, indent=1))

    # ---------- website -> Mac ----------
    def pull(self) -> int:
        since = self.state.get("pulled_until", "1970-01-01T00:00:00+00:00")
        rows = self.pg.execute(
            "SELECT id, user_status, user_updated FROM jobs WHERE user_updated > %s ORDER BY user_updated",
            (datetime.fromisoformat(since),)).fetchall()
        changed = 0
        for r in rows:
            with self.db.lock:
                local = self.db.conn.execute("SELECT status, resume_path FROM jobs WHERE id=?", (r["id"],)).fetchone()
            if not local:
                continue
            us = r["user_status"] or ""
            if us in APPLIED_LIKE and local["status"] != "applied":
                self.db.update(r["id"], status="applied", applied_at=r["user_updated"].date().isoformat())
            elif us == "Skipped" and local["status"] != "skipped":
                self.db.update(r["id"], status="skipped")
            elif us == "Not applied" and local["status"] in ("applied", "skipped"):
                self.db.update(r["id"], status="tailored" if local["resume_path"] else "eligible", applied_at=None)
            else:
                continue
            changed += 1
        if rows:
            self.state["pulled_until"] = rows[-1]["user_updated"].isoformat()
            self._save_state()
        # Applied on the website: other listings of the same role become Skipped (sent up by the next push).
        for j in self.db.skip_repeats_of_applied():
            log.info("skipped (same role you applied to): %s @ %s (%s)", j["title"], j["company"], j["location"])
        return changed

    # ---------- Mac -> website ----------
    def push(self) -> dict:
        since = self.state.get("pushed_until", "")  # SQLite UTC text, same format as jobs.updated
        with self.db.lock:
            now = self.db.conn.execute(f"SELECT {NOW}").fetchone()[0]
            jobs = self.db.conn.execute("SELECT * FROM jobs WHERE updated >= ?", (since,)).fetchall()
            companies = self.db.conn.execute("SELECT * FROM companies").fetchall()
        known = {r["job_id"]: r["sha1"] for r in self.pg.execute("SELECT job_id, sha1 FROM resumes").fetchall()}

        job_rows, resume_rows = [], []
        for j in jobs:
            path = Path(j["resume_path"]) if j["resume_path"] else None
            row = {c: j[c] for c in PIPELINE_COLS if c != "resume_file" and c != "date_verified"}
            row["date_verified"] = bool(j["date_verified"])
            row["resume_file"] = path.name if path else None
            row["id"] = j["id"]
            job_rows.append(row)
            if path and path.is_file():
                data = path.read_bytes()
                sha = hashlib.sha1(data).hexdigest()
                if known.get(j["id"]) != sha:
                    resume_rows.append({"job_id": j["id"], "filename": path.name, "sha1": sha, "content": data})

        cols = ["id"] + PIPELINE_COLS
        updates = ", ".join(f"{c}=EXCLUDED.{c}" for c in PIPELINE_COLS)
        applied_like = ", ".join(f"'{v}'" for v in sorted(APPLIED_LIKE))
        user_status_case = " ".join(f"WHEN '{k}' THEN '{v}'" for k, v in LOCAL_TO_USER.items())
        with self.pg.transaction():
            with self.pg.cursor() as cur:
                cur.executemany(
                    f"""INSERT INTO jobs ({", ".join(cols)}) VALUES ({", ".join(f"%({c})s" for c in cols)})
                        ON CONFLICT (id) DO UPDATE SET {updates}, synced_at=now(),
                          user_status = CASE WHEN jobs.status IS DISTINCT FROM EXCLUDED.status
                                              AND EXCLUDED.status IN ('applied','skipped')
                                              -- keep Interviewing/Offer/Rejected: they already mean applied
                                              AND NOT (EXCLUDED.status = 'applied'
                                                       AND coalesce(jobs.user_status, '') IN ({applied_like}))
                                             THEN CASE EXCLUDED.status {user_status_case} END
                                             ELSE jobs.user_status END""",
                    job_rows)
                cur.executemany(
                    """INSERT INTO resumes (job_id, filename, sha1, content) VALUES (%(job_id)s, %(filename)s, %(sha1)s, %(content)s)
                       ON CONFLICT (job_id) DO UPDATE SET filename=EXCLUDED.filename, sha1=EXCLUDED.sha1,
                         content=EXCLUDED.content, uploaded=now()""", resume_rows)
                cur.executemany(
                    """INSERT INTO companies (name, country, verdict, confidence, evidence, sources, checked)
                       VALUES (%(name)s, %(country)s, %(verdict)s, %(confidence)s, %(evidence)s, %(sources)s, %(checked)s)
                       ON CONFLICT (name, country) DO UPDATE SET verdict=EXCLUDED.verdict, confidence=EXCLUDED.confidence,
                         evidence=EXCLUDED.evidence, sources=EXCLUDED.sources, checked=EXCLUDED.checked""",
                    [dict(c) for c in companies])
                cur.executemany(
                    """INSERT INTO usage_days (day, stage, calls, web_searches, output_tokens, cost_equiv_usd, seconds)
                       VALUES (%(day)s, %(stage)s, %(calls)s, %(web_searches)s, %(output_tokens)s, %(cost_equiv_usd)s, %(seconds)s)
                       ON CONFLICT (day, stage) DO UPDATE SET calls=EXCLUDED.calls, web_searches=EXCLUDED.web_searches,
                         output_tokens=EXCLUDED.output_tokens, cost_equiv_usd=EXCLUDED.cost_equiv_usd, seconds=EXCLUDED.seconds""",
                    self._usage_days())
        self.state["pushed_until"] = now
        self._save_state()
        return {"jobs": len(job_rows), "resumes": len(resume_rows), "companies": len(companies)}

    def _usage_days(self, days: int = 60) -> list[dict]:
        path = self.root / "data" / "usage_log.jsonl"
        if not path.exists():
            return []
        cutoff = date.today() - timedelta(days=days)
        agg: dict = defaultdict(lambda: {"calls": 0, "web_searches": 0, "output_tokens": 0, "cost_equiv_usd": 0.0, "seconds": 0.0})
        for line in path.read_text().splitlines():
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            d = date.fromtimestamp(r["ts"])
            if d < cutoff:
                continue
            a = agg[(d, r.get("stage", "other"))]
            for k in a:
                a[k] += r.get(k, 0) or 0
        return [{"day": d, "stage": s, **a} for (d, s), a in agg.items()]

    def run(self) -> dict:
        pulled = self.pull()
        pushed = self.push()
        self.pg.execute("INSERT INTO sync_log (host, pulled, jobs, resumes, companies) VALUES (%s,%s,%s,%s,%s)",
                        (socket.gethostname(), pulled, pushed["jobs"], pushed["resumes"], pushed["companies"]))
        self.pg.commit()
        return {"pulled": pulled, **pushed}


def sync(db, root: Path, url: str | None = None) -> dict:
    with connect(url) as pg:
        ensure_schema(pg)
        return Sync(db, root, pg).run()


def sync_quietly(db, root: Path) -> None:
    """After a run: sync when configured; a sync problem never fails the run."""
    if not database_url():
        return
    from .alerts import Alerts
    alerts = Alerts(root)
    try:
        r = sync(db, root)
        log.info("website sync: %d website edits pulled; pushed %d jobs, %d resumes", r["pulled"], r["jobs"], r["resumes"])
    except Exception as e:
        log.warning("website sync failed (%s); it will catch up next time", e)
        alerts.failing("website", "sidequest: can't reach the website", "Your dashboard isn't being updated. "
                       "Results are safe on your Mac and upload once it can connect.", after_minutes=30)
    else:
        alerts.ok("website", "sidequest: website connection is back", "Your dashboard is up to date again.")


# ---------- "tailor this job" requests from the website ----------

def claim_request(pg) -> dict | None:
    """Take the oldest pending request (safe if two workers ever run at once)."""
    with pg.transaction():
        return pg.execute(
            """UPDATE tailor_requests SET status='running', started=now(), error=NULL
               WHERE id = (SELECT id FROM tailor_requests WHERE status='pending' ORDER BY id
                           FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING *""").fetchone()


def finish_request(pg, req_id: int, *, job_id: str | None = None, error: str | None = None) -> None:
    with pg.transaction():
        pg.execute("UPDATE tailor_requests SET status=%s, error=%s, job_id=%s, finished=now() WHERE id=%s",
                   ("failed" if error else "done", error, job_id, req_id))


def requeue_stale(pg, minutes: int = 60) -> int:
    """A request left 'running' by a crash or a sleeping Mac goes back in the queue."""
    with pg.transaction():
        return pg.execute(f"""UPDATE tailor_requests SET status='pending', started=NULL
                              WHERE status='running' AND started < now() - interval '{int(minutes)} minutes'""").rowcount


def run_worker(cfg: dict, root: Path, db, llm, out_dir: Path, url: str | None = None, max_jobs: int = 5,
               crew=None, on_fills_pending=None) -> int:
    """Run pending website requests (at most max_jobs per call). Returns how many were processed."""
    from .crew import TaskFailed
    from .job_crew import CrewInputs, run_crew
    from pydantic import ValidationError
    crew = crew or run_crew
    done = 0
    # Tailoring takes minutes with no database traffic, and Neon drops idle connections (and sleeps its
    # free compute), so every database step opens its own short connection instead of holding one open.
    with connect(url) as pg:
        ensure_schema(pg)
        requeue_stale(pg)
        Sync(db, root, pg).pull()
        if on_fills_pending and pending_fills(pg):
            on_fills_pending()  # in its own process: it waits for you, so it mustn't hold up tailoring
    while done < max_jobs:
        with connect(url) as pg:
            req = claim_request(pg)
        if not req:
            break
        done += 1
        log.info("website request #%d: %s", req["id"], req["job_posting_url"])
        result: dict = {}
        try:
            inputs = CrewInputs(job_posting_url=req["job_posting_url"],
                                personal_writeup=req["personal_writeup"] or None)
            res = crew(cfg, inputs, llm, root / "data", out_dir, db=db)
            result = {"job_id": res["job_id"]}
            log.info("  done: %s at %s -> %s", res["title"], res["company"], res["path"])
        except ValidationError as e:
            result = {"error": "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())}
        except TaskFailed as e:
            result = {"error": str(e)[:500]}
        except Exception as e:  # keep the worker going for the next request
            log.warning("  request #%d failed: %s", req["id"], e)
            result = {"error": f"{type(e).__name__}: {e}"[:500]}
        with connect(url) as pg:
            finish_request(pg, req["id"], **result)
    if done:
        with connect(url) as pg:
            Sync(db, root, pg).push()
    return done


# ---------- "auto-fill on my Mac" requests from the website ----------

def pending_fills(pg) -> int:
    return pg.execute("SELECT count(*) AS n FROM fill_requests WHERE status='pending'").fetchone()["n"]


def claim_fill(pg) -> dict | None:
    with pg.transaction():
        return pg.execute(
            """UPDATE fill_requests SET status='open', started=now(), error=NULL
               WHERE id = (SELECT id FROM fill_requests WHERE status='pending' ORDER BY id
                           FOR UPDATE SKIP LOCKED LIMIT 1)
               RETURNING *""").fetchone()


def set_fill(pg, req_id: int, status: str, *, error: str | None = None, filled: list[str] | None = None) -> None:
    done = status in ("applied", "closed", "failed")
    with pg.transaction():
        pg.execute("UPDATE fill_requests SET status=%s, error=%s, filled=coalesce(%s, filled), "
                   "finished=CASE WHEN %s THEN now() ELSE finished END WHERE id=%s",
                   (status, error, ", ".join(filled) if filled is not None else None, done, req_id))


def run_filler(cfg: dict, root: Path, db, url: str | None = None, session=None, on_change=None,
               notify=None, max_jobs: int = 10) -> int:
    """Open each pending auto-fill request in Chrome, one at a time. Only one filler runs at once (the caller
    holds a lock), so any request still 'open' was left by a filler that stopped (Mac restarted or crashed).

    session(job, profile, on_open) does the browser work and returns "applied" (a confirmation page appeared
    after you submitted), "closed" (you closed the window) or "timeout".
    """
    if session is None:
        from .applier import fill_and_watch as session
    with connect(url) as pg:
        ensure_schema(pg)
        with pg.transaction():
            pg.execute("UPDATE fill_requests SET status='failed', finished=now(), "
                       "error='Interrupted: the Mac stopped before you submitted' WHERE status='open'")
    done = 0
    while done < max_jobs:
        with connect(url) as pg:
            req = claim_fill(pg)
        if not req:
            break
        done += 1
        with db.lock:
            job = db.conn.execute("SELECT * FROM jobs WHERE id=?", (req["job_id"],)).fetchone()
        problem = (None if job else "This job isn't in the Mac's tracker")
        if job and not problem:
            if job["manual_reason"]:
                problem = f"Apply manually: {job['manual_reason']}"
            elif not (job["resume_path"] and Path(job["resume_path"]).exists()):
                problem = "No tailored resume for this job on the Mac"
            elif job["status"] in ("applied", "skipped"):
                problem = f"Already marked as {job['status']}"
        if problem:
            with connect(url) as pg:
                set_fill(pg, req["id"], "failed", error=problem)
            continue
        log.info("auto-fill request #%d: %s at %s", req["id"], job["title"], job["company"])

        def opened(filled: list[str], rid=req["id"], j=job):
            with connect(url) as pg:
                set_fill(pg, rid, "open", filled=filled)
            log.info("  filled: %s; waiting for you to submit", ", ".join(filled) or "nothing")
            if notify:
                notify(f"{j['title']} at {j['company']}", "Form filled in Chrome. Check it and click Submit.")

        try:
            outcome = session(job, cfg["profile"], opened)
        except Exception as e:
            log.warning("  request #%d failed: %s", req["id"], e)
            with connect(url) as pg:
                set_fill(pg, req["id"], "failed", error=f"{type(e).__name__}: {e}"[:500])
            continue
        log.info("  outcome: %s", outcome)
        if outcome == "applied":
            db.update(job["id"], status="applied", applied_at=date.today().isoformat())
            if on_change:
                try:
                    on_change()
                except Exception as e:  # e.g. the tracker is open in Excel
                    log.warning("  tracker not updated: %s", e)
        with connect(url) as pg:
            set_fill(pg, req["id"], outcome if outcome in ("applied", "closed") else "closed",
                     error=None if outcome != "timeout" else "Closed after waiting too long for a submit")
            if outcome == "applied":
                Sync(db, root, pg).push()
    return done
