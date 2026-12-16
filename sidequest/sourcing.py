"""Sourcing agents.

- ATS fetchers: pull whole job boards from the public Greenhouse / Lever / Ashby APIs
  (exact publish dates, full descriptions, apply links the apply agent can fill).
- Web search agent: Claude searches the open web (LinkedIn, Indeed, company sites, any ATS)
  for recent postings. Any ATS board it finds is then fetched through the API for exact data.
- Indeed: Indeed's search through Firecrawl's API (needs FIRECRAWL_API_KEY). Fast and cheap; any
  Greenhouse/Lever/Ashby board behind a posting is then fetched through its API too.
"""
from __future__ import annotations

import html
import logging
import os
import re
import threading
from datetime import date, datetime, timezone

import requests

from .llm import LLM, WEB_FETCH, WEB_SEARCH, UsageLimitError
from .models import FoundPosting, FoundPostings, Job

log = logging.getLogger(__name__)
HTTP = requests.Session()
HTTP.headers["User-Agent"] = "sidequest-job-search/0.1"

ATS_PATTERNS = [
    ("greenhouse", re.compile(r"greenhouse\.io/embed/job_app\?for=([A-Za-z0-9_-]+)", re.I)),
    ("greenhouse", re.compile(r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/([A-Za-z0-9_-]+)", re.I)),
    ("lever", re.compile(r"jobs\.(?:eu\.)?lever\.co/([A-Za-z0-9_.-]+)", re.I)),
    ("ashby", re.compile(r"jobs\.ashbyhq\.com/([A-Za-z0-9_.%-]+)", re.I)),
]
SKIP_SLUGS = {"embed", "jobs", "api"}


def detect_ats(url: str) -> tuple[str, str] | None:
    for ats, pat in ATS_PATTERNS:
        m = pat.search(url or "")
        if m and m.group(1).lower() not in SKIP_SLUGS:
            return ats, m.group(1)
    return None


def html_to_text(s: str) -> str:
    s = html.unescape(html.unescape(s or ""))
    s = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", s, flags=re.I)
    s = re.sub(r"<li[^>]*>", "\n- ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


STOP = {"of", "and", "the", "a", "an", "for", "to", "in", "&", "-", "/"}


def title_matches(title: str, targets: list[str], exclude: list[str]) -> bool:
    t = title.lower()
    if any(x.lower() in t for x in exclude):
        return False
    norm = " " + " ".join(re.findall(r"[a-z0-9+#]+", t)) + " "
    for target in targets:
        phrase = " ".join(re.findall(r"[a-z0-9+#]+", target.lower()))
        if phrase and f" {phrase} " in norm:  # "Senior Product Manager, Data" yes; "Product Policy Manager" no
            return True
    return False


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).date().isoformat()


def fetch_board(ats: str, slug: str, cutoff: date, targets: list[str], exclude: list[str]) -> list[Job]:
    """All matching jobs on one company's board posted on/after cutoff."""
    try:
        if ats == "greenhouse":
            data = HTTP.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", timeout=30).json()
            company = slug
            try:
                company = HTTP.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}", timeout=15).json().get("name") or slug
            except Exception:
                pass
            out = []
            for j in data.get("jobs", []):
                published = j.get("first_published") or j.get("updated_at")
                if not published or not title_matches(j["title"], targets, exclude):
                    continue
                posted = datetime.fromisoformat(published)
                if posted.date() < cutoff:
                    continue
                out.append(Job(
                    url=j["absolute_url"], title=j["title"], company=company,
                    location=(j.get("location") or {}).get("name", ""), posted_at=_iso(posted),
                    source="greenhouse", ats="greenhouse", description=html_to_text(j.get("content", "")),
                    apply_url=f"https://job-boards.greenhouse.io/{slug}/jobs/{j['id']}",
                    date_verified=bool(j.get("first_published")),
                ))
            return out

        if ats == "lever":
            data = HTTP.get(f"https://api.lever.co/v0/postings/{slug}?mode=json", timeout=30).json()
            out = []
            for j in data if isinstance(data, list) else []:
                if not title_matches(j["text"], targets, exclude):
                    continue
                posted = datetime.fromtimestamp(j["createdAt"] / 1000, tz=timezone.utc)
                if posted.date() < cutoff:
                    continue
                lists = "\n".join(f"{l.get('text','')}\n{html_to_text(l.get('content',''))}" for l in j.get("lists", []))
                desc = "\n\n".join(x for x in [j.get("descriptionPlain", ""), lists, j.get("additionalPlain", "")] if x)
                out.append(Job(
                    url=j["hostedUrl"], title=j["text"], company=slug,
                    location=(j.get("categories") or {}).get("location", "") or "", posted_at=_iso(posted),
                    source="lever", ats="lever", description=desc,
                    apply_url=j.get("applyUrl") or j["hostedUrl"] + "/apply",
                ))
            return out

        if ats == "ashby":
            data = HTTP.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=30).json()
            out = []
            for j in data.get("jobs", []):
                if not j.get("isListed", True) or not title_matches(j["title"], targets, exclude):
                    continue
                posted = datetime.fromisoformat(j["publishedAt"].replace("Z", "+00:00"))
                if posted.date() < cutoff:
                    continue
                loc = j.get("location", "") + (" (Remote)" if j.get("isRemote") else "")
                out.append(Job(
                    url=j["jobUrl"], title=j["title"], company=slug, location=loc, posted_at=_iso(posted),
                    source="ashby", ats="ashby",
                    description=j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", "")),
                    apply_url=j.get("applyUrl") or j["jobUrl"] + "/application",
                ))
            return out
    except Exception as e:  # one broken board shouldn't stop the run
        log.warning("board %s/%s failed: %s", ats, slug, e)
    return []


