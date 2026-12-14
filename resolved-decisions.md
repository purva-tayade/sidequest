# Resolved decisions: crewAI spec patterns added to sidequest (2026-12-09)

Spec: a build spec derived from the "Multi AI Agent Systems with crewAI" course (not included in this repo). It is applied to the existing sidequest
pipeline rather than built as a separate `job_crew` package, at the owner's request.

| Question | Choice | vs. course |
|---|---|---|
| C1 Job | C1a Tailor a job application (inside sidequest) | = course choice |
| C2 Crew size | C2b Without interview preparation: research, profile, strategy | ≠ course choice (course used: C2a, all four agents) |
| C3 Provider | Anthropic Claude via the existing backends (`claude -p` on the Pro plan, or the API) | ≠ course choice (course used: C3a OpenAI) |
| C4 Start | C4a A command: `python -m sidequest crew --inputs job.json` | = recommended |
| C5 Web search | C5a None in the crew: it reads the link it's given (the daily run's sourcing keeps its own search) | = recommended |
| C6 Resume reading | C6b Read whole only (keyword-evidence check instead of embeddings) | ≠ course choice (course used: C6a) |
| C7 Reviewer | C7a None as a separate agent; sidequest's evidence check already sends drafts back up to 3 rounds | = course choice |
| C8 Order | C8a Dependency order, independent tasks in parallel (`sidequest/crew.py`) | = course choice |
| C9 Delegation | C9b No delegation | ≠ course choice (course used: C9a) |
| C10 Pauses | C10a No pauses (applying keeps its own per-job approval) | = course choice |
| C11 Memory | C11a None (base resume and profile are cached by content instead) | = course choice |
| C12 Results | `.docx` resume only (the owner's resumes are Word files) | ≠ course choice (course used: C12a markdown) |

Profile source: the owner's **LinkedIn export** (Save to PDF) replaces the GitHub profile. The agent never visits
LinkedIn, whose terms forbid scraping. The profiler also runs in the daily run.

Model roles: job researcher, profiler and resume strategist all use `llm.model` from config.yaml (currently
`claude-haiku-5-5`).

Rules kept from the spec:
- Inputs are checked before any model call; the command exits 2 and names each bad field.
- Results are passed along task dependencies, and research and profile run in parallel.
- A failed task names itself in the error, and tasks that depend on it never start.
- Each page is fetched once per run.
- The step log names each agent.
- The personal write-up is never evidence of a skill.

What to check (non-recommended choices), covered by `tests/`:
- C2b: only the tailored resume is written, and it uses both the job research and the profile
  (`test_research_and_profile_run_together_then_strategy_gets_both`).
- C9b: no agent can hand off work. Agents are plain functions, so there is no delegation path.

Tests: `.venv/bin/python -m pytest` runs offline (stand-in model and saved pages; no plan usage).
