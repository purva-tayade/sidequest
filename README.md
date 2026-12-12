# sidequest: multi-agent job search

Finds jobs posted **less than 14 days ago**, at any company size and in any location, **from employers that sponsor visas**.
It then tailors your resume to each job description for the **highest truthful keyword match** and helps you apply.

## Agents

| Agent | What it does |
|---|---|
| Web search agent (one per title, run in parallel) | Claude + web search/fetch across LinkedIn, Indeed, Glassdoor, Wellfound, company sites and ATS boards |
| ATS board agents | Pull Greenhouse / Lever / Ashby boards through their public APIs (exact publish dates, full descriptions). Any board the web search turns up gets fully scanned too |
| Sponsorship agent | 1) scans the job description for "we sponsor" or "no sponsorship / citizens only / clearance" wording; 2) otherwise checks the employer's visa-filing history (H-1B LCA data, the UK sponsor register, etc.), cached for 30 days |
| Profiler agent | Builds one profile from your resume, LinkedIn export and write-up (runs alongside keyword research) |
| Tailor agent | Extracts the job description's keywords, then rewrites your resume to use its **exact wording** for skills you have. Scores it and repeats up to 3 rounds. Any keyword with no evidence in your resume or `extra_skills` is rejected |
| Apply agent | Opens Greenhouse / Lever / Ashby forms in a visible browser, fills them in, uploads the tailored resume, and **waits for your approval** before submitting |

Jobs on LinkedIn, Indeed, Glassdoor, ZipRecruiter and similar sites (whose terms prohibit automated applying), or on application systems the agent can't fill (Workday, etc.), go to **`output/manual_apply.md`** with a tailored resume for each.

## Setup

```bash
cd ~/sidequest
export ANTHROPIC_API_KEY=sk-ant-...      # or: ant auth login
# edit config.yaml: resume_path, profile, search.titles
```
Web search must be enabled for your organization in the Claude Console (Settings > Privacy).

## Run

```bash
.venv/bin/python -m sidequest run      # source -> verify sponsorship -> tailor -> report
.venv/bin/python -m sidequest apply    # review and submit the auto-apply queue
.venv/bin/python -m sidequest list     # everything tracked, by status
.venv/bin/python -m sidequest run --only source,verify   # run just some stages
```

### One job you picked: `crew`

```bash
.venv/bin/python -m sidequest crew --inputs job.json    # see samples/crew_inputs.example.json
```
`job.json` needs `job_posting_url`; `linkedin_pdf` and `personal_writeup` are optional (defaults from config.yaml).
Three agents: the **job researcher** (reads the posting) and the **profiler** (your resume, LinkedIn export and
write-up) run at the same time; then the **resume strategist** tailors your resume from both. The `.docx` goes to
`output/resumes/` and the job is added to the tracker. A bad input file is refused (exit code 2) before any model call.

### Profiler (daily run and `crew`)
Set `linkedin_pdf` (LinkedIn: your profile > More > Save to PDF) and `personal_writeup` in config.yaml.
Skills on your LinkedIn export count as evidence, like your resume. The write-up only steers what the
resume leads with; it never counts as evidence. The profile is built once and reused until any of the three changes.

### Website (optional)
`web/` is a Next.js dashboard for Vercel's free plan; see `web/README.md`. With `DATABASE_URL` in `.env`,
`run`, `apply` and `crew` sync to it automatically: your status changes and notes from the website come back here
(like Excel edits do), and results go up. `sidequest worker` (every 5 min via `deploy/com.sidequest.worker.plist`)
runs the website's "tailor this job" requests on your Claude plan. The agents themselves never run in the cloud.
A job page's **Auto-fill on my Mac** button queues the job; the worker then starts `sidequest fill`
(`deploy/com.sidequest.filler.plist`, no schedule of its own), which opens the form in Chrome, fills it, sends a
notification, and waits up to 45 minutes. It never submits: you review and click Submit, and when the confirmation
page appears the job is marked Applied here and on the website. The Mac must be awake and logged in.

### Tests
```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest        # offline: stand-in model and saved pages, no plan usage
```

Outputs, in `output/`:
- `manual_apply.md` / `.csv`: jobs you apply to yourself, each with its tailored resume
- `auto_apply_queue.md` / `.csv`: jobs the apply agent can fill
- `resumes/*.docx`: one tailored Word resume per job

Each run skips jobs it has already seen (tracked in `data/sidequest.db`), so running it daily only processes new postings.

## Notes
- Match % = weighted share of job-description keywords that appear verbatim (required x3, preferred x2, mentioned x1).
  Keywords you don't have are listed in `omitted_keywords`, never added.
- Dates marked `*` came from a listing page rather than an ATS API; check them before applying.
- Model: Claude Haiku 5.5 (`claude-haiku-5-5`), the cheapest current model. Token costs are small;
  the biggest cost is web searches (billed per search). Lower `search.titles`, `web_results_per_title` or
  `limits.max_tailor_per_run` to spend less. For stronger tailoring, set `llm.model: claude-opus-5-5`.
# Job-Scout-
# sidequest
