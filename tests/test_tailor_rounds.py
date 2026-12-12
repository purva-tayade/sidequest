"""Tailoring rounds: sentence-like keywords are dropped, and each missing keyword gets exactly one retry."""
import pytest

from conftest import FIX, KEYWORDS, LONG_KEYWORD, FakeLLM, base_resume
from sidequest import tailor
from sidequest.models import JDKeywords

BASE_TEXT = (FIX / "resume.md").read_text()
LINKEDIN = (FIX / "linkedin.txt").read_text()


def run(llm, rounds=3):
    return tailor.tailor_resume(llm, base_resume(), BASE_TEXT, [], "Product Manager, Growth", "Lumen Tide",
                                "SQL, A/B testing, Kubernetes, Amplitude", KEYWORDS, rounds=rounds,
                                linkedin_text=LINKEDIN)


def test_clean_keywords_drops_sentences_and_years():
    kept = [k.term for k in tailor.clean_keywords(
        KEYWORDS + [KEYWORDS[0].model_copy(update={"term": "5+ years of experience"})])]
    assert kept == ["SQL", "A/B testing", "Kubernetes", "Amplitude"]


def test_extracted_keywords_are_cleaned():
    class Researcher:
        def structured(self, *a, **k):
            return JDKeywords(keywords=KEYWORDS)
    assert LONG_KEYWORD not in [k.term for k in tailor.extract_keywords(Researcher(), "PM", "text").keywords]


def test_sentence_keyword_never_reaches_the_tailoring_prompt():
    llm = FakeLLM(delay=0)
    run(llm)
    assert all(LONG_KEYWORD not in c["prompt"] for c in llm.of("TailorResult"))


def test_missing_keyword_gets_one_retry_then_stops():
    # Round 1 misses Amplitude (and adds Kubernetes); round 2 still misses it -> stop, no round 3.
    llm = FakeLLM(delay=0, stubborn=True)
    result, _ = run(llm)
    assert len(llm.of("TailorResult")) == 2
    assert "Kubernetes" not in tailor.resume_text(result.resume)


def test_stops_as_soon_as_a_draft_is_clean_and_complete():
    llm = FakeLLM(delay=0)
    result, _ = run(llm)
    assert len(llm.of("TailorResult")) == 2  # round 1 had Kubernetes; round 2 is clean with Amplitude
    assert "Amplitude" in tailor.resume_text(result.resume)


def test_unsupported_keyword_keeps_being_sent_back():
    class AlwaysKubernetes(FakeLLM):
        def structured(self, system, prompt, schema, **kw):
            return super().structured(system, prompt.replace("previous draft had problems", ""), schema, **kw)
    llm = AlwaysKubernetes(delay=0)
    with pytest.raises(RuntimeError, match="unsupported"):
        run(llm)
    assert len(llm.of("TailorResult")) == 3  # violations always get every round; nothing untrue is saved
