"""Shared data types: the Job record and the structured-output schemas the agents return."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict

# Sites whose terms forbid automated applications (or that we can't fill reliably).
# Jobs found here go on the manual-apply list instead of the auto-apply queue.
NO_AUTOMATION_SITES = {
    "linkedin.com": "LinkedIn prohibits automated applications",
    "indeed.com": "Indeed prohibits automated applications",
    "glassdoor.com": "Glassdoor prohibits automated applications",
    "ziprecruiter.com": "ZipRecruiter prohibits automated applications",
    "monster.com": "Monster prohibits automated applications",
    "dice.com": "Dice prohibits automated applications",
    "wellfound.com": "Wellfound requires a logged-in profile; apply manually",
    "joinhandshake.com": "Handshake prohibits automated applications",
    "simplyhired.com": "SimplyHired prohibits automated applications",
}
AUTO_APPLY_ATS = {"greenhouse", "lever", "ashby"}


@dataclass
class Job:
    url: str
    title: str
    company: str
    location: str
    posted_at: str  # ISO date YYYY-MM-DD
    source: str  # "greenhouse" | "lever" | "ashby" | "indeed" | "web" | "pasted"
    description: str = ""
    apply_url: str = ""
    ats: str | None = None
    date_verified: bool = True  # False when the date came from a search snippet/page text
    extra: dict = field(default_factory=dict)

    @property
    def id(self) -> str:
        url = self.url.strip().lower()
        # Job boards like Indeed (?jk=) and Glassdoor (?jl=) put the job's identity in the query string.
        keep = re.search(r"[?&]((?:jk|jl|gh_jid)=[^&#]+)", url)
        norm = re.sub(r"[?#].*$", "", url).rstrip("/") + ("?" + keep.group(1) if keep else "")
        return hashlib.sha1(norm.encode()).hexdigest()[:16]

    def manual_reason(self) -> str | None:
        """None if the apply agent can fill this application; otherwise why it can't."""
        host = re.sub(r"^https?://(www\.)?", "", (self.apply_url or self.url).lower()).split("/")[0]
        for site, reason in NO_AUTOMATION_SITES.items():
            if host == site or host.endswith("." + site):
                return reason
        if self.ats in AUTO_APPLY_ATS:
            return None
        return "Application system not supported for auto-fill; apply manually"


# ---------- Structured outputs (all objects strict: every field required, no extras) ----------

class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(Strict):
    term: str
    quote: str  # exact excerpt from the candidate's resume that shows they have this skill/experience


class EvidenceList(Strict):
    items: list[Evidence]


class FoundPosting(Strict):
    title: str
    company: str
    location: str
    url: str
    apply_url: str | None
    posted_date: str  # YYYY-MM-DD
    date_evidence: str
    sponsorship_mention: str | None


class FoundPostings(Strict):
    postings: list[FoundPosting]


class SponsorshipVerdict(Strict):
    verdict: Literal["sponsors", "does_not_sponsor", "unknown"]
    confidence: Literal["high", "medium", "low"]
    evidence: str
    sources: list[str]


class Keyword(Strict):
    term: str  # exact wording used in the job description
    variants: list[str]  # synonyms/acronyms/spellings that mean the same thing
    category: Literal["hard_skill", "tool", "domain", "soft_skill", "certification", "title", "methodology"]
    importance: Literal["required", "preferred", "mentioned"]


class JDKeywords(Strict):
    keywords: list[Keyword]


class SkillGroup(Strict):
    category: str
    items: list[str]


class ExperienceEntry(Strict):
    company: str
    title: str
    location: str
    dates: str
    bullets: list[str]


class ProjectEntry(Strict):
    name: str
    link: str | None
    bullets: list[str]


class EducationEntry(Strict):
    institution: str
    degree: str
    location: str
    dates: str
    details: list[str]


class Resume(Strict):
    name: str
    email: str
    phone: str
    location: str
    links: list[str]
    summary: str
    skills: list[SkillGroup]
    experience: list[ExperienceEntry]
    projects: list[ProjectEntry]
    education: list[EducationEntry]
    certifications: list[str]


class TailorResult(Strict):
    resume: Resume
    omitted_keywords: list[str]  # JD keywords left out because the candidate's resume doesn't support them
    change_notes: list[str]


class CandidateProfile(Strict):
    """The profiler agent's picture of the candidate, built from their resume, LinkedIn export and write-up."""
    headline: str  # one line: who the candidate is professionally
    skills: list[str]  # skills found in the resume or LinkedIn export (never from the write-up alone)
    highlights: list[str]  # strongest achievements, each traceable to the resume or LinkedIn export
    interests: list[str]  # domains and kinds of work the candidate is drawn to
    direction: str  # what the candidate wants next, from their write-up ("" if no write-up)
    lead_with: list[str]  # what a tailored resume should put first, given the above


class JobPosting(Strict):
    """The job researcher agent's reading of one posting."""
    title: str
    company: str
    location: str
    keywords: list[Keyword]
