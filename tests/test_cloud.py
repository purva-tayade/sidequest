"""Website sync and the request worker, against a real Postgres (skipped when none is reachable).

Uses TEST_DATABASE_URL, default: the local dev server on port 54329 (data/pgdev). Never the website's database.
"""
import os
from datetime import date
from pathlib import Path

import pytest

from conftest import JOB_URL, FakeLLM
from sidequest import cloud
from sidequest.db import DB
from sidequest.models import Job

URL = os.environ.get("TEST_DATABASE_URL", "postgresql://sidequest@localhost:54329/sidequest_test")


@pytest.fixture
def pg():
    psycopg = pytest.importorskip("psycopg")
    try:
        conn = cloud.connect(URL)
    except psycopg.OperationalError:
        pytest.skip("no test Postgres reachable")
    conn.execute("DROP TABLE IF EXISTS jobs, companies, resumes, tailor_requests, fill_requests, usage_days, sync_log")
    conn.commit()
    cloud.ensure_schema(conn)
    yield conn
    conn.close()


@pytest.fixture
def local(tmp_path):
    (tmp_path / "data").mkdir()
    db = DB(tmp_path / "data" / "sidequest.db")
    return db, tmp_path


def add(db, root, n=1, resume=True):
    ids = []
    for i in range(n):
        j = Job(url=f"https://boards.greenhouse.io/acme/jobs/{i}", title=f"PM {i}", company="Acme", location="Remote",
                posted_at=date.today().isoformat(), source="greenhouse", ats="greenhouse", description="d" * 50)
        db.add_job(j)
        fields = {"status": "tailored"}
        if resume:
            p = root / f"r{i}.docx"
            p.write_bytes(b"docx-bytes-" + str(i).encode())
            fields["resume_path"] = str(p)
        db.update(j.id, **fields)
        ids.append(j.id)
    return ids


def test_push_copies_jobs_and_resumes(pg, local):
    db, root = local
    ids = add(db, root, n=2)
    r = cloud.Sync(db, root, pg).run()
    assert (r["jobs"], r["resumes"]) == (2, 2)
    row = pg.execute("SELECT status, resume_file, date_verified FROM jobs WHERE id=%s", (ids[0],)).fetchone()
    assert row == {"status": "tailored", "resume_file": "r0.docx", "date_verified": True}
    assert bytes(pg.execute("SELECT content FROM resumes WHERE job_id=%s", (ids[1],)).fetchone()["content"]) == b"docx-bytes-1"


def test_second_push_sends_only_changes(pg, local):
    db, root = local
    ids = add(db, root, n=3)
    # A push re-sends rows changed in the same millisecond it starts (so none are missed): date the new rows a
    # second earlier so only the edit below counts as a change.
    db.conn.execute("UPDATE jobs SET updated = strftime('%Y-%m-%d %H:%M:%f', 'now', '-1 second')")
    db.conn.commit()
    cloud.Sync(db, root, pg).run()
    db.update(ids[0], match_after=90.0)
    r = cloud.Sync(db, root, pg).run()
    assert (r["jobs"], r["resumes"]) == (1, 0)  # the resume didn't change, so it isn't re-uploaded


def test_website_status_edits_flow_back(pg, local):
    db, root = local
    a, b, c = add(db, root, n=3)
    cloud.Sync(db, root, pg).run()
    pg.execute("UPDATE jobs SET user_status='Applied', user_updated=now() WHERE id=%s", (a,))
    pg.execute("UPDATE jobs SET user_status='Skipped', user_updated=now() WHERE id=%s", (b,))
    pg.execute("UPDATE jobs SET notes='call recruiter', user_updated=now() WHERE id=%s", (c,))
    pg.commit()
    r = cloud.Sync(db, root, pg).run()
    status = {j["id"]: j["status"] for j in db.jobs()}
    assert (status[a], status[b], status[c]) == ("applied", "skipped", "tailored")
    assert r["pulled"] == 2
    # Pushing back the new local statuses keeps the website's own edits.
    assert pg.execute("SELECT notes FROM jobs WHERE id=%s", (c,)).fetchone()["notes"] == "call recruiter"


