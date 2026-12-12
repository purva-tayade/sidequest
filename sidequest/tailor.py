"""Resume tailoring agent: truthful maximum keyword match.

Loop per job:
  1. Extract the job description's keywords (exact wording + synonyms + importance).
  2. Score the base resume: weighted share of keywords appearing verbatim (what an ATS sees).
  3. Claude rewrites the resume using the job description's exact terms, but only for skills the
     candidate actually has (evidence in the base resume or the declared extra_skills list).
  4. Check: any keyword present in the draft without evidence is flagged and sent back for removal.
     Any supported keyword still missing is sent back to be worked in. Repeat up to N rounds.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from .llm import LLM
from .models import CandidateProfile, EvidenceList, JDKeywords, Keyword, Resume, TailorResult

log = logging.getLogger(__name__)
WEIGHT = {"required": 3.0, "preferred": 2.0, "mentioned": 1.0}


# ---------- reading the base resume ----------

def read_resume_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".docx":
        import docx
        d = docx.Document(str(path))
        parts = [p.text for p in d.paragraphs]
        for t in d.tables:
            parts += [c.text for row in t.rows for c in row.cells]
        return "\n".join(parts)
    return path.read_text()


def load_base_resume(llm: LLM, path: Path | list[Path], cache_dir: Path) -> tuple[Resume, str]:
    """Parse the resume into structure once; cached by file content hash.

    With several files (e.g. a current PM resume and an older analyst resume), they are merged into one
    resume: the FIRST file decides employers, titles and dates; the others add bullets and skills.
    Every file counts as evidence of what you've done, so tailoring can use any of them truthfully.
    """
    paths = path if isinstance(path, list) else [path]
    texts = [read_resume_file(p) for p in paths]
    if len(texts) == 1:
        text = texts[0]
        prompt = f"Convert this resume to structured form. Use empty strings/lists for missing fields.\n\n<resume>\n{text}\n</resume>"
    else:
        text = "\n\n".join(texts)
        parts = "\n\n".join(
            f'<resume version="{i + 1}" file="{p.name}"{" authoritative=\"true\"" if i == 0 else ""}>\n{t}\n</resume>'
            for i, (p, t) in enumerate(zip(paths, texts)))
        prompt = f"""These are versions of the SAME person's resume. Merge them into one structured resume.
- Version 1 is the most recent and authoritative: take the list of employers, job titles, locations and dates from it,
  including roles that only appear there.
- For each employer, include the bullets from every version (merge near-duplicates, keep the more specific wording).
  If a role appears only in an older version, include it with that version's details.
- Skills, certifications and projects: the union of all versions.
- Summary: combine faithfully; don't add claims that aren't in any version.
Use empty strings/lists for missing fields.

{parts}"""
    digest = hashlib.sha1(text.encode()).hexdigest()[:12]
    cache = cache_dir / f"base_resume_{digest}.json"
    if cache.exists():
        return Resume.model_validate_json(cache.read_text()), text
    resume = llm.structured(
        "You convert resumes into structured data. Copy content faithfully; do not add, embellish, or drop anything.",
        prompt, Resume, effort="low", stage="parse_resume",
    )
    cache.write_text(resume.model_dump_json(indent=2))
    return resume, text


# ---------- keywords and scoring ----------

def extract_keywords(llm: LLM, title: str, description: str) -> JDKeywords:
    out = llm.structured(
        "You are an ATS (applicant tracking system) keyword analyst.",
        f"""Extract every keyword an ATS or recruiter would screen for in this job description:
hard skills, tools/technologies, domain knowledge, methodologies, certifications, soft skills, and the job title itself.
- term: the EXACT wording used in the posting (this is what the resume should mirror). {KEYWORD_RULE}
- variants: other spellings/acronyms/synonyms meaning the same thing (e.g. "ML" for "machine learning").
- importance: "required" if listed as required/must-have, "preferred" if nice-to-have, else "mentioned".
Skip generic filler ("team player" only if emphasized). No duplicates.
Do NOT include: years-of-experience requirements ("3 years of experience"), the list of acceptable degree majors /
fields of study, the posting's own job title with level suffixes, or the company's own department names.

