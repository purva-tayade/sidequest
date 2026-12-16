"""CLI.

  python -m sidequest run            # source -> verify sponsorship -> tailor -> report
  python -m sidequest run --only source,verify
  python -m sidequest apply [--limit 10]
  python -m sidequest list
  python -m sidequest crew --inputs job.json   # tailor your resume to one posting you pick
  python -m sidequest sync                     # push results to the website, pull your edits (needs DATABASE_URL)
  python -m sidequest worker                   # run "tailor this job" requests made on the website
  python -m sidequest fill                     # open "auto-fill on my Mac" requests in Chrome (the worker starts it)
  python -m sidequest metrics                  # work done, speed, cost and reliability, from local records
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml

from .alerts import Alerts, notify

ROOT = Path(__file__).resolve().parent.parent
STAGES = ["source", "verify", "tailor", "report"]


def load_env(path: Path) -> None:
    """KEY=value lines from .env (e.g. ANTHROPIC_API_KEY for the api backend). Never printed or logged.
    Real environment variables win. The claude_code backend strips the key, so it never bills the API."""
    if not path.is_file():
        return
    import os
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_config(path: Path, need_titles: bool = True) -> dict:
    if not path.exists():
        sys.exit(f"No config at {path}. Copy config.example.yaml to config.yaml and fill it in.")
    cfg = yaml.safe_load(path.read_text())
    problems = []
    if need_titles and not cfg.get("search", {}).get("titles"):
        problems.append("search.titles is empty")
    resume = Path(str(cfg.get("resume_path") or "")).expanduser()
    if not resume.is_file():
        problems.append(f"resume_path not found: {resume}")
    for k in ("name", "email"):
        if not cfg.get("profile", {}).get(k):
            problems.append(f"profile.{k} is empty")
    if problems:
        sys.exit("Fix config.yaml:\n  - " + "\n  - ".join(problems))
    return cfg


FILLER_JOB = "com.sidequest.filler"


def start_filler() -> None:
    """Start `sidequest fill` as its own launchd job, so it can open Chrome on your screen and wait for you
    without holding up the worker. Does nothing if it is already running."""
    import subprocess
    r = subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{FILLER_JOB}"], capture_output=True, text=True)
    if r.returncode:
        logging.getLogger("sidequest").warning("couldn't start the auto-fill job (%s): is %s.plist installed in "
                                               "~/Library/LaunchAgents?", r.stderr.strip(), FILLER_JOB)


def main():
    ap = argparse.ArgumentParser(prog="sidequest")
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="find, verify, tailor, report")
    r.add_argument("--only", help=f"comma-separated subset of {','.join(STAGES)}")
    r.add_argument("--resume", help="base resume(s) for this run only; several files separated by | are merged, "
                                    "the first one deciding employers and dates")
    r.add_argument("--titles", help='search these titles for this run only, e.g. "Business Systems Analyst"')
    a = sub.add_parser("apply", help="review and submit applications (opens a browser)")
    a.add_argument("--limit", type=int, default=10)
    sub.add_parser("list", help="show tracked jobs by status")
    c = sub.add_parser("crew", help="tailor your resume to one job posting (see samples/crew_inputs.example.json)")
    c.add_argument("--inputs", required=True, help='JSON file: {"job_posting_url": ..., "linkedin_pdf": ..., '
                                                   '"personal_writeup": ...}; only job_posting_url is required')
    sub.add_parser("tracker", help="rebuild the Excel tracker (also picks up status changes you made in it)")
    sub.add_parser("sync", help="push jobs and resumes to the website database and pull your edits")
    w = sub.add_parser("worker", help='run pending "tailor this job" requests from the website')
    w.add_argument("--max", type=int, default=5, help="most requests to run this time")
    sub.add_parser("fill", help='open "auto-fill on my Mac" requests from the website in Chrome (the worker starts it)')
    sub.add_parser("metrics", help="what the agents did, how long it took, what it cost (writes output/metrics.md)")
    m = sub.add_parser("measure", help="small run (1 title, 3 tailored resumes) to measure plan usage")
    m.add_argument("--roles", type=int, default=3)
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("httpx", "httpx2", "anthropic", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    if args.cmd == "metrics":
        # Reads only local records: no config checks, no model calls.
        from .metrics import report
        path = Path(args.config)
        text, out = report(ROOT, (yaml.safe_load(path.read_text()) or {}) if path.exists() else {})
        print(text)
        print(f"\nSaved to {out}")
        return
    if args.cmd == "crew":
        # Checked before anything else, so a bad input file never costs a model call.
        from .job_crew import InputError, load_inputs
        try:
            crew_inputs = load_inputs(Path(args.inputs))
        except InputError as e:
            print(f"Fix {args.inputs}:\n{e}", file=sys.stderr)
            sys.exit(2)

    load_env(ROOT / ".env")
    cfg = load_config(Path(args.config), need_titles=args.cmd not in ("crew", "sync", "worker", "fill"))
    if getattr(args, "resume", None):
        files = [f.strip() for f in args.resume.split("|") if f.strip()]
        missing = [f for f in files if not Path(f).expanduser().exists()]
        if missing:
            sys.exit(f"resume not found: {', '.join(missing)}")
        cfg["resume_path"] = files if len(files) > 1 else files[0]
    if getattr(args, "titles", None):
        cfg["search"]["titles"] = [t.strip() for t in args.titles.split(",") if t.strip()]
    if args.cmd == "measure":
        cfg["search"]["titles"] = cfg["search"]["titles"][:1]
        cfg["search"]["web_results_per_title"] = 10
        cfg.setdefault("limits", {}).update(max_tailor_per_run=args.roles, max_verify_per_run=args.roles * 3,
                                            max_keywords_per_run=args.roles * 2)
    from .orchestrator import Pipeline
    pipe = Pipeline(cfg, ROOT)

    from .cloud import database_url, sync_quietly
    if args.cmd in ("sync", "worker", "fill") and not database_url():
        sys.exit("DATABASE_URL is not set: add it to ~/sidequest/.env")
    if args.cmd == "fill":
        from .cloud import run_filler
        lock = ROOT / "data" / ".filler.lock"
        try:
            lock.mkdir()
        except FileExistsError:
            print("another filler is running; skipping")
            return
        try:
            n = run_filler(cfg, ROOT, pipe.db, on_change=pipe.write_tracker, notify=notify)
        except Exception as e:
            notify("sidequest: auto-fill crashed", f"{type(e).__name__}: {e}"[:200] + ". Log: data/logs/filler_*.log")
            raise
        finally:
            lock.rmdir()
        if n:
            print(f"Handled {n} auto-fill request(s)")
        return
    if args.cmd == "sync":
        from .cloud import sync
        r = sync(pipe.db, ROOT)
        print(f"Pulled {r['pulled']} website edits; pushed {r['jobs']} jobs, {r['resumes']} resumes, {r['companies']} employers")
        return
    if args.cmd == "worker":
        from .cloud import run_worker
        lock = ROOT / "data" / ".worker.lock"
        try:
            lock.mkdir()
        except FileExistsError:
            print("another worker is running; skipping")
            return
        import psycopg
        alerts = Alerts(ROOT)
        try:
            n = run_worker(cfg, ROOT, pipe.db, pipe.llm, pipe.out, max_jobs=args.max, on_fills_pending=start_filler)
        except psycopg.OperationalError:
            # Often brief (Wi-Fi, a sleeping Mac): only alert once it has lasted half an hour.
            alerts.failing("website", "sidequest: can't reach the website", "Your dashboard isn't being updated. "
                           "Results are safe on your Mac and upload once it can connect.", after_minutes=30)
            raise
        except Exception as e:
            alerts.failing("worker", "sidequest: website worker crashed", f"{type(e).__name__}: {e}"[:200])
            raise
        else:
            alerts.ok("website", "sidequest: website connection is back", "Your dashboard is up to date again.")
            alerts.ok("worker", "sidequest: website worker is working again", "Requests from the website are running.")
        finally:
            lock.rmdir()
        if n:
            pipe.print_usage()
            print(f"Ran {n} website request(s)")
        return
    if args.cmd == "crew":
        from .crew import TaskFailed
        from .job_crew import run_crew
        try:
            res = run_crew(cfg, crew_inputs, pipe.llm, ROOT / "data", pipe.out, db=pipe.db)
        except TaskFailed as e:
            sys.exit(f"crew stopped: {e}")
        pipe.print_usage()
        print(f"\n{res['title']} at {res['company']}: keyword match {res['match_before']:.0f}% -> {res['match_after']:.0f}%")
        print(f"Visa sponsorship in the posting: {res['sponsorship']}")
        if res["omitted"]:
            print(f"Left out (no evidence you have them): {', '.join(res['omitted'])}")
        try:
            print(f"Tracker updated: {pipe.write_tracker()}")
        except Exception as e:  # e.g. the spreadsheet is open in Excel
            print(f"Tracker not updated ({e}); run `python -m sidequest tracker` later")
        sync_quietly(pipe.db, ROOT)
        print(res["path"])
    elif args.cmd == "measure":
        for s in STAGES:
            logging.getLogger("sidequest").info("== %s ==", s)
            getattr(pipe, s)()
        print(f"\nMeasured run done. Now type /usage in Claude Code and compare with the reading you took before.")
        print("Full per-call log: data/usage_log.jsonl")
    elif args.cmd == "run":
        sync_quietly(pipe.db, ROOT)  # your website edits first (e.g. jobs you skipped)
        stages = args.only.split(",") if args.only else STAGES
        for s in stages:
            if s not in STAGES:
                sys.exit(f"unknown stage {s}")
            logging.getLogger("sidequest").info("== %s ==", s)
            getattr(pipe, s)()
        sync_quietly(pipe.db, ROOT)
    elif args.cmd == "apply":
        from .applier import run_apply_session
        sync_quietly(pipe.db, ROOT)  # jobs you marked Applied/Skipped on the website drop out of the queue
        pipe.prune()
        jobs = pipe.db.jobs("status='tailored' AND manual_reason IS NULL AND posted_at >= ?",
                            (pipe.cutoff.isoformat(),), order="match_after DESC, posted_at DESC")[: args.limit]
        if not jobs:
            print("Nothing in the auto-apply queue. Run `python -m sidequest run` first.")
            return
        run_apply_session(pipe.db, cfg, jobs, on_change=pipe.write_tracker)
        sync_quietly(pipe.db, ROOT)
        print(f"\nTracker updated: {pipe.tracker_path()}")
    elif args.cmd == "tracker":
        pipe.prune()
        print(f"Tracker written: {pipe.write_tracker()}")
    elif args.cmd == "list":
        for status in ("tailored", "eligible", "applied", "skipped", "rejected", "new", "out_of_area", "expired"):
            rows = pipe.db.jobs("status=?", (status,))
            if rows:
                print(f"\n{status.upper()} ({len(rows)})")
                for j in rows[:50]:
                    tag = "manual" if j["manual_reason"] else "auto"
                    print(f"  {j['posted_at']}  [{tag}]  {j['title']} @ {j['company']}  {j['url']}")


if __name__ == "__main__":
    main()
