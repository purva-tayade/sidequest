"""`sidequest metrics`: what the agents did for you, how long it took, what it cost, and how reliable it was.

Reads only what the pipeline already records: data/sidequest.db, data/usage_log.jsonl, and the run, worker and
auto-fill logs. Nothing here calls Claude or the web.

Time saved is reported only when you have timed the manual tasks yourself (metrics.manual_minutes in
config.yaml). Without those timings it shows the task counts and says time saved isn't measured.
"""
from __future__ import annotations

import json
import re
import sqlite3
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

LINE = re.compile(r"^(\d\d):(\d\d):(\d\d) (INFO|WARNING|ERROR) (.*)$")
SOURCED = re.compile(r"sourced (\d+) ATS \+ (?:(\d+) Indeed \+ )?(\d+) web postings(?:; (\d+) outside .*? dropped)?; (\d+) new")
USAGE = re.compile(r"usage this run: (\d+) Claude calls.*?(\d+) web searches.*?equivalent \$([\d.]+)")
TAILORED = re.compile(r"^\s+.+: \d+% -> \d+%$")
NOT_A_RUN_START = ("website sync", "skipped (same role")

# Manual tasks the agents do for you, and the count that measures each.
TASKS = {
    "review_posting": "new postings screened (dates, title, location, duplicates)",
    "check_sponsorship": "sponsorship checks done for you",
    "tailor_resume": "resumes tailored",
    "fill_application": "application forms auto-filled",
}


def _secs(m: re.Match) -> int:
    return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])


class _Clock:
    """Log lines carry only a time of day; this turns them into elapsed seconds across midnight."""

    def __init__(self):
        self.prev, self.offset = None, 0

    def __call__(self, s: int) -> int:
        if self.prev is not None and s + self.offset < self.prev - 3600:
            self.offset += 86400
        self.prev = s + self.offset
        return self.prev


DAILY_LOG = re.compile(r"^run_\d{4}-\d{2}-\d{2}\.log$")  # written by daily_run.sh (the scheduled run)


def _day_of(path: Path) -> str:
    if m := re.search(r"(\d{4})-?(\d{2})-?(\d{2})", path.name):
        return "-".join(m.groups())
    return f"{datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()} ({path.stem})"


# ---------- daily pipeline runs ----------
@dataclass
class Run:
    log: str
    start: int
    daily: bool = False
    end: int = 0
    sourced_at: int | None = None
    ats: int = 0
    indeed: int = 0
    web: int = 0
    dropped: int = 0
    new: int = 0
    tailored: int = 0
    tailor_failed: int = 0
    limit_hits: int = 0
    calls: int = 0
    searches: int = 0
    cost: float = 0.0
    outcome: str = "incomplete"  # done | crashed | incomplete

    @property
    def minutes(self) -> float:
        return (self.end - self.start) / 60

    @property
    def sourcing_minutes(self) -> float | None:
        return None if self.sourced_at is None else (self.sourced_at - self.start) / 60


def parse_runs(path: Path) -> list[Run]:
    runs, cur, clock = [], None, _Clock()
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("Traceback (most recent call last)"):
            if cur:
                cur.outcome = "crashed"
                runs.append(cur)
                cur = None
            continue
        m = LINE.match(line)
        if not m:
            continue
        t, msg = clock(_secs(m)), m[5]
        if cur is None:
            if msg.startswith(NOT_A_RUN_START):
                continue
            cur = Run(log=_day_of(path), start=t, daily=bool(DAILY_LOG.match(path.name)))
        cur.end = t
        if s := SOURCED.search(msg):
            cur.ats, cur.indeed, cur.web = int(s[1]), int(s[2] or 0), int(s[3])
            cur.dropped, cur.new = int(s[4] or 0), int(s[5])
            cur.sourced_at = t
        elif u := USAGE.search(msg):
            cur.calls, cur.searches, cur.cost = int(u[1]), int(u[2]), float(u[3])
        if "usage limit" in msg:
            cur.limit_hits += 1
        if msg.startswith("tailoring failed"):
            cur.tailor_failed += 1
        elif TAILORED.match(msg):
            cur.tailored += 1
        elif msg.startswith("report:"):
            cur.outcome = "done"
            runs.append(cur)
            cur = None
    if cur:
        runs.append(cur)
    return runs


# ---------- website requests on the Mac ----------
@dataclass
class Fill:
    job: str
    fields: int = 0
    review_s: int | None = None
    outcome: str = "unknown"  # applied | closed | failed | unknown