Job title: {title}
<job_description>
{description[:30000]}
</job_description>""",
        JDKeywords, effort="low", stage="keywords",
    )
    return JDKeywords(keywords=clean_keywords(out.keywords))


def _contains(text: str, phrase: str) -> bool:
    phrase = phrase.strip()
    if not phrase:
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(phrase)}(?![A-Za-z0-9])", text, re.I) is not None


def has_evidence(kw: Keyword, base_text: str, extra_skills: list[str]) -> bool:
    term = kw.term.lower()
    terms = [kw.term] + [v for v in kw.variants if v.lower() not in term]
    if any(_contains(base_text, t) for t in terms):
        return True
    return any(_contains(s, t) or _contains(t, s) for s in extra_skills for t in terms if len(s) > 1)


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[‐-―]", "-", s)).strip().lower()


def find_evidence(llm: LLM, keywords: list[Keyword], base_text: str) -> dict[str, str]:
    """For keywords with no literal match, ask Claude for a resume excerpt proving the candidate has them.

    A keyword only counts if the quoted excerpt really appears in the resume, so nothing can be invented;
    the quote is also shown to the tailoring step so it rewrites that specific experience.
    """
    if not keywords:
        return {}
    listing = "\n".join(f"- {k.term}" for k in keywords)
    out = llm.structured(
        "You check a resume for evidence of specific skills. You are strict and literal: you never infer a skill "
        "from a loosely related one.",
        f"""For each keyword below, decide whether the resume shows the candidate actually has that skill, experience,
or qualification, even though the exact words differ (e.g. "dashboards" is shown by "launched a three-dashboard
analytics suite"; "requirements gathering" by "wrote requirements (BRDs, user stories)"; "Bachelor's degree" by
"Bachelor of Technology").
Only include a keyword when an excerpt clearly demonstrates it. Being in a related industry is NOT evidence
(working in insurance does not show "claims" experience). Skip it when in doubt.
quote: copy 5-30 words EXACTLY as they appear in the resume (same words and order).

Keywords:
{listing}

<resume>
{base_text}
</resume>""",
        EvidenceList, effort="low", stage="evidence",
    )
    hay = _norm_ws(base_text)
    wanted = {k.term.lower(): k.term for k in keywords}
    found = {}
    for e in out.items:
        q = _norm_ws(e.quote).strip(" .,;:-\"'")
        # The quote must exist in the resume AND share a real word with the keyword: a line about "campaigns"
        # is not evidence of "partnership with marketing and communications".
        if e.term.lower() in wanted and len(q) >= 12 and q in hay and _shares_word(e.term, q):
            found[wanted[e.term.lower()]] = e.quote.strip()
    return found


GENERIC = {"data", "work", "team", "teams", "experience", "skills", "ability", "with", "and", "for", "the", "management",
           "using", "tools", "strong", "business", "across", "into", "from", "that", "this", "your", "their"}


def _shares_word(term: str, quote: str) -> bool:
    stems = lambda s: {w[:5] for w in re.findall(r"[a-z]+", s.lower()) if len(w) >= 4 and w not in GENERIC}
    return bool(stems(term) & stems(quote))


def score(text: str, keywords: list[Keyword]) -> tuple[float, list[str], list[str]]:
    """Weighted % of keywords appearing verbatim (exact JD wording) in text."""
    total = sum(WEIGHT[k.importance] for k in keywords) or 1.0
    matched, missing, got = [], [], 0.0
    for k in keywords:
        if _contains(text, k.term):
            got += WEIGHT[k.importance]
            matched.append(k.term)
        else:
            missing.append(k.term)
    return round(100 * got / total, 1), matched, missing


def resume_text(r: Resume) -> str:
    lines = [r.name, r.email, r.phone, r.location, *r.links, r.summary]
    for g in r.skills:
        lines.append(f"{g.category}: {', '.join(g.items)}")
    for e in r.experience:
        lines += [f"{e.title} {e.company} {e.location} {e.dates}", *e.bullets]
    for p in r.projects:
        lines += [p.name, *(p.bullets)]
    for ed in r.education:
        lines += [f"{ed.degree} {ed.institution} {ed.location} {ed.dates}", *ed.details]
    lines += r.certifications
    return "\n".join(x for x in lines if x)


# ---------- tailoring ----------

TAILOR_SYSTEM = """You are an expert resume writer optimizing a resume for an applicant tracking system (ATS) while staying 100% truthful.

Goal: maximize the number of the job description's keywords that appear VERBATIM in the resume (exact wording, same spelling and casing style), because ATS systems match literal terms.

