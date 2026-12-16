# sidequest: multi-agent job search

sidequest finds recent job postings from **employers that sponsor visas**. It tailors your resume to each posting
using only skills you can back up, and helps you apply. Agents run on your Mac. A small website shows the results
and lets you track applications.

![Jobs list](docs/screenshots/jobs.png)

## Contents
[The problem](#the-problem) · [The solution](#the-solution) · [Measured results](#measured-results) ·
[Product walkthrough](#product-walkthrough) · [Demo](#demo) · [Architecture](#architecture) ·
[Data sources](#data-sources) · [Design decisions](#design-decisions) · [Limitations](#limitations) ·
[Setup](#setup) · [Running it](#running-it) · [Later enhancements](#later-enhancements)

## The problem

Searching for jobs across many boards is fragmented and slow, especially when you need visa sponsorship:

- **Postings are spread out.** The same roles appear on LinkedIn, Indeed, Glassdoor, Wellfound, company career
  pages and applicant tracking systems (ATS) such as Greenhouse, Lever and Ashby. Each has its own search,
  filters and duplicates.
- **Freshness is hard to judge.** Aggregators often show "reposted" or vague dates, and older postings get
  fewer responses.
- **Sponsorship is rarely stated.** Most postings don't say whether the employer sponsors visas. Finding out
  means reading the whole description and then checking the employer's visa filing history somewhere else.
- **Every application needs its own resume.** ATS screening favours the posting's exact wording, so each resume
  has to be rewritten by hand, without claiming skills you don't have.
- **Tracking spreads out too.** Status, notes and resume versions end up in a spreadsheet that drifts away from
  the postings.

## The solution

sidequest runs as a daily pipeline of agents on your Mac:

1. **Source.** Every run reads a list of company job boards straight from the Greenhouse, Lever and Ashby
   APIs (111 boards in the current config). One Claude web search agent per job title also searches the open
   web. Postings older than 14 days, outside your countries, or not matching your titles are dropped.
   Duplicates are merged.
2. **Verify sponsorship.** The agent first scans the posting text for wording like "we sponsor" or "no
   sponsorship / citizens only / clearance required". If the text is silent, it researches the employer's visa
   filing history (H-1B LCA data and similar) and caches the verdict for 30 days, with the evidence and sources.
3. **Tailor.** It pulls out the posting's keywords (required, preferred, mentioned) and rewrites your resume to
   use the posting's **exact wording for skills you have**. It scores each draft and repeats up to 3 rounds. Any
   keyword with no evidence in your resume, LinkedIn export or `extra_skills` is rejected and listed as "left out".
4. **Apply.** Greenhouse, Lever and Ashby forms are filled in a visible Chrome window with the tailored resume
   attached. **You review and click Submit yourself.** Jobs on sites whose terms forbid automated applying
   (LinkedIn, Indeed and similar), or with forms the agent can't fill (such as Workday), go to a manual-apply list.
5. **Track.** Everything goes into a local SQLite database, an Excel tracker, and a password-protected website
   where you change status, keep notes, download resumes and request a tailored resume for any job link.

## Measured results

All figures come from this project's own logs and database for **Dec 8–13, 2026**, searching for
*Product Manager* and *Product Owner* roles in the United States. That's one person, one week and one job
family, so treat these as a description of this setup, not a benchmark.

### Search duration and yield (scheduled daily runs)

| Run | Web search stage¹ | Web search postings | ATS board fetch (111 boards) | ATS postings | Dropped, outside US | New jobs | Finished? |
|---|---|---|---|---|---|---|---|
| Dec 9  | 1 h 44 m | 6 | 4 s    | 66 | 20 | 21 | no² |
| Dec 10 | 2 h 06 m | 0 | 38 m³  | 59 | 13 | 6  | no² |
| Dec 11 | 1 h 41 m | 1 | 5 s    | 79 | 24 | 4  | no² |
| Dec 12 | 1 h 30 m | 0 | 38 m³  | 84 | 25 | 6  | yes, 4 h 59 m in total |
| Dec 13 | 2 h 20 m | 1 | 11 m³  | 80 | 26 | 0  | yes, 7 h 47 m in total |

¹ The two title agents run in parallel; this is the slower one. Each took 1 h 15 m – 2 h 20 m.
² The run crashed after sourcing because the configured resume file had moved. This was fixed on Dec 11.
³ Usually seconds. These runs overlapped with the Mac sleeping, which the same days' logs also show; the cause
wasn't investigated further.

What this shows:
- **The ATS APIs find almost all the jobs, in seconds.** Over five runs they returned 59–84 postings a day,
  with exact publish dates and full descriptions, at no Claude cost.
- **The web search agents found 8 postings in 10 agent runs**, and each took over an hour. Their main
  value is finding *new boards* to add to the always-scanned list, not finding jobs directly.
- A full daily run takes **hours, unattended**, mostly waiting on Claude. It's built to run in the
  background, not to answer a search in seconds.

### Listings in the database (161 jobs from 89 companies, first seen Dec 5–12)

| | Jobs |
|---|---|
| From ATS APIs (Greenhouse 86, Ashby 14, Lever 10), dates exact | 110 |
| From web search and listing pages, dates checked on 6 of them | 51 |
| Average age when first found (where the posting date is known) | 4.6 days |
| Employer sponsors (from the posting or filing history) | 76 |
| Employer does not sponsor | 11 |
| Sponsorship unknown after research | 45 |
| Not checked yet (outside the 30-per-run research limit) | 29 |
| **Ready to apply** (sponsorship not ruled out, resume tailored or queued) | **40** |
| Applied | 21 |
| Skipped by you, expired, or outside your area | 56 |
| Rejected for no sponsorship | 44 |

### Resume tailoring

| | |
|---|---|
| Resumes tailored | 64 |
| Average keyword match before → after | **18.4% → 37.5%** (+19.1 points) |
| Smallest and largest gain | +0 and +50 points |
| Drafts refused for adding unsupported keywords | 1 job (no resume saved) |
| Claude usage per daily run, priced at API rates | $0.45 – $0.68 (it runs on a Claude Pro plan, so there is no extra bill) |

"Keyword match" is sidequest's own score: the weighted share of the posting's keywords that appear word for word
in the resume (required ×3, preferred ×2, mentioned ×1). It measures how closely the resume uses the posting's
wording. **It is not a measure of hiring outcomes.**

### Automation, speed, cost and reliability

`python -m sidequest metrics` produces these from the database, the usage log and the run, worker and auto-fill
logs, and saves them to `output/metrics.md`. Figures below are from **Dec 4–14, 2026**.

**Work the agents did for you**

| | |
|---|---|
| New postings screened (date, title, location, duplicates) | 117 (from 617 fetched across all runs, repeats included) |
| Postings dropped automatically for being outside the US | 130 |
| Sponsorship checks done for you | 118 (14 settled from the posting text alone, at no Claude cost) |
| Resumes tailored | 65 |
| Application forms auto-filled | 4 (26 fields) |
| Jobs you had to find yourself and paste in (coverage gap) | 2 |

**Speed**

| | |
|---|---|
| Scheduled daily run, start to finish | median 5.0 h (3.1–7.8 h, 3 finished runs), unattended |
| Sourcing stage of a daily run | median 2.1 h |
| "Tailor this job" request from the website | median 2 min |
| Your review of an auto-filled form before you submit | median 3 min |
| Posting date → you applied | median 3 days |
| Applications sent | 21, about 12.6 a week |

**Cost** (Claude, priced at API rates; it runs on a Claude plan, so none of this was billed)

| | |
|---|---|
| Total, Dec 4–14 | $5.37 |
| Per daily run | median $0.42 |
| Per tailored resume, all stages included | $0.078 |
| Per application sent | $0.26 |
| Biggest costs by stage | sponsorship research $2.02, tailoring $1.97, web search $1.05 |

Sponsorship research and web search cost about as much as tailoring, but web search found few jobs (see
above). Cutting web search to a weekly run would save the most money.

**Reliability**

| | |
|---|---|
| Pipeline runs finished / crashed | 10 / 3 (all 3 from the moved resume file, fixed Dec 11) |
| Tailoring failures | 4 (Mac asleep twice, one timeout, and 1 job where every draft overstated your skills) |
| "Tailor this job" requests: done / failed attempts | 4 / 5 (the moved resume file, then dropped database connections; each retry counts) |
| Auto-filler crashes | 69, from a startup bug fixed on Dec 13; no crashes since |
| Runs stopped by the Claude plan's usage limit | 0 |

### Not measured yet, and how to capture it

None of these claims are made in this README, because there is no data for them yet.

| Metric | Why it matters | How to capture it |
|---|---|---|
| **Time saved** | The main reason to automate | Time each task once by hand (screen a posting, check sponsorship, tailor a resume, fill a form) and put the minutes in `metrics.manual_minutes` in `config.yaml`. `sidequest metrics` then multiplies them by the counts above, only for the tasks you timed, and subtracts nothing it can't measure. Your own review time for auto-filled forms is shown next to it. |
| **What each application really costs** | API-rate cost isn't what you pay | Set `metrics.plan_usd_per_month` to your Claude plan's price. `sidequest metrics` spreads it over your application pace. |
| **Response rate and time to response** | Whether more applications lead to more interviews | Needs a history of status changes with dates (Applied → Interviewing → Offer or Rejected). The website currently keeps only the latest status. |
| **Interviews by keyword match, source and sponsorship verdict** | Whether tailoring and filtering pick the right jobs | Same status history, joined to each job's match score, source and verdict. |
| **Sponsorship accuracy** | A wrong "sponsors" wastes an application | A field on the job page for what the recruiter actually said, compared with the verdict. |
| **Resume edits before sending** | Whether tailored resumes are ready to use as-is | A yes/no on the job page: "I edited this resume before sending". |
| **Manual applications' time** | Auto-fill only covers some forms | Time from clicking *Open* to marking *Applied* for jobs without auto-fill. |
| **Duplicates merged per run** | Hidden manual work: the same role on several boards | A counter in the sourcing step's log line. |

## Product walkthrough

**1. Sign in.** The website is private to you and protected by one password.

<img src="docs/screenshots/login.png" alt="Sign-in page" width="600">

**2. Review today's jobs.** *To apply* lists sponsoring (or not yet ruled out) jobs with a tailored resume.
Each row shows the posting date (`*` means it came from a listing page, so check it), sponsorship, and the keyword
match before → after tailoring. Tabs hold *Applied*, *Skipped* and *No sponsorship*.

**3. Open a job.** You see the sponsorship verdict with its evidence and sources, the match score, the keywords
**left out** because nothing in your background supports them, your notes, and the full description.

<img src="docs/screenshots/job-detail.png" alt="Job detail page" width="700">

**4. Apply.** Download the tailored `.docx` and click *Open application*, or click **Auto-fill on my Mac**.
Your Mac then opens the form in Chrome within 5 minutes, fills it in, attaches the resume and notifies you. You
check every field and submit. When the confirmation page appears, the job moves to *Applied*.

**5. Track.** Set each job's status (Applied, Interviewing, Offer, Rejected, Skipped) and add notes. Changes sync
back to the Mac and the Excel tracker. Applying to one listing skips its duplicates in other cities.

**6. Tailor any job you find yourself.** Paste a posting link, optionally say what to emphasize, and your Mac's
job researcher, profiler and resume strategist produce a tailored resume. It then appears in the Jobs list.

<img src="docs/screenshots/tailor.png" alt="Tailor a job page" width="700">

## Demo

**[sidequest-kappa-six.vercel.app/demo](https://sidequest-kappa-six.vercel.app/demo)**: a public, read-only demo of
the dashboard with sample jobs from made-up companies. Status changes, notes, resume downloads and auto-fill are
turned off. The rest of the site holds one person's real job search and stays password-protected. To try it with
your own data, follow [Setup](#setup).

## Architecture

```mermaid
flowchart LR
  subgraph Mac["Your Mac (launchd schedules)"]
    direction TB
    R[sidequest run<br/>daily] --> S[Source]
    S --> V[Verify sponsorship]
    V --> T[Tailor]
    T --> REP[Report: Excel tracker,<br/>manual / auto-apply lists, .docx]
    W[sidequest worker<br/>every 5 min] --> CREW[Crew: researcher + profiler<br/>→ resume strategist]
    W --> F[sidequest fill<br/>Chrome via Playwright]
    DB[(SQLite)]
  end
  subgraph Ext["Outside services"]
    ATS[Greenhouse / Lever / Ashby<br/>public APIs]
    CL[Claude via Claude Code<br/>web search + fetch]
  end
  PG[(Postgres on Neon)]
  WEB[Next.js site on Vercel]
  S --> ATS
  S --> CL
  V --> CL
  T --> CL
  Mac <-- sync --> PG
  WEB <--> PG
  You((You)) --> WEB
```

- **The agents never run in the cloud.** They run on the Mac through `claude -p` (Claude Code) on a Claude Pro
  plan, or through the Anthropic API if you prefer (`llm.backend: api`).
- **The website only reads and writes the shared Postgres database.** Requests from the website ("tailor this
  job", "auto-fill on my Mac") are queued there and picked up by the Mac's worker. Status and note changes are
  pulled back to the Mac.

| Agent | What it does | Code |
|---|---|---|
| Web search agent (one per title, in parallel) | Claude + web search and fetch across LinkedIn, Indeed, Glassdoor, Wellfound, company sites and ATS boards | `sidequest/sourcing.py` |
| ATS board agents | Pull whole Greenhouse, Lever and Ashby boards through their public APIs (exact dates, full descriptions). Any board the web search turns up gets fully scanned too | `sidequest/sourcing.py` |
| Sponsorship agent | Scans the posting for sponsorship wording; otherwise researches the employer's visa-filing history (cached 30 days) | `sidequest/sponsorship.py` |
| Profiler agent | Builds one profile from your resume, LinkedIn export and write-up | `sidequest/profiler.py` |
| Tailor agent | Extracts keywords, rewrites the resume with the posting's exact wording for skills you have, checks evidence, up to 3 rounds | `sidequest/tailor.py` |
| Apply agent | Fills Greenhouse, Lever and Ashby forms in a visible browser and waits for you to submit | `sidequest/applier.py` |
| Crew (one job you picked) | Job researcher and profiler in parallel, then a resume strategist | `sidequest/job_crew.py`, `sidequest/crew.py` |
| Sync and worker | Mac ↔ Postgres sync, request queue, auto-fill hand-off | `sidequest/cloud.py` |
| Website | Jobs, job detail, tailor requests, sign-in | `web/` (Next.js 16, Tailwind 4) |

## Data sources

| Source | How it's used | Why |
|---|---|---|
| Greenhouse, Lever, Ashby public job board APIs | Main job source: whole boards, exact publish dates, full descriptions | Free, structured, reliable, and allowed |
| Indeed search via Firecrawl's API (optional: needs `FIRECRAWL_API_KEY` in `.env`) | One search per title and country each run, up to 100 postings, about 5 credits each; Greenhouse/Lever/Ashby boards behind postings are then fetched through their APIs | Seconds instead of hours, with Indeed's posting dates |
| Open web via Claude web search and fetch (LinkedIn, Indeed, Glassdoor, Wellfound, career pages) | Finds postings and, more usefully, new ATS boards to scan | Covers employers not yet on the board list |
| Employer visa filing data (US DOL H-1B LCA disclosures via public aggregators, UK sponsor register and similar) | Sponsorship verdict when the posting is silent | Postings rarely state sponsorship |
| Your resume (`.docx`, `.pdf`, `.md`), LinkedIn "Save to PDF" export, `extra_skills` | The **only** evidence the tailor may use | Keeps tailored resumes truthful |
| Your personal write-up | Steers what the resume leads with; **never** counts as evidence | — |

The agents never log in to or scrape LinkedIn; your LinkedIn data comes from the PDF you export.

## Design decisions

- **ATS APIs first, then Indeed, then web search.** The measured results back this up: the APIs return most jobs in
  seconds with exact dates; web search is slow and mostly finds new boards to scan.
- **Truthfulness is enforced in code, not only in prompts.** Every keyword in a draft is checked against your
  resume, LinkedIn export and `extra_skills`. A draft that adds an unsupported keyword is sent back. If every
  draft fails, no resume is saved.
- **A human always submits.** The apply agent fills forms but never clicks Submit, and sites whose terms
  forbid automated applying go to a manual list.
- **Cheap reads before expensive research.** Sponsorship is first decided from the posting text (free). Only
  silent postings trigger employer research, which is capped per run (`limits.max_verify_per_run`) and cached
  for 30 days. In one measured run, 70 of 79 new jobs were decided from the posting text alone.
- **Runs on a Claude subscription, not per-call billing.** It uses the cheapest current model (Claude Haiku
  5.5) through Claude Code. Each run's cost at API rates is logged in `data/usage_log.jsonl` so you can see what
  the same work would cost on the API.
- **Agents stay local; the website is a thin view.** Resumes and your profile stay on the Mac. The website
  (Vercel's free tier plus Neon's free Postgres) only stores what you need to review and track jobs.
- **Each run only processes new postings.** Jobs already in `data/sidequest.db` are skipped, so running daily
  stays cheap. Base resume and profile are cached by content hash.
- Smaller choices from turning the crewAI course pattern into this project are recorded in
  [`resolved-decisions.md`](resolved-decisions.md).

## Limitations

- **Slow.** A daily run takes 5–8 hours unattended (see [Measured results](#measured-results)), so it isn't an
  on-demand search.
- **Your Mac must be on and awake.** The pipeline, worker and auto-fill run there, and sleep breaks Claude calls
  mid-run (seen on Dec 11 and 12).
- **Board coverage is only as good as the board list.** Employers on Workday, iCIMS or their own systems are
  found only through web search, which found few postings.
- **Sponsorship verdicts are probabilistic.** Filing history shows an employer sponsored *some* roles, not that
  it will sponsor *this* one. 45 of 161 jobs stayed "unknown". Confirm with the recruiter.
- **Dates from listing pages can be wrong.** Those dates are marked `*`.
- **Keyword match ≠ fit.** The score rewards exact wording. It doesn't judge seniority, domain or whether you'd
  be competitive.
- **Single user.** One password, one profile, one resume set.
- **Auto-fill covers Greenhouse, Lever and Ashby only.** Custom questions and some dropdowns are left to you.
- **US-centric sponsorship rules.** Location parsing and filing-data research are tuned for the United States.
  The UK sponsor register is the only other source.

## Setup

**Requirements:** macOS, Python 3 (developed on 3.14), Node 20+ (for the website), Claude Code signed in to a Claude Pro or Max
plan (or an Anthropic API key), and Google Chrome for auto-fill.

```bash
git clone https://github.com/purva-tayade/sidequest.git ~/sidequest
cd ~/sidequest
python3 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # for the apply agent
cp config.example.yaml config.yaml
```

Edit `config.yaml`:
- `resume_path`: your base resume (`.docx`, `.pdf`, `.md` or `.txt`)
- `linkedin_pdf` (LinkedIn: your profile > More > Save to PDF) and `personal_writeup`: optional
- `search.titles`, `search.countries`, `sources.ats_boards` (e.g. `greenhouse:stripe`, `lever:palantir`, `ashby:openai`)
- `profile`: name, email, phone and so on, used to fill application forms
- `llm.backend`: `claude_code` (your Claude plan) or `api` (then `export ANTHROPIC_API_KEY=...`). With `api`,
  web search must be enabled for your organization in the Claude Console (Settings > Privacy).

**Schedules (optional):** `deploy/` has three launchd jobs: the daily run (`daily_run.sh` at 8:00 every morning),
the worker (checks the website's queue every 5 minutes) and the auto-filler (started by the worker when needed).
They use `/Users/purva/sidequest`; change the paths to your clone, copy them to `~/Library/LaunchAgents/` and load
them with `launchctl load`.

**Failure alerts:** on a Mac, sidequest shows a notification when the daily run finishes or fails, when auto-fill
crashes, when the website worker crashes, and when the website can't be updated for 30 minutes. A repeating
problem alerts once, and again when it clears (state in `data/alerts.json`).

**Website (optional):** see [`web/README.md`](web/README.md). In short: create a Vercel project from `web/`, add
Neon Postgres (free), set `APP_PASSWORD` and `AUTH_SECRET`, and put the same `DATABASE_URL` in `~/sidequest/.env`.
The first `sidequest sync` creates the tables.

## Running it

```bash
.venv/bin/python -m sidequest run      # source -> verify sponsorship -> tailor -> report
.venv/bin/python -m sidequest apply    # review and submit the auto-apply queue
.venv/bin/python -m sidequest list     # everything tracked, by status
.venv/bin/python -m sidequest run --only source,verify   # run just some stages
.venv/bin/python -m sidequest crew --inputs job.json     # tailor one job you picked (see samples/crew_inputs.example.json)
.venv/bin/python -m sidequest sync     # sync with the website now
.venv/bin/python -m sidequest measure  # small run (1 title, 3 resumes) to measure duration and plan usage
.venv/bin/python -m sidequest metrics  # work done, speed, cost, reliability and time saved -> output/metrics.md
```

`crew` needs `job_posting_url` in `job.json`; `linkedin_pdf` and `personal_writeup` are optional (they default to
config.yaml). A bad input file is refused with exit code 2 before any model call.

Outputs, in `output/`:
- `manual_apply.md` / `.csv`: jobs you apply to yourself, each with its tailored resume
- `auto_apply_queue.md` / `.csv`: jobs the apply agent can fill
- `resumes/*.docx`: one tailored Word resume per job

Logs go to `data/logs/`. Per-call Claude usage goes to `data/usage_log.jsonl`.

To spend less, lower `search.titles`, `web_results_per_title` or `limits.max_tailor_per_run`. For stronger
tailoring, set `llm.model: claude-opus-5-5`.

### Tests
```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest        # offline: stand-in model and saved pages, no plan usage
```

## Later enhancements

Some of these exist in a basic form; the gap is noted for each.

- **Resume-based matching for ranking.** Today the keyword match is used to pick which jobs get tailored first.
  Next: score *every* sourced job against your profile (skills, seniority, domain) before tailoring, show the
  score in the list, and hide poor fits. Then measure whether it ranks the jobs you choose to apply to higher.
- **Saved jobs.** Add a *Saved* status and tab for jobs you want to come back to, separate from *To apply*.
  Today the choice is only Not applied or Skipped.
- **Application tracking.** Statuses, notes and the Excel tracker exist. Next: dates for each status change,
  follow-up reminders, and a funnel view (applied → interviewing → offer). That would also produce the outcome
  data needed to test whether match scores predict interviews.
- **User feedback.** Thumbs up or down on jobs and on tailored resumes, with a reason ("wrong seniority", "not my
  domain", "resume overstates X"). Use it to tune search titles, excluded keywords and the tailor's prompts, and
  to measure sponsorship-verdict accuracy.
- **Faster sourcing.** Run web search weekly to discover boards, and scan boards (seconds) daily. Add Workday and
  SmartRecruiters APIs where they're public.
- **Capture the missing metrics** in [Not measured yet](#not-measured-yet-and-how-to-capture-it): your manual task
  timings for time saved, status history for response rates, and recruiter answers for sponsorship accuracy.
