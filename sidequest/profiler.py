"""Profiler agent: one picture of the candidate from their resume, LinkedIn export and personal write-up.

- Resume and LinkedIn export are records of what the candidate has done: they count as evidence when tailoring.
- The write-up is the candidate's own note on what they want next: it steers emphasis, but is never evidence
  of a skill ("I want to learn Kubernetes" must not put Kubernetes on a resume).

The profile is cached by the content of its inputs, so a daily run builds it once until something changes.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from .models import CandidateProfile
from .tailor import read_resume_file

log = logging.getLogger(__name__)

SYSTEM = """You build a factual profile of a job candidate for a resume writer.
- Facts (skills, highlights) come ONLY from the resume and the LinkedIn profile. Never infer a skill from a related one.
- The personal write-up states what the candidate wants. Use it for direction, interests and lead_with,
  never as evidence that they have a skill.
- Keep wording close to the sources. No embellishment, no invented numbers."""


def load_linkedin(path: str | Path | None) -> str:
    """Text of the LinkedIn export (LinkedIn: More > Save to PDF). "" when not configured or not found."""
    if not path:
        return ""
    p = Path(path).expanduser()
    if not p.is_file():
        log.warning("LinkedIn export not found at %s; profiling from your resume and write-up only "
                    "(on LinkedIn: open your profile > More > Save to PDF)", p)
        return ""
    return read_resume_file(p)


def build_profile(llm, resume_text: str, linkedin_text: str, writeup: str, cache_dir: Path) -> CandidateProfile | None:
    """None when there is nothing beyond the resume to profile (no LinkedIn export and no write-up)."""
    writeup = (writeup or "").strip()
    if not linkedin_text.strip() and not writeup:
        log.info("profiler: no LinkedIn export or write-up configured; tailoring from your resume alone")
        return None
    digest = hashlib.sha1("\x00".join([resume_text, linkedin_text, writeup]).encode()).hexdigest()[:12]
    cache = cache_dir / f"profile_{digest}.json"
    if cache.exists():
        log.info("profiler: using cached profile (%s)", cache.name)
        return CandidateProfile.model_validate_json(cache.read_text())
    prompt = f"""Build the candidate's profile.

<resume>
{resume_text}
</resume>

<linkedin_profile>
{linkedin_text or '(not provided)'}
</linkedin_profile>

<personal_writeup>
{writeup or '(not provided)'}
</personal_writeup>"""
    profile = llm.structured(SYSTEM, prompt, CandidateProfile, effort="low", stage="profile")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(profile.model_dump_json(indent=2))
    return profile
