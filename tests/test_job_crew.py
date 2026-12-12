"""`sidequest crew` end to end, offline: research and profile in parallel, then a truthful tailored resume."""
import docx

from conftest import FIX, JOB_URL, FakeLLM
from sidequest import sourcing
from sidequest.db import DB
from sidequest.job_crew import CrewInputs, run_crew


def docx_text(path) -> str:
    d = docx.Document(str(path))
    return "\n".join(p.text for p in d.paragraphs)


def run(cfg, tmp_path, llm, db=None, **inputs):
    return run_crew(cfg, CrewInputs(job_posting_url=JOB_URL, **inputs), llm, tmp_path / "data", tmp_path / "out", db=db)


def test_writes_a_truthful_tailored_resume(cfg, tmp_path, fake_llm, fake_web):
    res = run(cfg, tmp_path, fake_llm)
    text = docx_text(res["path"])
    assert res["path"].suffix == ".docx" and res["path"].parent == tmp_path / "out" / "resumes"
    assert "SQL" in text and "A/B testing" in text
    assert "Amplitude" in text  # backed only by the LinkedIn export
    assert "Kubernetes" not in text  # the first draft tried it; the check sent it back
    assert "Kubernetes" in res["omitted"]
    assert (res["title"], res["company"]) == ("Product Manager, Growth", "Lumen Tide")
    assert res["sponsorship"].startswith("sponsors")


def test_research_and_profile_run_together_then_strategy_gets_both(cfg, tmp_path, fake_llm, fake_web):
    run(cfg, tmp_path, fake_llm)
    research, = fake_llm.of("JobPosting")
    profile, = fake_llm.of("CandidateProfile")
    first_draft = fake_llm.of("TailorResult")[0]
    assert profile["start"] < research["end"] and research["start"] < profile["end"]  # overlapped
    assert first_draft["start"] >= max(research["end"], profile["end"])
    assert "Lumen Tide" in first_draft["prompt"]  # research result passed on
    assert "<candidate_profile>" in first_draft["prompt"] and "Growth PM" in first_draft["prompt"]  # profile passed on


def test_write_up_steers_but_is_never_evidence(cfg, tmp_path, fake_llm, fake_web):
    # The write-up says "learn Kubernetes"; that must not make Kubernetes a supported keyword.
    run(cfg, tmp_path, fake_llm)
    first_draft = fake_llm.of("TailorResult")[0]["prompt"]
    has, no = first_draft.split("Keywords the candidate has NO evidence for")
    assert "Kubernetes" not in has.split("Candidate's additional skills")[0].split("Keywords the candidate HAS")[1]
    assert "Kubernetes" in no.split("\n")[1]


def test_without_linkedin_its_skills_are_not_claimed(cfg, tmp_path, fake_llm, fake_web):
    cfg = {**cfg, "linkedin_pdf": ""}
    res = run(cfg, tmp_path, fake_llm)
    assert "Amplitude" not in docx_text(res["path"])


def test_job_page_is_fetched_once(cfg, tmp_path, fake_llm, fake_web):
    run(cfg, tmp_path, fake_llm)
    sourcing.fetch_job_text(JOB_URL)  # asking again in the same run is served from the cache
    assert fake_web == {JOB_URL: 1}


def test_profile_is_cached_between_runs(cfg, tmp_path, fake_web):
    first, second = FakeLLM(delay=0), FakeLLM(delay=0)
    run(cfg, tmp_path, first)
    sourcing.PAGES.clear()
    run(cfg, tmp_path, second)
    assert len(first.of("CandidateProfile")) == 1 and not second.of("CandidateProfile")


def test_job_is_added_to_the_tracker_db(cfg, tmp_path, fake_llm, fake_web):
    db = DB(tmp_path / "data" / "t.db")
    res = run(cfg, tmp_path, fake_llm, db=db)
    row, = db.jobs()
    assert (row["source"], row["status"], row["resume_path"]) == ("pasted", "tailored", str(res["path"]))
    assert row["sponsorship"] == "sponsors"


def test_inputs_override_config(cfg, tmp_path, fake_llm, fake_web):
    run(cfg, tmp_path, fake_llm, personal_writeup="I love pricing work.")
    assert "I love pricing work." in fake_llm.of("CandidateProfile")[0]["prompt"]
