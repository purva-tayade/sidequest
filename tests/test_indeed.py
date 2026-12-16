from datetime import date, timedelta

import pytest

from sidequest import sourcing

TODAY = date.today()
CUTOFF = TODAY - timedelta(days=13)
CFG = {"search": {"titles": ["Product Manager"], "exclude_title_keywords": ["Intern"]}, "sources": {"indeed": {"pages": 2}}}


def card(**kw):
    c = {"job_key": "abc123", "title": "Senior Product Manager", "employer": {"name": "Zillow"},
         "location": {"formatted": "Seattle, WA 98101"}, "posted_at": f"{TODAY.isoformat()}T06:00:00Z",
         "source_url": "https://www.indeed.com/viewjob?jk=abc123",
         "apply_url": "https://boards.greenhouse.io/zillow/jobs/123", "snippet": "Own the roadmap."}
    c.update(kw)
    return c


class Resp:
    def __init__(self, body):
        self.body = body

    def raise_for_status(self):
        pass

    def json(self):
        return self.body


def page(jobs, cursor=None, error=None):
    result = {"error": error} if error else {"data": {"jobs": jobs, "next_cursor": cursor}}
    return Resp({"success": True, "data": {"alexandria": [result]}})


def test_card_becomes_a_job_with_its_ats_detected():
    j = sourcing.indeed_card_to_job(card(), CUTOFF)
    assert (j.title, j.company, j.location, j.source, j.ats) == ("Senior Product Manager", "Zillow", "Seattle, WA 98101", "indeed", "greenhouse")
    assert j.posted_at == TODAY.isoformat() and j.date_verified
    assert j.extra["indeed_snippet"] == "Own the roadmap."


def test_old_expired_undated_and_nameless_cards_are_dropped():
    old = (CUTOFF - timedelta(days=1)).isoformat()
    for bad in (card(posted_at=old, listed_at=None), card(expired=True), card(posted_at=None), card(employer={})):
        assert sourcing.indeed_card_to_job(bad, CUTOFF) is None


def test_remote_cards_say_so():
    j = sourcing.indeed_card_to_job(card(location={}, workplace="remote"), CUTOFF)
    assert j.location == "Remote"


def test_search_pages_through_results_and_sends_the_right_options():
    sent = []
    pages = [page([card()], cursor="next"), page([card(job_key="def", source_url="https://www.indeed.com/viewjob?jk=def")])]

    def post(url, **kw):
        sent.append(kw["json"]["alexandria"])
        return pages[len(sent) - 1]

    jobs = sourcing.indeed_search("Product Manager", CFG, CUTOFF, key="k", post=post)
    assert len(jobs) == 2
    first = sent[0]
    assert (first["provider"], first["capability"]) == ("indeed-com", "jobs/search")
    assert first["options"]["title"] == "Product Manager" and first["options"]["posted_within_days"] == 14
    assert first["options"]["exclude_title"] == ["Intern"]
    assert sent[1]["options"]["cursor"] == "next"


def test_no_key_means_no_search(monkeypatch):
    monkeypatch.delenv("FIRECRAWL_API_KEY", raising=False)
    assert sourcing.indeed_search("Product Manager", CFG, CUTOFF, post=lambda *a, **k: pytest.fail("called")) == []


def test_provider_errors_are_raised():
    with pytest.raises(RuntimeError, match="credits"):
        sourcing.indeed_search("Product Manager", CFG, CUTOFF, key="k", post=lambda *a, **k: page([], error="out of credits"))


def test_source_stage_adds_indeed_jobs_and_prefers_ats_copies(cfg, tmp_path, monkeypatch, fake_web):
    from sidequest.models import Job
    from sidequest.orchestrator import Pipeline

    cfg["sources"] = {"web_search": False}
    cfg["search"]["countries"] = ["United States"]
    monkeypatch.setenv("FIRECRAWL_API_KEY", "k")
    indeed = [
        sourcing.indeed_card_to_job(card(), CUTOFF),  # also on Zillow's Greenhouse board
        sourcing.indeed_card_to_job(card(job_key="x2", source_url="https://www.indeed.com/viewjob?jk=x2", title="Product Manager",
                                         employer={"name": "Afresh"}, location={"formatted": "New York, NY"},
                                         apply_url="https://www.indeed.com/applystart?jk=x2"), CUTOFF),
    ]
    countries = []
    monkeypatch.setattr(sourcing, "indeed_search", lambda t, c, cut, country: countries.append(country) or indeed)
    boards = []

    def fetch_board(ats, slug, *a):
        boards.append((ats, slug))
        return [Job(url="https://boards.greenhouse.io/zillow/jobs/123", title="Senior Product Manager", company="Zillow",
                    location="Seattle, WA", posted_at=TODAY.isoformat(), source="greenhouse", ats="greenhouse",
                    description="full text")]
    monkeypatch.setattr(sourcing, "fetch_board", fetch_board)
    monkeypatch.setattr(sourcing, "fetch_page_text", lambda url: "")  # Indeed pages give nothing: fall back to the snippet

    pipe = Pipeline(cfg, tmp_path)
    pipe.source()
    jobs = {j["company"]: j for j in pipe.db.jobs()}
    assert countries == ["US"] and boards == [("greenhouse", "zillow")]
    assert jobs["Zillow"]["source"] == "greenhouse"  # the API copy wins over Indeed's
    assert jobs["Afresh"]["source"] == "indeed" and "Own the roadmap." in jobs["Afresh"]["description"]
    assert Job(url=jobs["Afresh"]["url"], title="", company="", location="", posted_at="", source="indeed",
               apply_url=jobs["Afresh"]["apply_url"]).manual_reason() == "Indeed prohibits automated applications"
