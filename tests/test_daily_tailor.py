"""The daily run's tailor stage: keyword research and the profiler in parallel, then tailoring with the profile."""
from datetime import date

from conftest import FakeLLM
from sidequest.models import Job
from sidequest.orchestrator import Pipeline


def make_pipeline(cfg, tmp_path, llm):
    pipe = Pipeline(cfg, tmp_path)
    pipe.llm = llm
    job = Job(url="https://boards.greenhouse.io/lumentide/jobs/1", title="Product Manager, Growth",
              company="Lumen Tide", location="Remote", posted_at=date.today().isoformat(), source="greenhouse",
              ats="greenhouse", description="We need SQL, A/B testing, Kubernetes and Amplitude. " * 40)
    pipe.db.add_job(job)
    pipe.db.update(job.id, status="eligible")
    return pipe, job


def test_daily_tailoring_uses_the_profile_and_stays_truthful(cfg, tmp_path, fake_llm):
    pipe, job = make_pipeline(cfg, tmp_path, fake_llm)
    pipe.tailor()
    row, = pipe.db.jobs()
    assert row["status"] == "tailored" and row["resume_path"].endswith(".docx")
    assert "Kubernetes" in row["omitted_keywords"]
    kw, = fake_llm.of("JDKeywords")
    profile, = fake_llm.of("CandidateProfile")
    first_draft = fake_llm.of("TailorResult")[0]
    assert profile["start"] < kw["end"] and kw["start"] < profile["end"]
    assert first_draft["start"] >= max(kw["end"], profile["end"])
    assert "<candidate_profile>" in first_draft["prompt"]


def test_profiler_failure_does_not_stop_tailoring(cfg, tmp_path):
    llm = FakeLLM(fail_profile=True)
    pipe, job = make_pipeline(cfg, tmp_path, llm)
    pipe.tailor()
    row, = pipe.db.jobs()
    assert row["status"] == "tailored"
    assert "<candidate_profile>" not in llm.of("TailorResult")[0]["prompt"]


def test_no_linkedin_and_no_writeup_skips_the_profiler(cfg, tmp_path, fake_llm):
    pipe, job = make_pipeline({**cfg, "linkedin_pdf": "", "personal_writeup": ""}, tmp_path, fake_llm)
    pipe.tailor()
    assert not fake_llm.of("CandidateProfile")
    assert pipe.db.jobs()[0]["status"] == "tailored"
