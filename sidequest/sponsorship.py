"""Visa sponsorship verifier.

Two layers:
1. The job description itself (fast, deterministic): explicit "we sponsor" / "no sponsorship" language.
2. The employer's sponsorship history (Claude + web search, cached 30 days per company/country):
   US H-1B LCA filings (DOL disclosure data, h1bdata.info, myvisajobs), UK licensed-sponsor register, etc.
A job-description statement always beats company history.
"""
from __future__ import annotations

import logging
import re

from .llm import LLM, WEB_FETCH, WEB_SEARCH
from .models import SponsorshipVerdict

log = logging.getLogger(__name__)

NEGATIVE = [
    r"(?:not|unable to|cannot|can't|won't|will not|do not|does not|don't|doesn't|are not able to|is not able to)"
    r"\s+(?:currently\s+)?(?:be\s+)?(?:able\s+to\s+)?(?:offer|provide|sponsor|support|consider)[^.\n]{0,60}"
    r"(?:visa|sponsorship|h-?1b|work authori[sz]ation|immigration)",
    r"no\s+(?:visa\s+|immigration\s+)?sponsorship",
    r"not\s+(?:be\s+)?eligible\s+for\s+(?:visa\s+|immigration\s+|employer\s+)?sponsorship",
    r"sponsorship\s+(?:is\s+)?(?:not\s+(?:available|offered|provided)|unavailable)",
    r"without\s+(?:the\s+need\s+for\s+)?(?:current\s+or\s+future\s+|now\s+or\s+in\s+the\s+future\s+)?(?:employer\s+|visa\s+)?sponsorship",
    r"(?:u\.?s\.?|united states)\s+citizens?(?:hip)?\s+(?:is\s+|are\s+)?(?:required|only)",
    r"(?:must|required to)\s+(?:be\s+)?(?:hold|have|obtain|possess)?\s*(?:an?\s+)?(?:active\s+)?(?:security|secret|ts/sci)\s+clearance",
    r"green\s+card\s+holders?\s+only",
]
POSITIVE = [
    r"(?:visa|h-?1b|immigration)\s+sponsorship\s+(?:is\s+)?(?:available|provided|offered|supported)",
    r"(?<![A-Za-z])(?<!not )(?<!n't )(?:will|can|able to|happy to|do)\s+sponsor",
    r"sponsorship\s+(?:is\s+)?(?:available|offered|provided)",
    r"h-?1b\s+transfers?\s+(?:are\s+|is\s+)?(?:welcome|accepted|considered|supported|available)",
    r"open\s+to\s+(?:visa\s+)?sponsorship",
]
NEG_RE = [re.compile(p, re.I) for p in NEGATIVE]
POS_RE = [re.compile(p, re.I) for p in POSITIVE]
HEDGE_RE = re.compile(r"with\s+or\s+without\s+sponsorship", re.I)


def scan_description(text: str) -> tuple[str, str] | None:
    """Returns (verdict, quoted evidence) when the posting says something explicit."""
    if not text:
        return None
    # Negative statements win: a posting that says both is treated as not sponsoring.
    for rx in NEG_RE:
        m = rx.search(text)
        if m and not HEDGE_RE.search(text[max(0, m.start() - 40): m.end() + 40]):
            return "does_not_sponsor", _quote(text, m)
    for rx in POS_RE:
        if m := rx.search(text):
            return "sponsors", _quote(text, m)
    return None


def _quote(text: str, m: re.Match) -> str:
    return "…" + text[max(0, m.start() - 80): m.end() + 80].replace("\n", " ").strip() + "…"


SYSTEM = """You verify whether an employer sponsors work visas, using web research. Be factual and cite sources.
- For US roles: check H-1B LCA / petition history (DOL disclosure data, h1bdata.info, myvisajobs.com, h1bgrader.com, USCIS H-1B Employer Data Hub). Recent filings (last 2-3 years) for similar roles mean "sponsors".
- For UK roles: check the Home Office register of licensed sponsors. For Canada, EU, Australia and others, use the equivalent employer sponsorship evidence.
- If the company has explicit public statements about sponsorship, those win.
- Answer "unknown" when evidence is thin or ambiguous. Never guess."""


def company_verdict(llm: LLM, company: str, country: str, title: str, effort: str,
                    candidate_status: str = "") -> SponsorshipVerdict:
    prompt = (f"Employer: {company}\nCountry of the role: {country or 'unknown (infer from the company HQ)'}\n"
              f"Role: {title}\nCandidate's status: {candidate_status or 'needs a work visa'}\n"
              f"Does this employer sponsor work visas for roles like this in that country? For a candidate already "
              f"on an H-1B, an employer with recent H-1B LCA/petition filings counts as sponsoring (a transfer is a "
              f"new petition by the new employer).")
    return llm.structured(SYSTEM, prompt, SponsorshipVerdict, tools=[WEB_SEARCH, WEB_FETCH], effort=effort,
                          stage="sponsorship")


