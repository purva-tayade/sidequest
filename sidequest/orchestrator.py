"""Orchestrator: runs the agents as a pipeline.

  source  -> sourcing agents in parallel (web search per title + ATS boards)
  verify  -> sponsorship agent (job-description scan, then employer history; cached per company)
  tailor  -> keyword extraction + tailoring agent for the best-matching eligible jobs
  report  -> manual-apply list (LinkedIn & co.), auto-apply queue, summary
The apply agent runs separately (`python -m sidequest apply`) because it needs you at the keyboard.
"""
from __future__ import annotations

import csv
import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

from . import profiler, sourcing, sponsorship, tailor
from .crew import Task, run_tasks
from .db import DB
from .llm import LLM, ClaudeCodeLLM, Usage, UsageLimitError

log = logging.getLogger("sidequest")


class Pipeline:
    def __init__(self, cfg: dict, root: Path):
        self.cfg = cfg
        self.root = root
        self.out = root / "output"
        self.out.mkdir(exist_ok=True)
        self.db = DB(root / "data" / "sidequest.db")
        llm_cfg = cfg.get("llm", {})
        self.usage = Usage(root / "data" / "usage_log.jsonl")
        if llm_cfg.get("backend", "claude_code") == "claude_code":
            # Runs on your Claude subscription via headless Claude Code (no API key).
            self.llm = ClaudeCodeLLM(model=llm_cfg.get("model", "claude-haiku-5-5"),
                                     workdir=root / "data" / "claude_workdir", usage=self.usage)
        else:
            self.llm = LLM(model=llm_cfg.get("model", "claude-haiku-5-5"),
                           refusal_fallbacks=llm_cfg.get("refusal_fallbacks", True), usage=self.usage)
        sourcing.PAGES.clear()  # each run fetches a page at most once
        self.today = date.today()
        # "less than N days ago": a posting exactly N days old is excluded
        self.cutoff = self.today - timedelta(days=int(cfg["search"].get("max_age_days", 14)) - 1)

    # ---------------- source ----------------
    def source(self):
        s, src = self.cfg["search"], self.cfg.get("sources", {})
        titles, exclude = s["titles"], s.get("exclude_title_keywords") or []
        boards: set[tuple[str, str]] = set()
        for entry in src.get("ats_boards") or []:
            hit = sourcing.detect_ats(entry) or (tuple(entry.split(":", 1)) if ":" in entry and "//" not in entry else None)
            if hit:
                boards.add((hit[0].lower(), hit[1]))
            else:
                log.warning("unrecognized ats_boards entry: %s", entry)

        web_jobs = []
        if src.get("web_search", True):
            log.info("web search agents: %d titles", len(titles))
            with ThreadPoolExecutor(max_workers=4) as ex:
                futs = {ex.submit(sourcing.web_search_agent, self.llm, t, self.cfg, self.today, self.cutoff): t for t in titles}
                for f in as_completed(futs):
                    try:
                        postings = f.result()
                    except UsageLimitError:
                        log.warning("  %r: stopped, subscription usage limit reached", futs[f])
                        continue
                    log.info("  %r: %d postings", futs[f], len(postings))
                    for p in postings:
                        job = sourcing.posting_to_job(p, self.cutoff)
                        if not job:
                            continue
                        hit = sourcing.detect_ats(job.apply_url) or sourcing.detect_ats(job.url)
                        if hit and src.get("expand_ats_boards", True):
                            boards.add(hit)
                        web_jobs.append(job)

        indeed_jobs = []
        if (src.get("indeed") or {}).get("enabled", True):
            if not os.environ.get("FIRECRAWL_API_KEY"):
                log.info("Indeed: skipped (add FIRECRAWL_API_KEY to .env to search Indeed)")
            else:
                codes = sorted({sourcing.COUNTRY_CODES.get(c.strip().lower(), "") for c in s.get("countries") or []} - {""}) or ["US"]
                for country in codes:
                    for t in titles:
                        try:
                            jobs = sourcing.indeed_search(t, self.cfg, self.cutoff, country=country)
                        except Exception as e:
                            log.warning("  Indeed %r (%s) failed: %s", t, country, e)
                            continue
                        log.info("  Indeed %r (%s): %d postings", t, country, len(jobs))
                        for job in jobs:
                            if job.ats and src.get("expand_ats_boards", True):
                                hit = sourcing.detect_ats(job.apply_url)
                                if hit:
                                    boards.add(hit)
                            indeed_jobs.append(job)
                # The same posting can come back for two titles.
                indeed_jobs = list({j.id: j for j in indeed_jobs}.values())

        ats_jobs = []
        log.info("fetching %d ATS boards", len(boards))
        with ThreadPoolExecutor(max_workers=8) as ex:
            for jobs in ex.map(lambda b: sourcing.fetch_board(b[0], b[1], self.cutoff, titles, exclude), boards):
                ats_jobs.extend(jobs)

        # Prefer API data over Indeed or web-search copies of the same posting, and Indeed's over web search's.
        def unseen(jobs, seen):
            return [j for j in jobs if (_norm(j.title), _norm(j.company)) not in seen
                    and not any(_norm(j.title) == t and (c in _norm(j.company) or _norm(j.company) in c) for t, c in seen)]
        seen = {(_norm(j.title), _norm(j.company)) for j in ats_jobs}
        indeed_jobs = unseen(indeed_jobs, seen)
        web_jobs = unseen(web_jobs, seen | {(_norm(j.title), _norm(j.company)) for j in indeed_jobs})
        web_jobs += indeed_jobs

        def page_for(j):
            # Indeed's own pages block scripts: read the employer's page when the card links to one.
            if j.source == "indeed" and j.apply_url and "indeed.com" not in j.apply_url.lower():
                return j.apply_url
            return j.url

        needs_desc = [j for j in web_jobs if not j.description]
        with ThreadPoolExecutor(max_workers=8) as ex:
            for j, text in zip(needs_desc, ex.map(lambda j: sourcing.fetch_page_text(page_for(j)), needs_desc)):
                note = j.extra.get("sponsorship_mention")
                text = text or j.extra.get("indeed_snippet", "")
                j.description = (f"[Sponsorship note from listing: {note}]\n\n" if note else "") + text

        countries = s.get("countries") or []
        found = ats_jobs + web_jobs
        kept = [j for j in found if sponsorship.in_countries(j.location, j.description, countries)]
        new = sum(self.db.add_job(j) for j in kept)
        log.info("sourced %d ATS + %d Indeed + %d web postings; %d outside %s dropped; %d new", len(ats_jobs),
                 len(indeed_jobs), len(web_jobs) - len(indeed_jobs), len(found) - len(kept),
                 "/".join(countries) or "anywhere", new)
        self.prune()

    def on_target(self, title: str) -> bool:
        """Title matches this run's search titles (so a Business Systems Analyst run doesn't tailor PM jobs)."""
        s = self.cfg["search"]
        return sourcing.title_matches(title, s["titles"], s.get("exclude_title_keywords") or [])

    def remember_titles(self):
        """Keep every title ever searched so the tracker shows jobs from one-off runs too."""
        f = self.root / "data" / "searched_titles.json"
        seen = json.loads(f.read_text()) if f.exists() else []
        for t in self.cfg["search"]["titles"]:
            if t not in seen:
                seen.append(t)
        f.write_text(json.dumps(seen, indent=1))
        return seen

    def prune(self) -> int:
        """Hide tracked jobs you haven't acted on that are now older than max_age_days or outside your countries.

        Applied and skipped jobs are never touched, so your history stays in the tracker.
        """
        countries = self.cfg["search"].get("countries") or []
        expired = outside = 0
        for j in self.db.jobs("status IN ('new','eligible','tailored','rejected') AND source != 'pasted'"):  # jobs you pasted stay
            if j["posted_at"] and j["posted_at"][:10] < self.cutoff.isoformat():
                self.db.update(j["id"], status="expired")
                expired += 1
            elif countries and not sponsorship.in_countries(j["location"], j["description"], countries):
                self.db.update(j["id"], status="out_of_area")
                outside += 1
        # Jobs hidden by an earlier, stricter location check come back if they now pass.
        for j in self.db.jobs("status='out_of_area'"):
            if (not countries or sponsorship.in_countries(j["location"], j["description"], countries)) \
                    and not (j["posted_at"] and j["posted_at"][:10] < self.cutoff.isoformat()):
                self.db.update(j["id"], status="new")
                log.info("  back in: %s @ %s (%s)", j["title"], j["company"], j["location"])
        for j in self.db.skip_repeats_of_applied():
            log.info("  skipped (same role you applied to): %s @ %s (%s)", j["title"], j["company"], j["location"])
        if expired or outside:
            log.info("hid %d jobs older than %s days and %d outside %s", expired,
                     self.cfg["search"].get("max_age_days", 14), outside, "/".join(countries) or "anywhere")
        return expired + outside

    # ---------------- verify ----------------
    def verify(self):
        self.prune()
        pending = [j for j in self.db.jobs("status='new'") if self.on_target(j["title"])]
        sp = self.cfg.get("sponsorship", {})
        include_unknown = sp.get("include_unknown", False)
        effort = self.cfg.get("llm", {}).get("verify_effort", "low")

        undecided = []
        for j in pending:
            hit = sponsorship.scan_description(j["description"])
            if hit:
                verdict, ev = hit
                self.db.update(j["id"], sponsorship=verdict, sponsorship_evidence=f"Job description: {ev}",
                               status="eligible" if verdict == "sponsors" else "rejected")
            else:
                undecided.append(j)

        decided_from_text = len(pending) - len(undecided)
        cap = int(self.cfg.get("limits", {}).get("max_verify_per_run", 30))
        if len(undecided) > cap:
            log.info("sponsorship: researching the %d newest of %d undecided jobs; the rest wait for the next run",
                     cap, len(undecided))
            undecided = undecided[:cap]
        companies = {}
        for j in undecided:
            key = (j["company"], sponsorship.guess_country(j["location"]))
            companies.setdefault(key, j["title"])
        todo = {k: t for k, t in companies.items() if not self.db.company(*k)}
        log.info("sponsorship: %d decided from job text, %d employers to research (%d cached)",
                 decided_from_text, len(todo), len(companies) - len(todo))
        with ThreadPoolExecutor(max_workers=4) as ex:
            status = self.cfg.get("profile", {}).get("work_authorization", "")
            futs = {ex.submit(sponsorship.company_verdict, self.llm, c, country, t, effort, status): (c, country)
                    for (c, country), t in todo.items()}
            for f in as_completed(futs):
                try:
                    self.db.save_company(*futs[f], f.result())
                except Exception as e:
                    log.warning("sponsorship check failed for %s: %s", futs[f][0], e)

        for j in undecided:
            row = self.db.company(j["company"], sponsorship.guess_country(j["location"]))
            if not row and self.llm_limit_hit():
                continue  # not researched because the usage limit hit; retry next run
            verdict = row["verdict"] if row else "unknown"
            ev = f"Employer history ({row['confidence']}): {row['evidence']} Sources: {', '.join(json.loads(row['sources']))}" if row else "Not checked"
            ok = verdict == "sponsors" or (verdict == "unknown" and include_unknown)
            self.db.update(j["id"], sponsorship=verdict, sponsorship_evidence=ev, status="eligible" if ok else "rejected")

    # ---------------- tailor ----------------
    def tailor(self):
        self.prune()
        rp = self.cfg["resume_path"]
        paths = [Path(p).expanduser() for p in (rp if isinstance(rp, list) else [rp])]
        base, base_text = tailor.load_base_resume(self.llm, paths if len(paths) > 1 else paths[0], self.root / "data")
        extra = self.cfg.get("extra_skills") or []
        eff = self.cfg.get("llm", {})
        linkedin_text = profiler.load_linkedin(self.cfg.get("linkedin_pdf"))
        writeup = self.cfg.get("personal_writeup") or ""

        # Job researcher (keywords for each job) and profiler run at the same time;
        # the resume strategist starts once both are done.
        run_tasks([
            Task("research", "Job researcher", lambda _: self._research_jobs(base_text)),
            Task("profile", "Profiler", lambda _: self._profile(base_text, linkedin_text, writeup)),
            Task("strategy", "Resume strategist",
                 lambda ctx: self._tailor_batch(base, base_text, extra, eff, ctx["profile"], linkedin_text),
                 depends_on=("research", "profile")),
        ])

    def _profile(self, base_text: str, linkedin_text: str, writeup: str):
        try:
            return profiler.build_profile(self.llm, base_text, linkedin_text, writeup, self.root / "data")
        except Exception as e:  # tailoring still works from the resume alone
            log.warning("profiler failed (%s); tailoring from your resume alone", e)
            return None

    def _research_jobs(self, base_text: str):
        eligible = [j for j in self.db.jobs("status='eligible'") if len(j["description"] or "") > 1000
                    and self.on_target(j["title"])]
        need_kw = [j for j in eligible if not j["keywords_json"]]
        need_kw = need_kw[: int(self.cfg.get("limits", {}).get("max_keywords_per_run", 40))]
        log.info("extracting keywords for %d jobs", len(need_kw))
        with ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(tailor.extract_keywords, self.llm, j["title"], j["description"]): j for j in need_kw}
            for f in as_completed(futs):
                j = futs[f]
                try:
                    kws = f.result()
                    before, _, _ = tailor.score(base_text, kws.keywords)
                    self.db.update(j["id"], keywords_json=tailor.keywords_to_json(kws), match_before=before)
                except Exception as e:
                    log.warning("keyword extraction failed for %s: %s", j["title"], e)

        for j in [j for j in self.db.jobs("status='eligible' AND keywords_json IS NOT NULL") if self.on_target(j["title"])]:
            before, _, _ = tailor.score(base_text, tailor.keywords_from_json(j["keywords_json"]))
            self.db.update(j["id"], match_before=before)

    def _tailor_batch(self, base, base_text, extra, eff, profile, linkedin_text):
        ranked = [j for j in self.db.jobs("status='eligible' AND keywords_json IS NOT NULL", order="match_before DESC, posted_at DESC")
                  if self.on_target(j["title"])]
        batch = ranked[: int(self.cfg.get("limits", {}).get("max_tailor_per_run", 15))]
        log.info("tailoring %d resumes (of %d eligible)", len(batch), len(ranked))

        def work(j):
            kws = tailor.keywords_from_json(j["keywords_json"])
            result, after = tailor.tailor_resume(self.llm, base, base_text, extra, j["title"], j["company"],
                                                 j["description"], kws, rounds=eff.get("tailor_rounds", 3),
                                                 effort=eff.get("tailor_effort", "medium"),
                                                 profile=profile, linkedin_text=linkedin_text)
            name = f"{self.today.isoformat()}_{_slug(j['company'])}_{_slug(j['title'])}_{j['id'][:6]}"
            path = tailor.save_resume(result.resume, self.out / "resumes" / name)
            return j, result, after, path

        with ThreadPoolExecutor(max_workers=3) as ex:
            for f in as_completed([ex.submit(work, j) for j in batch]):
                try:
                    j, result, after, path = f.result()
                    self.db.update(j["id"], match_after=after, resume_path=str(path), status="tailored",
                                   omitted_keywords=", ".join(result.omitted_keywords))
                    log.info("  %s @ %s: %.0f%% -> %.0f%%", j["title"], j["company"], j["match_before"], after)
                except Exception as e:
                    log.warning("tailoring failed: %s", e)

    # ---------------- report ----------------
    def report(self):
        rows = self.db.jobs("status IN ('eligible','tailored') AND posted_at >= ?", (self.cutoff.isoformat(),))
        manual = [r for r in rows if r["manual_reason"]]
        auto = [r for r in rows if not r["manual_reason"]]
        cols = ["posted_at", "company", "title", "location", "sponsorship", "match_before", "match_after",
                "url", "apply_url", "resume_path", "manual_reason", "omitted_keywords", "sponsorship_evidence"]
        for name, data in (("manual_apply", manual), ("auto_apply_queue", auto)):
            with open(self.out / f"{name}.csv", "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(cols)
                w.writerows([[r[c] for c in cols] for r in data])

        def table(data):
            lines = ["| Posted | Company | Role | Location | Sponsorship | Match | Link | Resume |", "|---|---|---|---|---|---|---|---|"]
            for r in data:
                match = f"{r['match_before'] or 0:.0f}% → {r['match_after']:.0f}%" if r["match_after"] is not None else (f"{r['match_before']:.0f}%" if r["match_before"] is not None else "—")
                resume = f"[docx]({Path(r['resume_path']).relative_to(self.out)})" if r["resume_path"] else "not tailored yet"
                date_flag = "" if r["date_verified"] else "*"
                lines.append(f"| {r['posted_at']}{date_flag} | {r['company']} | {r['title']} | {r['location']} | {r['sponsorship']} | {match} | [posting]({r['apply_url'] or r['url']}) | {resume} |")
            return "\n".join(lines)

        (self.out / "manual_apply.md").write_text(
            f"# Apply manually ({len(manual)} jobs)\n\nThese sites don't allow automated applications (or use an "
            f"application system the apply agent can't fill). Use the tailored resume linked in each row.\n"
            f"Posted on or after {self.cutoff}. `*` = date read from the listing page, not an ATS API.\n\n{table(manual)}\n")
        (self.out / "auto_apply_queue.md").write_text(
            f"# Auto-apply queue ({len(auto)} jobs)\n\nRun `python -m sidequest apply` to review and submit these.\n\n{table(auto)}\n")
        self.print_usage()
        path = self.write_tracker()
        log.info("Excel tracker: %s", path)
        rejected = self.db.jobs("status='rejected'")
        log.info("report: %d manual-apply, %d auto-apply, %d rejected (no sponsorship). See %s",
                 len(manual), len(auto), len(rejected), self.out)


    def tracker_path(self) -> Path:
        return Path(self.cfg.get("tracker_path") or self.out / "Job_Search_Tracker.xlsx").expanduser()

    def write_tracker(self) -> Path:
        from .tracker import write_tracker
        s = self.cfg["search"]
        titles = self.remember_titles()
        return write_tracker(self.db, self.tracker_path(),
                             lambda t: sourcing.title_matches(t, titles, s.get("exclude_title_keywords") or []))

    def llm_limit_hit(self) -> bool:
        ev = getattr(self.llm, "limit_hit", None)
        return bool(ev and ev.is_set())

    def print_usage(self):
        t = self.usage.totals
        if not t["calls"]:
            return
        log.info("usage this run: %d Claude calls, %s input + %s output tokens (+%s cached), %d web searches, "
                 "%d page fetches, %.0f s; API-price equivalent $%.3f",
                 t["calls"], f"{t['input_tokens']:,}", f"{t['output_tokens']:,}",
                 f"{t['cache_read_tokens'] + t['cache_write_tokens']:,}", t["web_searches"], t["web_fetches"],
                 t["seconds"], t["cost_equiv_usd"])
        for stage, row in sorted(self.usage.by_stage.items()):
            log.info("  %-13s %3d calls  %8s out tokens  %3d searches  $%.3f", stage, row["calls"],
                     f"{row['output_tokens']:,}", row["web_searches"], row["cost_equiv_usd"])
        if self.llm_limit_hit():
            log.warning("Subscription usage limit reached: unfinished jobs stay queued. Run again after it resets.")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:40]