def parse_fills(path: Path) -> tuple[list[Fill], int]:
    """Auto-fill requests, and how many times the filler crashed."""
    fills, crashes, clock, filled_at = [], 0, _Clock(), None
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("Traceback (most recent call last)"):
            crashes += 1
            continue
        m = LINE.match(line)
        if not m:
            continue
        t, msg = clock(_secs(m)), m[5].strip()
        if msg.startswith("auto-fill request #"):
            fills.append(Fill(job=msg.split(": ", 1)[-1]))
            filled_at = None
        elif fills and msg.startswith("filled:"):
            fills[-1].fields = len(msg[len("filled:"):].split(";")[0].split(","))
            filled_at = t
        elif fills and msg.startswith("outcome:"):
            fills[-1].outcome = msg.split(":", 1)[1].strip()
            if filled_at is not None:
                fills[-1].review_s = t - filled_at
        elif fills and m[4] != "INFO" and fills[-1].outcome == "unknown":
            fills[-1].outcome = "failed"
    return fills, crashes


@dataclass
class Request:
    n: str
    seconds: int | None = None
    ok: bool = False
    error: str = ""


def parse_requests(path: Path) -> list[Request]:
    """'Tailor this job' requests from the website (each attempt counts, including retries)."""
    reqs, clock, started = [], _Clock(), 0
    for line in path.read_text(errors="replace").splitlines():
        m = LINE.match(line)
        if not m:
            continue
        t, msg = clock(_secs(m)), m[5].strip()
        if r := re.match(r"website request #(\d+):", msg):
            reqs.append(Request(n=r[1]))
            started = t
        elif reqs and msg.startswith("done:"):
            reqs[-1].ok, reqs[-1].seconds = True, t - started
        elif reqs and (f := re.match(r"request #\d+ failed: (.*)", msg)):
            reqs[-1].error, reqs[-1].seconds = f[1], t - started
    return reqs


# ---------- report ----------
@dataclass
class Metrics:
    runs: list[Run] = field(default_factory=list)
    fills: list[Fill] = field(default_factory=list)
    filler_crashes: int = 0
    requests: list[Request] = field(default_factory=list)
    usage: dict[str, dict] = field(default_factory=dict)
    usage_days: tuple[str, str] | None = None
    db: dict = field(default_factory=dict)


def collect(root: Path) -> Metrics:
    data, logs = root / "data", root / "data" / "logs"
    m = Metrics()
    run_logs = sorted(logs.glob("run_*.log")) + sorted(data.glob("run_*.log")) + sorted(data.glob("measure_run*.log"))
    for p in run_logs:
        m.runs += parse_runs(p)
    m.runs.sort(key=lambda r: r.log)
    for p in sorted(logs.glob("filler_*.log")):
        fills, crashes = parse_fills(p)
        m.fills += fills
        m.filler_crashes += crashes
    for p in sorted(logs.glob("worker_*.log")):
        m.requests += parse_requests(p)

    usage_path = data / "usage_log.jsonl"
    if usage_path.exists():
        stamps = []
        for line in usage_path.read_text().splitlines():
            try:
                u = json.loads(line)
            except ValueError:
                continue
            s = m.usage.setdefault(u.get("stage", "?"), {"calls": 0, "cost": 0.0, "seconds": 0.0, "searches": 0})
            s["calls"] += u.get("calls", 0)
            s["cost"] += u.get("cost_equiv_usd") or 0.0
            s["seconds"] += u.get("seconds") or 0.0
            s["searches"] += u.get("web_searches", 0)
            stamps.append(u.get("ts", 0))
        if stamps:
            m.usage_days = tuple(datetime.fromtimestamp(x).date().isoformat() for x in (min(stamps), max(stamps)))

    db_path = data / "sidequest.db"
    if db_path.exists():
        m.db = _db_metrics(db_path)
    return m