WEB_SYSTEM = """You are a job-sourcing agent. You search the web for real, currently open job postings and report them accurately.
Rules:
- Only report postings you actually found via search or fetch. Never invent a URL, company, or date.
- Report the posting date as an absolute ISO date (YYYY-MM-DD). Convert relative dates like "3 days ago" using today's date. If you cannot find a date, fetch the page; if still unknown, leave the posting out.
- Leave out postings older than the cutoff date, closed postings, and aggregator spam.
- Prefer the employer's own application link (Greenhouse, Lever, Ashby, Workday, company careers page) as apply_url when you can see it; otherwise null.
- If the posting says anything about visa sponsorship, quote it in sponsorship_mention; otherwise null."""


def web_search_agent(llm: LLM, title: str, cfg: dict, today: date, cutoff: date) -> list[FoundPosting]:
    s = cfg["search"]
    prompt = f"""Today is {today.isoformat()}. Find job postings for: "{title}".
Posted on or after: {cutoff.isoformat()} (i.e. less than {s['max_age_days']} days old).
Locations: {", ".join(s.get("locations") or ["anywhere"])}.  Seniority: {s.get("seniority") or "any"}.
Extra keywords to favor: {", ".join(s.get("keywords") or []) or "none"}.
Exclude titles containing: {", ".join(s.get("exclude_title_keywords") or []) or "nothing"}.
Company size: any. The candidate needs employer visa sponsorship, so favor employers known to sponsor and skip postings that say they do not sponsor.

Search broadly: LinkedIn Jobs, Indeed, Glassdoor, Wellfound, company career pages, and ATS boards (site:boards.greenhouse.io, site:job-boards.greenhouse.io, site:jobs.lever.co, site:jobs.ashbyhq.com, myworkdayjobs.com).
Return up to {s.get("web_results_per_title", 25)} distinct postings."""
    try:
        res = llm.structured(WEB_SYSTEM, prompt, FoundPostings, tools=[WEB_SEARCH, WEB_FETCH],
                             effort=cfg["llm"].get("search_effort", "medium"), stage="search")
        return res.postings
    except UsageLimitError:
        raise
    except Exception as e:
        log.warning("web search for %r failed: %s", title, e)
        return []



FIRECRAWL_SCRAPE = "https://api.firecrawl.dev/v2/scrape"
COUNTRY_CODES = {"united states": "US", "usa": "US", "us": "US", "united kingdom": "GB", "uk": "GB", "canada": "CA",
                 "india": "IN", "germany": "DE", "australia": "AU", "netherlands": "NL", "france": "FR", "ireland": "IE",
                 "singapore": "SG", "spain": "ES", "switzerland": "CH"}


def indeed_search(title: str, cfg: dict, cutoff: date, country: str = "US", key: str | None = None,
                  post=None) -> list[Job]:
    """Indeed postings whose title contains `title`, posted on or after `cutoff`, via Firecrawl (5 credits a page)."""
    key = key or os.environ.get("FIRECRAWL_API_KEY")
    if not key:
        return []
    post = post or HTTP.post
    src = cfg.get("sources", {}).get("indeed") or {}
    exclude = (cfg["search"].get("exclude_title_keywords") or [])[:10]
    days = max(1, min(30, (date.today() - cutoff).days + 1))
    options = {"title": title, "country": country, "posted_within_days": days, "sort": "date",
               "limit": int(src.get("per_page", 100)), "include_attributes": False}
    if exclude:
        options["exclude_title"] = exclude
    if src.get("remote_only"):
        options["remote"] = True
    jobs: list[Job] = []
    for _ in range(int(src.get("pages", 1))):
        r = post(FIRECRAWL_SCRAPE, timeout=120, headers={"Authorization": f"Bearer {key}"},
                 json={"alexandria": {"provider": "indeed-com", "capability": "jobs/search", "options": options}})
        r.raise_for_status()
        result = ((r.json().get("data") or {}).get("alexandria") or [{}])[0]
        if result.get("error"):
            raise RuntimeError(f"Indeed search failed: {result['error']}")
        data = result.get("data") or {}
        for c in data.get("jobs") or []:
            job = indeed_card_to_job(c, cutoff)
            if job:
                jobs.append(job)
        if not data.get("next_cursor"):
            break
        options["cursor"] = data["next_cursor"]
    return jobs