def test_not_applied_on_the_website_undoes_applied(pg, local):
    db, root = local
    a, = add(db, root)
    db.update(a, status="applied")
    cloud.Sync(db, root, pg).run()
    pg.execute("UPDATE jobs SET user_status='Not applied', user_updated=now() WHERE id=%s", (a,))
    pg.commit()
    cloud.Sync(db, root, pg).run()
    assert db.jobs()[0]["status"] == "tailored"


def test_applying_on_the_mac_updates_the_website_status(pg, local):
    db, root = local
    a, = add(db, root)
    cloud.Sync(db, root, pg).run()
    db.update(a, status="applied")
    cloud.Sync(db, root, pg).run()
    assert pg.execute("SELECT user_status FROM jobs WHERE id=%s", (a,)).fetchone()["user_status"] == "Applied"


def test_worker_runs_requests_and_reports_failures(pg, local, cfg, fake_web):
    db, root = local
    pg.execute("INSERT INTO tailor_requests (job_posting_url) VALUES (%s), (%s)", (JOB_URL, "not-a-url"))
    pg.commit()
    n = cloud.run_worker(cfg, root, db, FakeLLM(delay=0), root / "out", url=URL)
    reqs = pg.execute("SELECT status, error, job_id FROM tailor_requests ORDER BY id").fetchall()
    assert n == 2
    assert reqs[0]["status"] == "done" and reqs[0]["job_id"]
    assert reqs[1]["status"] == "failed" and "job_posting_url" in reqs[1]["error"]
    # The tailored resume is on the website.
    assert pg.execute("SELECT count(*) AS n FROM resumes WHERE job_id=%s", (reqs[0]["job_id"],)).fetchone()["n"] == 1


def test_stale_running_request_is_requeued(pg):
    pg.execute("INSERT INTO tailor_requests (job_posting_url, status, started) VALUES (%s, 'running', now() - interval '2 hours')",
               (JOB_URL,))
    pg.commit()
    assert cloud.requeue_stale(pg) == 1
    assert pg.execute("SELECT status FROM tailor_requests").fetchone()["status"] == "pending"


def test_a_different_database_gets_everything(pg, local):
    db, root = local
    add(db, root, n=2)
    cloud.Sync(db, root, pg).run()
    import psycopg
    with psycopg.connect(URL, autocommit=True) as admin:  # CREATE DATABASE can't run in a transaction
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname='sidequest_test_other'").fetchone():
            admin.execute("CREATE DATABASE sidequest_test_other")
    other_url = URL.rsplit("/", 1)[0] + "/sidequest_test_other"
    with cloud.connect(other_url) as other:
        other.execute("DROP TABLE IF EXISTS jobs, companies, resumes, tailor_requests, fill_requests, usage_days, sync_log")
        other.commit()
        cloud.ensure_schema(other)
        assert cloud.Sync(db, root, other).run()["jobs"] == 2


# ---------- "auto-fill on my Mac" ----------

PROFILE = {"name": "Test Person", "email": "t@example.com"}


def queue_fill(pg, job_id):
    pg.execute("INSERT INTO fill_requests (job_id) VALUES (%s)", (job_id,))
    pg.commit()


def fills(pg):
    return {r["job_id"]: r for r in pg.execute("SELECT * FROM fill_requests ORDER BY id").fetchall()}