Hard rules (never break these):
1. Only claim skills, tools, experience, metrics, titles, employers, dates, and degrees that are supported by the candidate's base resume, the quoted lines from their resume or LinkedIn profile, or their declared additional skills. The candidate profile tells you what to emphasize; its "direction" is what they WANT, not evidence of a skill. Never invent numbers, projects, employers, or responsibilities.
2. You MAY: rephrase bullets to use the job's exact terminology for things the candidate did; swap a synonym for the job's term (e.g. "ML" -> "machine learning" if the posting says "machine learning"); reorder bullets and sections to lead with the most relevant work; rewrite the summary to target this role; regroup and reorder the skills section; drop irrelevant content to keep it to roughly one page (two for 8+ years of experience).
3. You MUST NOT: change employers, job titles held, dates, degrees, or institutions; add a keyword the candidate has no evidence for. List such keywords in omitted_keywords instead.
4. The skills section lists concrete skills, tools, methods, and domains only. Put soft or vague terms (e.g. "data fluency", "data rigor", "collaboration") into the summary or a truthful bullet instead, never as standalone skills.
5. Never state a number of years other than what the base resume states. Never paste lists of keywords, majors, or
   fields into a sentence: every sentence must read naturally to a human recruiter. A keyword that can't fit naturally
   goes in the skills section or is left out.
6. Keep bullets concise, achievement-oriented, starting with strong verbs. Plain text only: no tables, columns, or special symbols (ATS-safe)."""


NOT_A_KEYWORD = re.compile(r"\b\d+\+?\s*(years?|yrs)\b|\byears? of experience\b", re.I)
MAX_KEYWORD_WORDS = 5
KEYWORD_RULE = ("term must be a short keyword or phrase (1-5 words) a recruiter would search for, such as a skill, tool, "
                "domain or method. Never a sentence or a description of a duty.")


def clean_keywords(keywords: list[Keyword]) -> list[Keyword]:
    """Drop what isn't a keyword: experience-length requirements ("3 years of experience" would be false on a
    resume) and sentence-like phrases ("launched a model or behavior-centric capability") no resume can mirror."""
    return [k for k in keywords
            if not NOT_A_KEYWORD.search(k.term) and len(k.term.split()) <= MAX_KEYWORD_WORDS]


def tailor_resume(llm: LLM, base: Resume, base_text: str, extra_skills: list[str], job_title: str, company: str,
                  description: str, keywords: list[Keyword], rounds: int = 3, effort: str = "high",
                  profile: CandidateProfile | None = None, linkedin_text: str = ""):
    """Evidence = base resume + LinkedIn export (both records of what the candidate did). The personal
    write-up only reaches this step through profile.direction and is never evidence."""
    evidence_text = base_text + ("\n\n" + linkedin_text if linkedin_text.strip() else "")
    keywords = clean_keywords(keywords)
    literal = [k for k in keywords if has_evidence(k, evidence_text, extra_skills)]
    try:
        quotes = find_evidence(llm, [k for k in keywords if k not in literal], evidence_text)
    except Exception as e:
        log.warning("evidence check failed (%s); using literal matches only", e)
        quotes = {}
    supported = [k for k in keywords if k in literal or k.term in quotes]
    unsupported = [k.term for k in keywords if k not in supported]
    log.info("  evidence: %d keywords match your resume/LinkedIn word-for-word, %d more are backed by a quoted line, "
             "%d you don't have", len(literal), len(quotes), len(unsupported))
    kw_lines = "\n".join(
        f"- {k.term} [{k.importance}] (variants: {', '.join(k.variants) or '-'})"
        + (f' -- backed by your resume/LinkedIn: "{quotes[k.term]}"' if k.term in quotes else "")
        for k in supported)

    profile_block = f"\n<candidate_profile>\n{profile.model_dump_json()}\n</candidate_profile>\n" if profile else ""
    prompt = f"""Tailor this resume for the role below.

Role: {job_title} at {company}

Keywords the candidate HAS evidence for (work in every one, verbatim, where truthful; prioritize required ones):
{kw_lines or '(none)'}

Keywords the candidate has NO evidence for (do NOT add these; list them in omitted_keywords):
{', '.join(unsupported) or '(none)'}

Candidate's additional skills (true, but not on the base resume): {', '.join(extra_skills) or '(none)'}