def indeed_card_to_job(c: dict, cutoff: date) -> Job | None:
    when = (c.get("posted_at") or c.get("listed_at") or "")[:10]
    try:
        posted = date.fromisoformat(when)
    except ValueError:
        return None
    if posted < cutoff or posted > date.today() or c.get("expired"):
        return None
    url = c.get("source_url") or (f"https://www.indeed.com/viewjob?jk={c['job_key']}" if c.get("job_key") else "")
    company = (c.get("employer") or {}).get("name") or c.get("source_name") or ""
    if not (url and c.get("title") and company):
        return None
    loc = c.get("location") or {}
    location = loc.get("formatted") or ", ".join(x for x in (loc.get("city"), loc.get("state")) if x) or ""
    if c.get("workplace") == "remote" and "remote" not in location.lower():
        location = f"{location} (Remote)".strip() if location else "Remote"
    apply_url = c.get("apply_url") or url
    hit = detect_ats(apply_url)
    return Job(url=url, title=c["title"], company=company, location=location, posted_at=posted.isoformat(),
               source="indeed", ats=hit[0] if hit else None, apply_url=apply_url, date_verified=True,
               description="", extra={"indeed_snippet": c.get("snippet") or "", "reposted": c.get("reposted")})


def posting_to_job(p: FoundPosting, cutoff: date) -> Job | None:
    try:
        posted = date.fromisoformat(p.posted_date[:10])
    except ValueError:
        return None
    if posted < cutoff or posted > date.today():
        return None
    apply_url = p.apply_url or p.url
    hit = detect_ats(apply_url) or detect_ats(p.url)
    return Job(
        url=p.url, title=p.title, company=p.company, location=p.location, posted_at=posted.isoformat(),
        source="web", ats=hit[0] if hit else None, apply_url=apply_url, date_verified=False,
        description="", extra={"date_evidence": p.date_evidence, "sponsorship_mention": p.sponsorship_mention},
    )


class FetchCache:
    """Within one run, each URL is fetched once, even when several agents ask for it at the same time."""

    def __init__(self):
        self._lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._pages: dict[str, str] = {}

    def get(self, url: str, fetch) -> str:
        with self._lock:
            url_lock = self._locks.setdefault(url, threading.Lock())
        with url_lock:
            if url not in self._pages:
                self._pages[url] = fetch(url)
            return self._pages[url]

    def clear(self):
        with self._lock:
            self._locks.clear()
            self._pages.clear()


PAGES = FetchCache()


def fetch_page_text(url: str) -> str:
    """Best-effort plain-text fetch of a posting page (used for non-ATS jobs' descriptions). Cached per run."""
    return PAGES.get(url, _fetch_page_text)


def _fetch_page_text(url: str) -> str:
    try:
        r = HTTP.get(url, timeout=20)
        if r.ok and "text/html" in r.headers.get("content-type", ""):
            body = re.sub(r"(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>", "", r.text)
            return html_to_text(body)[:20000]
    except Exception:
        pass
    return ""


# ---------- one posting, for the `crew` command ----------

JOB_ID_PATTERNS = {
    "greenhouse": re.compile(r"(?:/jobs/|[?&]gh_jid=)(\d+)", re.I),
    "lever": re.compile(r"jobs\.(?:eu\.)?lever\.co/[^/]+/([0-9a-f-]{36})", re.I),
    "ashby": re.compile(r"jobs\.ashbyhq\.com/[^/]+/([0-9a-f-]{36})", re.I),
}


def _fetch_ats_job(url: str) -> str:
    """Full description of one Greenhouse/Lever/Ashby posting through the public API ("" if not one)."""
    hit = detect_ats(url)
    m = hit and JOB_ID_PATTERNS[hit[0]].search(url)
    if not m:
        return ""
    ats, slug, job_id = hit[0], hit[1], m.group(1)
    try:
        if ats == "greenhouse":
            j = HTTP.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}", timeout=30).json()
            loc = (j.get("location") or {}).get("name", "")
            return f"{j['title']}\nLocation: {loc}\n\n{html_to_text(j.get('content', ''))}"
        if ats == "lever":
            j = HTTP.get(f"https://api.lever.co/v0/postings/{slug}/{job_id}?mode=json", timeout=30).json()
            lists = "\n".join(f"{l.get('text','')}\n{html_to_text(l.get('content',''))}" for l in j.get("lists", []))
            loc = (j.get("categories") or {}).get("location", "")
            return "\n\n".join(x for x in [j.get("text", ""), f"Location: {loc}", j.get("descriptionPlain", ""),
                                             lists, j.get("additionalPlain", "")] if x)
        if ats == "ashby":
            data = HTTP.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=30).json()
            for j in data.get("jobs", []):
                if job_id in (j.get("id", ""), j.get("jobUrl", "")) or job_id in j.get("jobUrl", ""):
                    desc = j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", ""))
                    return f"{j['title']}\nLocation: {j.get('location', '')}\n\n{desc}"
    except Exception as e:
        log.warning("%s API read of %s failed (%s); reading the page instead", ats, url, e)
    return ""


def fetch_job_text(url: str) -> str:
    """Text of one job posting: the ATS API when the link is a Greenhouse/Lever/Ashby job, else the page. Cached per run."""
    return PAGES.get("job:" + url, lambda _: _fetch_ats_job(url) or fetch_page_text(url))