def test_filler_marks_applied_only_after_you_submit(pg, local):
    db, root = local
    ids = add(db, root, n=2)
    cloud.Sync(db, root, pg).run()  # the jobs are on the website, where you click the button
    for j in ids:
        queue_fill(pg, j)
    queue_fill(pg, "not-on-this-mac")
    opened, notes = [], []
    outcomes = {ids[0]: "applied", ids[1]: "closed"}

    def session(job, profile, on_open):
        assert profile == PROFILE
        on_open(["resume", "email"])
        opened.append(job["id"])
        assert fills(pg)[job["id"]]["status"] == "open"  # the website shows it's waiting for you
        return outcomes[job["id"]]

    n = cloud.run_filler({"profile": PROFILE}, root, db, URL, session=session,
                         notify=lambda t, m: notes.append(t))
    assert n == 3 and opened == ids and len(notes) == 2
    f = fills(pg)
    assert (f[ids[0]]["status"], f[ids[0]]["filled"]) == ("applied", "resume, email")
    assert f[ids[1]]["status"] == "closed"
    assert f["not-on-this-mac"]["status"] == "failed"
    assert db.conn.execute("SELECT status FROM jobs WHERE id=?", (ids[0],)).fetchone()[0] == "applied"
    assert db.conn.execute("SELECT status FROM jobs WHERE id=?", (ids[1],)).fetchone()[0] == "tailored"
    # applying was pushed, so the website shows it as Applied
    assert pg.execute("SELECT user_status FROM jobs WHERE id=%s", (ids[0],)).fetchone()["user_status"] == "Applied"


def test_filler_refuses_jobs_without_a_resume_or_marked_manual(pg, local):
    db, root = local
    a, b = add(db, root, n=2)
    db.update(a, resume_path=None)
    db.update(b, manual_reason="Workday account needed")
    queue_fill(pg, a); queue_fill(pg, b)
    n = cloud.run_filler({"profile": PROFILE}, root, db, URL, session=lambda *a: pytest.fail("opened a browser"))
    f = fills(pg)
    assert n == 2 and "No tailored resume" in f[a]["error"] and "Workday" in f[b]["error"]


def test_filler_cleans_up_after_a_crash_and_worker_starts_it(pg, local, cfg):
    db, root = local
    [j] = add(db, root)
    queue_fill(pg, j)
    pg.execute("UPDATE fill_requests SET status='open'"); pg.commit()  # a filler that died mid-wait
    queue_fill(pg, j)
    started = []
    cloud.run_worker(cfg, root, db, None, root, URL, on_fills_pending=lambda: started.append(1))
    assert started == [1]
    cloud.run_filler({"profile": PROFILE}, root, db, URL, session=lambda job, p, on_open: "timeout")
    statuses = [r["status"] for r in pg.execute("SELECT status FROM fill_requests ORDER BY id").fetchall()]
    assert statuses == ["failed", "closed"]


def test_applying_on_the_website_skips_the_same_role_elsewhere(pg, local):
    db, root = local
    a, b = add(db, root, n=2)
    db.update(b, title="PM 0")  # same role as a, posted under another link
    cloud.Sync(db, root, pg).run()
    pg.execute("UPDATE jobs SET user_status='Applied', user_updated=now() WHERE id=%s", (a,)); pg.commit()
    cloud.Sync(db, root, pg).run()
    assert db.conn.execute("SELECT status FROM jobs WHERE id=?", (b,)).fetchone()[0] == "skipped"
    assert pg.execute("SELECT user_status FROM jobs WHERE id=%s", (b,)).fetchone()["user_status"] == "Skipped"


def test_interviewing_or_rejected_on_the_website_is_kept(pg, local):
    db, root = local
    a, b = add(db, root, n=2)
    cloud.Sync(db, root, pg).run()
    pg.execute("UPDATE jobs SET user_status='Rejected', user_updated=now() WHERE id=%s", (a,))
    pg.execute("UPDATE jobs SET user_status='Interviewing', user_updated=now() WHERE id=%s", (b,)); pg.commit()
    cloud.Sync(db, root, pg).run()  # pull: both applied on the Mac; push: status column changes
    got = {r["id"]: r["user_status"] for r in pg.execute("SELECT id, user_status FROM jobs").fetchall()}
    assert (got[a], got[b]) == ("Rejected", "Interviewing")