<base_resume_structured>
{base.model_dump_json()}
</base_resume_structured>
{profile_block}
<job_description>
{description[:20000]}
</job_description>"""

    best: TailorResult | None = None
    best_score = -1.0
    feedback = ""
    asked: set[str] = set()  # supported keywords already sent back once
    for i in range(rounds):
        result = llm.structured(TAILOR_SYSTEM, prompt + feedback, TailorResult, effort=effort, stage="tailor")
        text = resume_text(result.resume)
        s, _, missing = score(text, keywords)
        violations = [k.term for k in keywords if k.term in unsupported and _contains(text, k.term)
                      and not _contains(evidence_text, k.term)]
        still_missing = [k.term for k in supported if k.term in missing]
        achievable, _, _ = score(text, supported) if supported else (0.0, [], [])
        log.info("  round %d: match %.1f%% of all keywords, %.1f%% of keywords you have; unsupported added: %s; "
                 "supported missing: %s", i + 1, s, achievable, violations, still_missing)
        if not violations and s > best_score:
            best, best_score = result, s
        if not violations and not still_missing:
            break
        if not violations and asked.issuperset(still_missing):
            # Each missing keyword gets one retry; a second ask rarely works and costs a full rewrite.
            log.info("  stopping: %s already had a retry", ", ".join(still_missing))
            break
        asked.update(still_missing)
        feedback = "\n\nYour previous draft had problems. Fix them and return a full revised resume:\n"
        if violations:
            feedback += f"- REMOVE these unsupported keywords (candidate has no evidence): {', '.join(violations)}\n"
        if still_missing:
            feedback += (f"- These supported keywords are still missing verbatim; work each into a truthful bullet, "
                         f"the summary, or the skills section: {', '.join(still_missing)}\n")
        feedback += f"<previous_draft>\n{result.resume.model_dump_json()}\n</previous_draft>"
    if best is None:
        raise RuntimeError("every draft added unsupported keywords; not saving a resume for this job")
    return best, best_score


# ---------- rendering ----------

def save_resume(r: Resume, out_base: Path) -> Path:
    """Write an ATS-friendly single-column .docx. Returns its path."""
    import docx
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    out_base.parent.mkdir(parents=True, exist_ok=True)
    d = docx.Document()
    style = d.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)
    for s in d.sections:
        s.left_margin = s.right_margin = s.top_margin = s.bottom_margin = docx.shared.Inches(0.6)

    def para(text="", bold=False, size=None, align=None, space_after=2):
        p = d.add_paragraph()
        run = p.add_run(text)
        run.bold = bold
        if size:
            run.font.size = Pt(size)
        if align:
            p.alignment = align
        p.paragraph_format.space_after = Pt(space_after)
        return p

    def heading(text):
        para(text.upper(), bold=True, size=11.5, space_after=3)

    def bullet(text):
        p = d.add_paragraph(text, style="List Bullet")
        p.paragraph_format.space_after = Pt(1)

    para(r.name, bold=True, size=16, align=WD_ALIGN_PARAGRAPH.CENTER)
    para(" | ".join(x for x in [r.location, r.phone, r.email, *r.links] if x), align=WD_ALIGN_PARAGRAPH.CENTER, space_after=6)

    if r.summary:
        heading("Summary"); para(r.summary, space_after=6)
    if r.skills:
        heading("Skills")
        for g in r.skills:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(1)
            p.add_run(f"{g.category}: ").bold = True; p.add_run(", ".join(g.items))
    if r.experience:
        heading("Experience")
        for e in r.experience:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(1)
            p.add_run(f"{e.title}, {e.company}").bold = True
            p.add_run(f"  |  {', '.join(x for x in [e.location, e.dates] if x)}")
            for b in e.bullets:
                bullet(b)
    if r.projects:
        heading("Projects")
        for pr in r.projects:
            para(pr.name + (f" ({pr.link})" if pr.link else ""), bold=True, space_after=1)
            for b in pr.bullets:
                bullet(b)
    if r.education:
        heading("Education")
        for ed in r.education:
            p = d.add_paragraph(); p.paragraph_format.space_after = Pt(1)
            p.add_run(f"{ed.degree}, {ed.institution}").bold = True
            p.add_run(f"  |  {', '.join(x for x in [ed.location, ed.dates] if x)}")
            for x in ed.details:
                bullet(x)
    if r.certifications:
        heading("Certifications")
        for c in r.certifications:
            bullet(c)

    docx_path = out_base.with_suffix(".docx")
    d.save(str(docx_path))
    return docx_path


def keywords_to_json(k: JDKeywords) -> str:
    return k.model_dump_json()


def keywords_from_json(s: str) -> list[Keyword]:
    return JDKeywords.model_validate(json.loads(s)).keywords
