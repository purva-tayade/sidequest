"""`sidequest crew`: tailor your resume to one job posting you pick.

  research (Job researcher) ──┐
                              ├──> strategy (Resume strategist) ──> output/resumes/<job>.docx
  profile  (Profiler)       ──┘

Research and profile run at the same time; the strategist starts when both have finished and works from both.
Inputs come from a JSON file and are checked before any model call.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from . import profiler, sourcing, sponsorship, tailor
from .crew import Task, run_tasks
from .llm import WEB_FETCH
from .models import JDKeywords, Job, JobPosting

log = logging.getLogger("sidequest")


# ---------- inputs ----------

class CrewInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_posting_url: str
    linkedin_pdf: str | None = None  # default: linkedin_pdf in config.yaml
    personal_writeup: str | None = None  # default: personal_writeup in config.yaml

    @field_validator("job_posting_url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not re.fullmatch(r"https?://\S+", v.strip()):
            raise ValueError("must be a full http(s):// link")
        return v.strip()

    @field_validator("linkedin_pdf")
    @classmethod
    def _file(cls, v: str | None) -> str | None:
        if v is not None and not Path(v).expanduser().is_file():
            raise ValueError(f"file not found: {v}")
        return v

    @field_validator("personal_writeup")
    @classmethod
    def _text(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("must not be empty (leave the field out instead)")
        return v


class InputError(ValueError):
    def __init__(self, problems: list[tuple[str, str]]):
        self.fields = [f for f, _ in problems]
        super().__init__("\n".join(f"  {f}: {msg}" for f, msg in problems))


def load_inputs(path: Path) -> CrewInputs:
    try:
        data = json.loads(Path(path).read_text())
    except FileNotFoundError:
        raise InputError([("--inputs", f"file not found: {path}")])
    except json.JSONDecodeError as e:
        raise InputError([("--inputs", f"not valid JSON: {e}")])
    if not isinstance(data, dict):
        raise InputError([("--inputs", "must be a JSON object")])
    try:
        return CrewInputs.model_validate(data)
    except ValidationError as e:
        problems = []
        for err in e.errors():
            field = ".".join(str(x) for x in err["loc"]) or "--inputs"
            msg = {"missing": "required", "extra_forbidden": "unknown field"}.get(err["type"], err["msg"])
            problems.append((field, msg.removeprefix("Value error, ")))
        raise InputError(problems)


# ---------- agents ----------

RESEARCH_SYSTEM = """You are a job researcher. You read one job posting and report what the employer is screening for.
Report only what the posting says; never invent a requirement."""

RESEARCH_PROMPT = """Read this job posting and extract:
- title, company, location (as stated; "" if not stated)
- keywords: every term an ATS or recruiter would screen for (hard skills, tools, domain knowledge, methodologies,
  certifications, soft skills). term = the EXACT wording in the posting; """ + tailor.KEYWORD_RULE + """
  variants = synonyms/acronyms;
  importance = "required" (must-have), "preferred" (nice-to-have) or "mentioned".
  Do NOT include years-of-experience requirements, lists of acceptable degree majors, or the company's department names.
"""


def research_job(llm, url: str) -> tuple[JobPosting, str]:
    """Job researcher: returns the posting's details and its text."""
    text = sourcing.fetch_job_text(url)
    if len(text) >= 400:
        posting = llm.structured(RESEARCH_SYSTEM, f"{RESEARCH_PROMPT}\nPosting URL: {url}\n<job_posting>\n{text[:30000]}\n</job_posting>",
                                 JobPosting, effort="low", stage="crew_research")
    else:
        # Pages built by JavaScript come back nearly empty; let the agent read the page itself.
        log.info("  the page gave little text; the job researcher will read it with web fetch")
        posting = llm.structured(RESEARCH_SYSTEM, f"{RESEARCH_PROMPT}\nFetch and read the posting at {url}.",
                                 JobPosting, tools=[WEB_FETCH], effort="low", stage="crew_research")
    posting = posting.model_copy(update={"keywords": tailor.clean_keywords(posting.keywords)})
    if not posting.keywords:
        raise RuntimeError(f"no requirements found in the posting at {url}; is the link a job posting?")
    description = text if len(text) >= 400 else "\n".join(
        [f"{posting.title} at {posting.company}"] + [f"- {k.term} ({k.importance})" for k in posting.keywords])
    return posting, description


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-")[:40]


def run_crew(cfg: dict, inputs: CrewInputs, llm, data_dir: Path, out_dir: Path, db=None) -> dict:
    """Tailor the resume for one posting. Returns {path, title, company, match_before, match_after, omitted, sponsorship}."""
    data_dir.mkdir(parents=True, exist_ok=True)
    rp = cfg["resume_path"]
    paths = [Path(p).expanduser() for p in (rp if isinstance(rp, list) else [rp])]
    base, base_text = tailor.load_base_resume(llm, paths if len(paths) > 1 else paths[0], data_dir)
    linkedin_text = profiler.load_linkedin(inputs.linkedin_pdf or cfg.get("linkedin_pdf"))
    writeup = inputs.personal_writeup or cfg.get("personal_writeup") or ""
    llm_cfg = cfg.get("llm", {})

    def strategy(ctx):
        posting, description = ctx["research"]
        result, after = tailor.tailor_resume(
            llm, base, base_text, cfg.get("extra_skills") or [], posting.title, posting.company, description,
            posting.keywords, rounds=llm_cfg.get("tailor_rounds", 3), effort=llm_cfg.get("tailor_effort", "medium"),
            profile=ctx["profile"], linkedin_text=linkedin_text)
        return result, after

    results = run_tasks([
        Task("research", "Job researcher", lambda _: research_job(llm, inputs.job_posting_url)),
        Task("profile", "Profiler", lambda _: profiler.build_profile(llm, base_text, linkedin_text, writeup, data_dir)),
        Task("strategy", "Resume strategist", strategy, depends_on=("research", "profile")),
    ])
    posting, description = results["research"]
    result, after = results["strategy"]
    before, _, _ = tailor.score(base_text, posting.keywords)
    job = Job(url=inputs.job_posting_url, title=posting.title, company=posting.company, location=posting.location,
              posted_at=date.today().isoformat(), source="pasted", description=description,
              apply_url=inputs.job_posting_url, date_verified=False,
              ats=(sourcing.detect_ats(inputs.job_posting_url) or (None,))[0])
    name = f"{date.today().isoformat()}_{_slug(posting.company)}_{_slug(posting.title)}_{job.id[:6]}"
    path = tailor.save_resume(result.resume, out_dir / "resumes" / name)
    scan = sponsorship.scan_description(description)

    if db is not None:  # show it in the tracker alongside the daily run's jobs
        db.add_job(job)
        db.update(job.id, status="tailored", resume_path=str(path), match_before=before, match_after=after,
                  omitted_keywords=", ".join(result.omitted_keywords),
                  keywords_json=tailor.keywords_to_json(JDKeywords(keywords=posting.keywords)),
                  sponsorship=scan[0] if scan else "unknown",
                  sponsorship_evidence=f"Job description: {scan[1]}" if scan else "Not checked")
    return {"job_id": job.id, "path": path, "title": posting.title, "company": posting.company, "match_before": before,
            "match_after": after, "omitted": result.omitted_keywords,
            "sponsorship": f"{scan[0]}: {scan[1]}" if scan else "the posting doesn't say"}
