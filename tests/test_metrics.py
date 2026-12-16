"""`sidequest metrics` reads only local records; these tests use small made-up logs and a temporary database."""
from __future__ import annotations

import json

from sidequest import metrics
from sidequest.db import DB

DAILY = """=== Mon morning run ===
08:00:00 INFO == source ==
08:00:00 INFO web search agents: 2 titles
09:30:00 INFO   'Product Manager': 1 postings
09:30:05 INFO sourced 80 ATS + 1 web postings; 20 outside United States dropped; 5 new
09:31:00 INFO tailoring 2 resumes (of 2 eligible)
10:00:00 INFO   PM, Growth @ Acme: 10% -> 40%
10:10:00 WARNING tailoring failed: every draft added unsupported keywords; not saving a resume for this job
10:20:00 INFO usage this run: 12 Claude calls, 1 input + 2 output tokens (+3 cached), 4 web searches, 0 page fetches, 99 s; API-price equivalent $0.250
10:20:01 INFO report: 1 manual-apply, 1 auto-apply, 0 rejected (no sponsorship). See out
10:20:02 INFO website sync: 0 website edits pulled; pushed 1
"""

CRASH_OVERNIGHT = """23:00:00 INFO == source ==
00:30:00 INFO sourced 10 ATS + 0 web postings; 0 outside United States dropped; 2 new
Traceback (most recent call last):
FileNotFoundError: resume
"""

FILLER = """Traceback (most recent call last):
UnboundLocalError: cfg
21:58:07 INFO auto-fill request #1: PM at Acme
21:58:21 INFO   filled: resume, first_name, last_name, email; waiting for you to submit
22:01:21 INFO   outcome: applied
22:02:00 INFO auto-fill request #2: PM at Beta
22:02:10 INFO   filled: resume, email; waiting for you to submit
22:03:10 INFO   outcome: closed
"""

WORKER = """14:00:00 INFO website request #2: https://example.test/a
14:00:01 WARNING   request #2 failed: Package not found
15:00:00 INFO website request #2: https://example.test/a
15:02:00 INFO   done: PM at Acme -> out.docx
"""


def make_root(tmp_path):
    logs = tmp_path / "data" / "logs"
    logs.mkdir(parents=True)
    (logs / "run_2026-12-12.log").write_text(DAILY)
    (logs / "run_2026-12-13.log").write_text(CRASH_OVERNIGHT)
    (logs / "filler_2026-12-13.log").write_text(FILLER)
    (logs / "worker_2026-12-13.log").write_text(WORKER)
    usage = [{"ts": 1797000000, "stage": "tailor", "calls": 2, "cost_equiv_usd": 0.2, "seconds": 120, "web_searches": 0},
             {"ts": 1797000100, "stage": "sponsorship", "calls": 1, "cost_equiv_usd": 0.1, "seconds": 60, "web_searches": 3}]
    (tmp_path / "data" / "usage_log.jsonl").write_text("\n".join(json.dumps(u) for u in usage))
    db = DB(tmp_path / "data" / "sidequest.db")
    rows = [  # id, company, sponsorship, evidence, before, after, status, posted, applied
        ("a", "Acme", "sponsors", "Job description: we sponsor", 10, 40, "applied", "2026-12-01", "2026-12-04"),
        ("b", "Beta", "sponsors", "Employer history (medium): LCAs", 20, 30, "tailored", "2026-12-02", None),
        ("c", "Gamma", "unknown", "Not checked", None, None, "eligible", "2026-12-03", None),
    ]
    db.conn.executemany("INSERT INTO jobs (id, company, sponsorship, sponsorship_evidence, match_before, match_after, "
                        "status, posted_at, applied_at) VALUES (?,?,?,?,?,?,?,?,?)", rows)
    db.conn.commit()
    db.conn.close()
    return tmp_path