def _db_metrics(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    q = lambda sql: con.execute(sql).fetchone()  # noqa: E731
    d = dict(q("""SELECT count(*) AS jobs, count(DISTINCT company) AS companies,
        sum(sponsorship_evidence LIKE 'Job description:%') AS spons_text,
        sum(sponsorship_evidence LIKE 'Employer history%') AS spons_research,
        sum(sponsorship = 'sponsors') AS sponsors, sum(sponsorship = 'does_not_sponsor') AS no_sponsor,
        sum(match_after IS NOT NULL) AS tailored, avg(match_before) AS before, avg(match_after) AS after,
        sum(manual_reason IS NULL) AS auto_fillable, sum(status = 'applied') AS applied,
        sum(status IN ('tailored', 'eligible')) AS to_apply, sum(source = 'pasted') AS pasted
        FROM jobs"""))
    con.row_factory = None
    days = [r for r in con.execute(
        "SELECT julianday(applied_at) - julianday(posted_at) FROM jobs "
        "WHERE applied_at IS NOT NULL AND posted_at GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'").fetchall()]
    d["post_to_apply_days"] = [r[0] for r in days if r[0] is not None and r[0] >= 0]
    applied = [r[0] for r in con.execute("SELECT applied_at FROM jobs WHERE applied_at IS NOT NULL")]
    d["applied_dates"] = sorted(applied)
    con.close()
    return {k: (v or 0) if k not in ("before", "after") else v for k, v in d.items()}


def task_counts(m: Metrics) -> dict[str, int]:
    return {
        "review_posting": sum(r.new for r in m.runs),
        "check_sponsorship": m.db.get("spons_text", 0) + m.db.get("spons_research", 0),
        "tailor_resume": m.db.get("tailored", 0),  # includes resumes from website requests
        "fill_application": sum(1 for f in m.fills if f.fields),
    }


def _fmt_min(minutes: float) -> str:
    return f"{minutes / 60:.1f} h" if minutes >= 90 else f"{minutes:.0f} min"


def _median(xs):
    return statistics.median(xs) if xs else None


def render(m: Metrics, manual_minutes: dict | None = None, plan_usd_per_month: float | None = None) -> str:
    out = [f"# sidequest metrics ({date.today().isoformat()})", ""]
    db, runs = m.db, m.runs

    # Work done for you
    counts = task_counts(m)
    fields = sum(f.fields for f in m.fills)
    out += ["## Work done for you", "", "| Task | Count |", "|---|---|"]
    out += [f"| {TASKS[k].capitalize()} | {v} |" for k, v in counts.items()]
    out += [f"| Postings fetched across all runs (incl. repeats) | {sum(r.ats + r.indeed + r.web for r in runs)} |",
            f"| Postings dropped automatically for location | {sum(r.dropped for r in runs)} |",
            f"| Sponsorship decided from the posting text alone (free) | {db.get('spons_text', 0)} |",
            f"| Form fields filled for you | {fields} |",
            f"| Jobs tracked / companies | {db.get('jobs', 0)} / {db.get('companies', 0)} |",
            f"| Jobs you had to find yourself and paste in (coverage gap) | {db.get('pasted', 0)} |", ""]

    # Time saved: only from the user's own timings
    out += ["## Time saved", ""]
    mm = {k: v for k, v in (manual_minutes or {}).items() if k in TASKS and isinstance(v, (int, float)) and v > 0}
    if mm:
        out += ["| Task | Count | Your manual minutes each | Time saved |", "|---|---|---|---|"]
        total = 0.0
        for k, n in counts.items():
            if k in mm:
                total += n * mm[k]
                out.append(f"| {TASKS[k]} | {n} | {mm[k]:g} | {_fmt_min(n * mm[k])} |")
            else:
                out.append(f"| {TASKS[k]} | {n} | not timed | — |")
        review = sum(f.review_s or 0 for f in m.fills) / 60
        out += ["", f"**Estimated manual time replaced: {_fmt_min(total)}**, based on the minutes you timed in "
                    "`metrics.manual_minutes`. Your own time still spent reviewing auto-filled forms: "
                    f"{_fmt_min(review)}.", ""]
    else:
        out += ["Not measured. Time each task once by hand and add the minutes to `config.yaml`:", "",
                "```yaml", "metrics:", "  manual_minutes:"]
        out += [f"    {k + ':':<18} # minutes for one: {v}" for k, v in TASKS.items()]
        out += ["```", ""]

    # Speed
    done = [r for r in runs if r.daily and r.outcome == "done" and r.sourced_at is not None]
    out += ["## Speed", "", "| | |", "|---|---|"]
    if done:
        mins = [r.minutes for r in done]
        out += [f"| Scheduled daily run, start to finish, median (range, {len(done)} runs) | {_fmt_min(_median(mins))} "
                f"({_fmt_min(min(mins))}–{_fmt_min(max(mins))}) |",
                f"| Sourcing stage of a daily run, median | {_fmt_min(_median([r.sourcing_minutes for r in done]))} |"]
    ok = [r.seconds for r in m.requests if r.ok and r.seconds is not None]
    if ok:
        out.append(f"| Website \"tailor this job\" request, median | {_fmt_min(_median(ok) / 60)} |")
    rev = [f.review_s for f in m.fills if f.review_s is not None]
    if rev:
        out.append(f"| Your review of an auto-filled form before submitting, median | {_fmt_min(_median(rev) / 60)} |")
    if db.get("post_to_apply_days"):
        out.append(f"| Posting date → you applied, median | {_median(db['post_to_apply_days']):.0f} days |")
    if db.get("applied_dates"):
        first, last = db["applied_dates"][0], db["applied_dates"][-1]
        weeks = max(1.0, ((date.fromisoformat(last[:10]) - date.fromisoformat(first[:10])).days + 1) / 7)
        out.append(f"| Applications per week ({first[:10]} to {last[:10]}) | {len(db['applied_dates']) / weeks:.1f} |")
    out.append("")

    # Cost
    total_cost = sum(s["cost"] for s in m.usage.values())
    out += ["## Cost (Claude, priced at API rates)", ""]
    if m.usage:
        span = f"{m.usage_days[0]} to {m.usage_days[1]}" if m.usage_days else ""
        per = lambda n: f"${total_cost / n:.3f}" if n else "—"  # noqa: E731
        runs_cost = [r.cost for r in runs if r.cost]
        out += ["| | |", "|---|---|", f"| Total, {span} | ${total_cost:.2f} |",
                f"| Per daily run, median | ${_median(runs_cost):.2f} |" if runs_cost else "| Per daily run | — |",
                f"| Per tailored resume (all stages) | {per(counts['tailor_resume'])} |",
                f"| Per application sent | {per(db.get('applied', 0))} |",
                *_plan_rows(plan_usd_per_month, db),
                f"| Web searches | {sum(s['searches'] for s in m.usage.values())} |",
                f"| Claude time, summed across parallel calls | {_fmt_min(sum(s['seconds'] for s in m.usage.values()) / 60)} |",
                "", "| Stage | Calls | Cost | Claude time |", "|---|---|---|---|"]
        for k, s in sorted(m.usage.items(), key=lambda kv: -kv[1]["cost"]):
            out.append(f"| {k} | {s['calls']} | ${s['cost']:.2f} | {_fmt_min(s['seconds'] / 60)} |")
        out += ["", "With `llm.backend: claude_code` this runs on your Claude plan, so these are not billed; they show "
                    "what the same work would cost on the API.", ""]
    else:
        out += ["No usage log yet (data/usage_log.jsonl).", ""]

    # Results
    out += ["## Results", "", "| | |", "|---|---|"]
    if db.get("tailored"):
        out.append(f"| Keyword match before → after tailoring, average | {db['before']:.1f}% → {db['after']:.1f}% |")
    out += [f"| Sponsors / does not sponsor | {db.get('sponsors', 0)} / {db.get('no_sponsor', 0)} |",
            f"| Ready to apply / applied | {db.get('to_apply', 0)} / {db.get('applied', 0)} |",
            f"| Auto-fill outcomes: submitted / closed unsent / failed | "
            f"{sum(f.outcome == 'applied' for f in m.fills)} / {sum(f.outcome == 'closed' for f in m.fills)} / "
            f"{sum(f.outcome == 'failed' for f in m.fills)} |", ""]

    # Reliability
    crashed = sum(r.outcome == "crashed" for r in runs)
    failed_req = [r for r in m.requests if not r.ok]
    out += ["## Reliability", "", "| | |", "|---|---|",
            f"| Pipeline runs finished / crashed / unfinished | {sum(r.outcome == 'done' for r in runs)} / {crashed} / "
            f"{sum(r.outcome == 'incomplete' for r in runs)} |",
            f"| Resumes tailored / tailoring failures | {sum(r.tailored for r in runs)} / {sum(r.tailor_failed for r in runs)} |",
            f"| Website requests done / failed attempts | {len(m.requests) - len(failed_req)} / {len(failed_req)} |",
            f"| Auto-filler crashes | {m.filler_crashes} |",
            f"| Runs stopped by your Claude plan's usage limit | {sum(r.limit_hits > 0 for r in runs)} |", ""]

    if runs:
        out += ["## Runs", "", "Scheduled daily runs are marked ●; others are manual, test or measure runs.", "",
                "| Log | Outcome | Duration | Sourcing | Postings (ATS + Indeed + web) | New | Tailored | Cost |",
                "|---|---|---|---|---|---|---|---|"]
        for r in runs:
            srcm = r.sourcing_minutes
            out.append(f"| {'● ' if r.daily else ''}{r.log} | {r.outcome} | {_fmt_min(r.minutes)} | {_fmt_min(srcm) if srcm is not None else '—'} "
                       f"| {r.ats} + {r.indeed} + {r.web} | {r.new} | {r.tailored} | {f'${r.cost:.2f}' if r.cost else '—'} |")
        out.append("")
    return "\n".join(out)


def _plan_rows(plan: float | None, db: dict) -> list[str]:
    """What you actually pay: your plan's monthly price spread over the applications sent."""
    dates = db.get("applied_dates") or []
    if not plan or not dates:
        return []
    days = (date.fromisoformat(dates[-1][:10]) - date.fromisoformat(dates[0][:10])).days + 1
    monthly_apps = len(dates) / max(days, 1) * 30
    return [f"| Your plan (${plan:g}/month) per application, at {monthly_apps:.0f} applications/month | "
            f"${plan / monthly_apps:.2f} |"]


def report(root: Path, cfg: dict) -> tuple[str, Path]:
    mcfg = cfg.get("metrics") or {}
    text = render(collect(root), mcfg.get("manual_minutes"), mcfg.get("plan_usd_per_month"))
    path = root / "output" / "metrics.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + "\n")
    return text, path