US_STATE_NAMES = ["alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware",
    "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada",
    "new hampshire", "new jersey", "new mexico", "new york", "north carolina", "north dakota", "ohio", "oklahoma",
    "oregon", "pennsylvania", "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont",
    "virginia", "washington", "west virginia", "wisconsin", "wyoming"]
US_CITIES = ["san francisco", "new york", "nyc", "seattle", "boston", "chicago", "los angeles", "austin", "denver",
    "atlanta", "miami", "dallas", "houston", "san jose", "san diego", "palo alto", "mountain view", "menlo park",
    "sunnyvale", "redwood city", "san mateo", "oakland", "bellevue", "portland", "philadelphia", "pittsburgh",
    "minneapolis", "st. paul", "saint paul", "detroit", "phoenix", "salt lake city", "raleigh", "durham", "charlotte",
    "nashville", "washington dc", "washington, d.c.", "arlington", "baltimore", "columbus", "cincinnati",
    "indianapolis", "kansas city", "st. louis", "madison", "boulder", "brooklyn", "jersey city", "cambridge, ma",
    "irvine", "santa monica", "santa clara", "plano", "tampa", "orlando", "richmond", "omaha", "des moines"]


def guess_country(location: str) -> str:
    """Best-effort country from a free-text location. Returns "" when the location doesn't say."""
    loc = (location or "").lower()
    us_states = r"\b(al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|in|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|dc)\b"
    others = {
        "United Kingdom": ["united kingdom", "uk", "london", "england", "scotland", "manchester", "edinburgh"],
        "Canada": ["canada", "toronto", "vancouver", "montreal", "ontario", "bc", "british columbia", "calgary"],
        "Germany": ["germany", "berlin", "munich", "hamburg"], "Ireland": ["ireland", "dublin"],
        "France": ["france", "paris"], "Spain": ["spain", "barcelona", "madrid"],
        "Netherlands": ["netherlands", "amsterdam"], "India": ["india", "bangalore", "bengaluru", "hyderabad", "gurugram"],
        "Singapore": ["singapore"], "Australia": ["australia", "sydney", "melbourne"], "China": ["china", "beijing", "shanghai"],
        "Japan": ["japan", "tokyo"], "Brazil": ["brazil", "sao paulo"], "Mexico": ["mexico"], "Colombia": ["colombia", "bogota"],
        "Poland": ["poland", "warsaw"], "Israel": ["israel", "tel aviv"],
    }
    if re.search(r"united states|\busa?\b|u\.s\.|remote\s*[-(]?\s*us\b|puerto rico|\bpr\s+\d{5}", loc):
        return "United States"
    for name, keys in others.items():
        if any(re.search(rf"\b{re.escape(k)}\b", loc.replace("new mexico", "")) for k in keys):
            return name
    if re.search(us_states, loc) or any(re.search(rf"\b{re.escape(k)}\b", loc) for k in US_STATE_NAMES + US_CITIES):
        return "United States"
    return ""


def countries_of(location: str) -> set[str]:
    """Every country a location string names (some postings list several, separated by ; or |)."""
    parts = [p for p in re.split(r"[;|/]|\bor\b", location or "") if p.strip()] or [""]
    return {c for c in (guess_country(p) for p in parts) if c}


def in_countries(location: str, description: str, allowed: list[str]) -> bool:
    """True if the job can be done from one of the allowed countries. An empty list allows everything.

    When the location doesn't name a country (e.g. "Remote", "Hybrid"), the job description decides.
    """
    if not allowed:
        return True
    want = {a.lower() for a in allowed}
    found = countries_of(location)
    if found:
        return any(c.lower() in want for c in found)
    if "united states" in want:
        d = description or ""
        return bool(re.search(r"united states|\bu\.s\.|\busa\b|\bUS\b", d)
                    or any(re.search(rf"\b{re.escape(k)}\b", d, re.I) for k in US_STATE_NAMES)
                    or re.search(r"\b[A-Z][a-z]+, (A[LKZR]|C[AOT]|DE|FL|GA|HI|I[ADLN]|K[SY]|LA|M[ADEINOST]|N[CDEHJMVY]|O[HKR]|PA|RI|S[CD]|T[NX]|UT|V[AT]|W[AIVY]|DC)\b", d))
    return any(a in (description or "").lower() for a in want)