def test_parse_runs_finished_and_crashed_overnight(tmp_path):
    root = make_root(tmp_path)
    [done] = metrics.parse_runs(root / "data/logs/run_2026-12-12.log")
    assert (done.outcome, done.daily, done.ats, done.web, done.dropped, done.new) == ("done", True, 80, 1, 20, 5)
    assert (done.tailored, done.tailor_failed, done.calls, done.searches, done.cost) == (1, 1, 12, 4, 0.25)
    assert done.minutes == 140.0 + 1 / 60  # 08:00:00 to 10:20:01; the sync line after the report is not a new run
    assert done.sourcing_minutes == 90 + 5 / 60

    [crashed] = metrics.parse_runs(root / "data/logs/run_2026-12-13.log")
    assert crashed.outcome == "crashed"
    assert crashed.minutes == 90  # 23:00 to 00:30 the next day


def test_fills_count_fields_review_time_and_crashes(tmp_path):
    root = make_root(tmp_path)
    fills, crashes = metrics.parse_fills(root / "data/logs/filler_2026-12-13.log")
    assert crashes == 1
    assert [(f.fields, f.review_s, f.outcome) for f in fills] == [(4, 180, "applied"), (2, 60, "closed")]


def test_requests_count_retries_as_attempts(tmp_path):
    root = make_root(tmp_path)
    reqs = metrics.parse_requests(root / "data/logs/worker_2026-12-13.log")
    assert [(r.ok, r.seconds) for r in reqs] == [(False, 1), (True, 120)]
    assert reqs[0].error == "Package not found"


def test_time_saved_is_not_claimed_without_your_timings(tmp_path):
    m = metrics.collect(make_root(tmp_path))
    text = metrics.render(m)
    assert "Not measured" in text and "Estimated manual time replaced" not in text
    assert metrics.task_counts(m) == {"review_posting": 7, "check_sponsorship": 2, "tailor_resume": 2,
                                      "fill_application": 2}


def test_time_saved_uses_only_the_tasks_you_timed(tmp_path):
    m = metrics.collect(make_root(tmp_path))
    text = metrics.render(m, {"review_posting": 3, "tailor_resume": 30, "check_sponsorship": None})
    # 7 postings x 3 min + 2 resumes x 30 min = 81 min; sponsorship and forms were not timed.
    assert "Estimated manual time replaced: 81 min" in text
    assert "| sponsorship checks done for you | 2 | not timed | — |" in text
    assert "reviewing auto-filled forms: 4 min" in text  # 180 s + 60 s


def test_cost_and_results(tmp_path):
    text = metrics.render(metrics.collect(make_root(tmp_path)))
    assert "| Per tailored resume (all stages) | $0.150 |" in text  # $0.30 / 2 resumes
    assert "| Per application sent | $0.300 |" in text
    assert "| Posting date → you applied, median | 3 days |" in text
    assert "| Pipeline runs finished / crashed / unfinished | 1 / 1 / 0 |" in text
    assert "| Auto-fill outcomes: submitted / closed unsent / failed | 1 / 1 / 0 |" in text
    assert "plan (" not in text  # no plan price given, so no plan row


def test_plan_cost_per_application(tmp_path):
    text = metrics.render(metrics.collect(make_root(tmp_path)), plan_usd_per_month=20)
    # 1 application on one day = 30 a month at that pace; $20 / 30
    assert "| Your plan ($20/month) per application, at 30 applications/month | $0.67 |" in text


def test_sourced_line_with_indeed():
    m = metrics.SOURCED.search("sourced 56 ATS + 17 Indeed + 1 web postings; 9 outside United States dropped; 12 new")
    assert (m[1], m[2], m[3], m[4], m[5]) == ("56", "17", "1", "9", "12")
    old = metrics.SOURCED.search("sourced 80 ATS + 1 web postings; 20 outside United States dropped; 5 new")
    assert (old[1], old[2], old[3], old[5]) == ("80", None, "1", "5")
