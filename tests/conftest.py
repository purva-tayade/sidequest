"""Shared test stand-ins. Every test runs offline: no Claude calls, no web, no plan usage.

FakeLLM is a STAND-IN for the model: it answers each schema with a fixed reply and records every call.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from sidequest import sourcing
from sidequest.models import (CandidateProfile, EducationEntry, EvidenceList, ExperienceEntry, JDKeywords, JobPosting,
                              Keyword, Resume, SkillGroup, TailorResult)

FIX = Path(__file__).parent / "fixtures"
JOB_URL = "https://jobs.example.test/lumen-tide/pm-growth"

KEYWORDS = [
    Keyword(term="SQL", variants=[], category="hard_skill", importance="required"),
    Keyword(term="A/B testing", variants=["experimentation"], category="methodology", importance="required"),
    Keyword(term="Kubernetes", variants=["k8s"], category="tool", importance="required"),
    Keyword(term="Amplitude", variants=[], category="tool", importance="preferred"),
    # Sentence-like "keyword" the researcher sometimes returns; must be dropped before tailoring.
    Keyword(term="launched a model or behavior-centric capability", variants=[], category="hard_skill",
            importance="preferred"),
]
LONG_KEYWORD = KEYWORDS[-1].term


def base_resume() -> Resume:
    return Resume(
        name="Alex Rivera", email="alex@example.test", phone="", location="", links=[],
        summary="Product manager with 6 years in B2B software.",
        skills=[SkillGroup(category="Skills", items=["SQL", "A/B testing", "roadmapping", "Python"])],
        experience=[ExperienceEntry(company="Harbor Analytics", title="Product Manager", location="", dates="2021-2026",
                                    bullets=["Ran A/B testing for onboarding and owned the growth roadmap.",
                                             "Wrote SQL to size opportunities."]),
                    ExperienceEntry(company="Northwind Labs", title="Business Analyst", location="", dates="2019-2021",
                                    bullets=["Built reporting in Python."])],
        projects=[], education=[EducationEntry(institution="State University", degree="BS", location="", dates="2019",
                                               details=[])],
        certifications=[])


def tailored(extra_skills: list[str]) -> TailorResult:
    r = base_resume().model_copy(deep=True)
    r.skills = [SkillGroup(category="Skills", items=["SQL", "A/B testing", *extra_skills])]
    return TailorResult(resume=r, omitted_keywords=["Kubernetes"], change_notes=[])


class FakeLLM:
    """STAND-IN model. TailorResult: the first draft tries to claim Kubernetes (which the candidate doesn't have);
    after the truthfulness check sends it back, the second draft claims only what's backed by evidence.
    stubborn=True: drafts never work in the LinkedIn-backed keyword (Amplitude), however often they're asked."""

    def __init__(self, delay: float = 0.3, fail_profile: bool = False, stubborn: bool = False):
        self.delay = delay
        self.stubborn = stubborn
        self.fail_profile = fail_profile
        self.calls: list[dict] = []
        self.lock = threading.Lock()

    def structured(self, system, prompt, schema, *, tools=None, effort="medium", max_tokens=16000, stage="other"):
        start = time.time()
        name = schema.__name__
        if name in ("JobPosting", "JDKeywords", "CandidateProfile"):
            time.sleep(self.delay)  # long enough to see research and profile overlap
        if name == "Resume":
            out = base_resume()
        elif name == "JobPosting":
            out = JobPosting(title="Product Manager, Growth", company="Lumen Tide", location="Remote, US",
                             keywords=KEYWORDS)
        elif name == "JDKeywords":
            out = JDKeywords(keywords=KEYWORDS)
        elif name == "EvidenceList":
            out = EvidenceList(items=[])
        elif name == "CandidateProfile":
            if self.fail_profile:
                raise RuntimeError("stand-in profiler failure")
            out = CandidateProfile(headline="Growth PM", skills=["SQL", "A/B testing"], highlights=["Ran A/B testing"],
                                   interests=["growth"], direction="wants to learn Kubernetes",
                                   lead_with=["A/B testing"])
        elif name == "TailorResult":
            backed = [k for k in ("Amplitude",) if f"- {k} [" in prompt and not self.stubborn]
            out = tailored(backed if "previous draft had problems" in prompt else [*backed, "Kubernetes"])
        else:
            raise AssertionError(f"unexpected schema {name}")
        with self.lock:
            self.calls.append({"schema": name, "stage": stage, "prompt": prompt, "tools": tools,
                               "start": start, "end": time.time()})
        return out

    def of(self, schema: str) -> list[dict]:
        return [c for c in self.calls if c["schema"] == schema]


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def fake_web(monkeypatch):
    """STAND-IN for the web: serves saved pages and counts fetches per URL."""
    pages = {JOB_URL: (FIX / "job_page.txt").read_text() * 12}  # long enough to count as a real page
    counts: dict[str, int] = {}

    def fetch(url):
        counts[url] = counts.get(url, 0) + 1
        if url not in pages:
            raise AssertionError(f"test tried to fetch an unknown URL: {url}")
        return pages[url]

    sourcing.PAGES.clear()
    monkeypatch.setattr(sourcing, "_fetch_page_text", fetch)
    monkeypatch.setattr(sourcing, "_fetch_ats_job", lambda url: "")
    yield counts
    sourcing.PAGES.clear()


@pytest.fixture
def cfg(tmp_path):
    return {
        "resume_path": str(FIX / "resume.md"),
        "linkedin_pdf": str(FIX / "linkedin.txt"),
        "personal_writeup": "I want to move into growth product work and learn Kubernetes.",
        "extra_skills": [],
        "search": {"titles": ["Product Manager"], "countries": [], "max_age_days": 14},
        "limits": {"max_tailor_per_run": 5, "max_keywords_per_run": 5},
        "llm": {"backend": "claude_code", "tailor_rounds": 3, "tailor_effort": "medium"},
        "tracker_path": str(tmp_path / "tracker.xlsx"),
        "profile": {"name": "Alex Rivera", "email": "alex@example.test"},
    }
