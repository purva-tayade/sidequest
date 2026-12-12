"""Apply agent (human-in-the-loop).

Opens each auto-apply-eligible job (Greenhouse / Lever / Ashby) in Google Chrome, fills the standard
fields, uploads the tailored resume, then STOPS and asks you in the terminal. Nothing is submitted until
you type "s". Screening questions (work authorization, sponsorship, salary, EEO) are left for you.

Never presses Enter inside a form (that can submit it): dropdowns are chosen by clicking an option.

Greenhouse forms are often embedded in an iframe on the company's career site, so the agent opens the
Greenhouse form URL directly and, in general, looks for the form in every frame on the page.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date

log = logging.getLogger(__name__)

# key -> (css selectors, label regexes)
FIELDS = {
    "first_name": (["#first_name", "input[name='first_name']", "input[autocomplete='given-name']"],
                   [r"^\s*first\s*name", r"given name"]),
    "last_name": (["#last_name", "input[name='last_name']", "input[autocomplete='family-name']"],
                  [r"^\s*last\s*name", r"family name|surname"]),
    "full_name": (["#_systemfield_name", "input[name='name']"], [r"^\s*(full|legal)?\s*name\s*\*?\s*$"]),
    "email": (["#email", "#_systemfield_email", "input[name='email']", "input[type='email']"], [r"e-?mail"]),
    "phone": (["#phone", "input[name='phone']", "input[type='tel']"], [r"phone"]),
    "location": (["#candidate-location", "#location-input", "input[name='location']"],
                 [r"^\s*(current\s*)?location", r"location \(city\)"]),
    "company": (["#company-name-0", "input[name='org']"], [r"current company|current employer"]),
    "title": (["#title-0"], []),
    "start_year": (["#start-date-year-0"], []),
    "linkedin": (["input[name='urls[LinkedIn]']"], [r"linkedin"]),
    "github": (["input[name='urls[GitHub]']"], [r"github"]),
    "website": (["input[name='urls[Portfolio]']"], [r"website|portfolio"]),
}
AUTOCOMPLETE = {"location"}  # needs a suggestion picked from a dropdown
SUBMIT_TEXT = re.compile(r"^\s*(submit( your)?( application)?|send application)\s*$", re.I)
CONFIRM_TEXT = re.compile(r"thank you|application (has been |was )?(submitted|received)|we('ve| have) received", re.I)


def form_url(job) -> str:
    """Greenhouse: go straight to the embeddable form (skips company career-site wrappers)."""
    url = job["apply_url"] or job["url"]
    m = re.search(r"greenhouse\.io/([A-Za-z0-9_-]+)/jobs/(\d+)", url)
    if job["ats"] == "greenhouse" and m:
        return f"https://job-boards.greenhouse.io/embed/job_app?for={m.group(1)}&token={m.group(2)}"
    return url


def find_form_frame(page, timeout_ms: int = 20000):
    """The frame holding the application form: the one with a file input and the most fields."""
    waited = 0
    while waited <= timeout_ms:
        best, best_n = None, 0
        for fr in page.frames:
            if "captcha" in fr.url:
                continue
            try:
                if not fr.locator("input[type='file']").count():
                    continue
                n = fr.locator("input:visible, textarea:visible").count()
                if n > best_n:
                    best, best_n = fr, n
            except Exception:
                continue
        if best is not None and best_n >= 3:
            return best
        page.wait_for_timeout(1000)
        waited += 1000
    return None


def _visible_empty(loc):
    try:
        return loc.count() and loc.first.is_visible() and not loc.first.input_value()
    except Exception:
        return False


def _fill(frame, key, selectors, label_patterns, value) -> bool:
    if not value:
        return False
    targets = [frame.locator(s) for s in selectors] + [frame.get_by_label(re.compile(p, re.I)) for p in label_patterns]
    for loc in targets:
        if not _visible_empty(loc):
            continue
        try:
            el = loc.first
            if key in AUTOCOMPLETE:
                # type the city only, then click the first suggestion (never press Enter)
                _choose_option(frame, el, value.split(",")[0].strip())
            else:
                el.fill(value)
            return True
        except Exception:
            continue
    return False


def _choose_option(frame, el, typed: str, want: str | None = None) -> bool:
    """Open a searchable dropdown, type, and click the matching suggestion."""
    el.click()
    if typed:
        el.press_sequentially(typed, delay=50)
    frame.page.wait_for_timeout(2000)
    for opts in (frame.get_by_role("option"), frame.locator(".dropdown-location")):  # standard, Lever
        n = opts.count()
        for i in range(n):
            try:
                if want is None or want.lower() in opts.nth(i).inner_text().lower():
                    opts.nth(i).click()
                    frame.page.wait_for_timeout(400)
                    return True
            except Exception:
                continue
    return False


def _upload_resume(frame, path: str) -> bool:
    """Attach the resume, then confirm the page shows the file name (retry if the page wasn't ready)."""
    from pathlib import Path
    shown = Path(path).name[:30]
    for attempt in range(4):
        for sel in ("#resume", "#_systemfield_resume", "#resume-upload-input", "input[type='file'][name='resume']",
                    "input[type='file'][id*='resume' i]", "input[type='file']"):
            loc = frame.locator(sel)
            try:
                if loc.count():
                    loc.first.set_input_files(path)
                    break
            except Exception:
                continue
        frame.page.wait_for_timeout(2500)
        try:
            if frame.get_by_text(shown, exact=False).count():
                return True
        except Exception:
            pass
        frame.page.wait_for_timeout(1500 * (attempt + 1))  # page still loading: wait longer, try again
    return False


def _pick_country(frame, country: str) -> bool:
    """Greenhouse's Country field is a searchable dropdown."""
    loc = frame.locator("#country")
    if not country or not _visible_empty(loc):
        return False
    try:
        return _choose_option(frame, loc.first, country, want=country)
    except Exception:
        return False


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def _pick_start_month(frame, month) -> bool:
    loc = frame.locator("#start-date-month-0")
    if not month or not _visible_empty(loc):
        return False
    try:
        name = MONTHS[int(month) - 1] if str(month).isdigit() else str(month)
        return _choose_option(frame, loc.first, "", want=name)
    except Exception:
        return False


def fill_application(page, job, profile: dict, resume_path: str) -> list[str]:
    page.goto(form_url(job), wait_until="domcontentloaded", timeout=60000)
    frame = find_form_frame(page, timeout_ms=12000)
    if frame is None:  # posting page first: click its Apply button, then look again
        for role in ("button", "link"):
            loc = page.get_by_role(role, name=re.compile(r"^\s*apply( for this job| now)?\s*$", re.I))
            try:
                if loc.count():
                    loc.first.click()
                    break
            except Exception:
                pass
        frame = find_form_frame(page, timeout_ms=12000)
    if frame is None:
        raise RuntimeError("couldn't find the application form on this page")
    try:
        page.wait_for_load_state("networkidle", timeout=15000)  # let the form's scripts finish loading
    except Exception:
        pass
    try:
        frame.locator("input[type='file']").first.scroll_into_view_if_needed()
    except Exception:
        pass

    first, _, last = (profile.get("name") or "").partition(" ")
    values = {
        "first_name": profile.get("first_name") or first, "last_name": profile.get("last_name") or last,
        "full_name": profile.get("name"), "email": profile.get("email"), "phone": profile.get("phone"),
        "location": profile.get("location"), "company": profile.get("current_company"),
        "title": profile.get("current_title"), "start_year": str(profile.get("current_start_year") or ""),
        "linkedin": profile.get("linkedin"), "github": profile.get("github"), "website": profile.get("website"),
    }
    filled = []
    if _upload_resume(frame, resume_path):
        filled.append("resume")
        page.wait_for_timeout(3000)  # some forms parse the resume and autofill fields
    has_split_name = frame.locator("#first_name, input[name='first_name']").count() > 0
    for key, (sels, labels) in FIELDS.items():
        if key == "full_name" and has_split_name:
            continue
        if key in ("first_name", "last_name") and not has_split_name:
            continue
        if _fill(frame, key, sels, labels, values.get(key)):
            filled.append(key)
    if _pick_country(frame, profile.get("country", "United States")):
        filled.append("country")
    if _pick_start_month(frame, profile.get("current_start_month")):
        filled.append("start month")
    try:
        frame.page.keyboard.press("Escape")  # close any dropdown left open
    except Exception:
        pass
    if profile.get("current_title"):
        box = frame.locator("#current-role-0_1")
        try:
            if box.count() and not box.first.is_checked():
                box.first.check()
                filled.append("current role")
        except Exception:
            pass
    return filled


def _launch(p):
    try:
        return p.chromium.launch(channel="chrome", headless=False)  # your installed Google Chrome
    except Exception:
        return p.chromium.launch(headless=False)  # fallback: Playwright's bundled browser


def run_apply_session(db, cfg: dict, jobs: list, on_change=None) -> None:
    from playwright.sync_api import sync_playwright

    profile = cfg["profile"]
    with sync_playwright() as p:
        browser = context = page = None

        def ensure_page():
            """(Re)open the agent's Chrome window if it was closed."""
            nonlocal browser, context, page
            try:
                if page is not None and not page.is_closed() and browser.is_connected():
                    return page
            except Exception:
                pass
            try:
                if browser is not None and browser.is_connected():
                    context = browser.new_context(viewport={"width": 1280, "height": 900})
                else:
                    browser = _launch(p)
                    context = browser.new_context(viewport={"width": 1280, "height": 900})
                page = context.new_page()
            except Exception:
                browser = _launch(p)
                context = browser.new_context(viewport={"width": 1280, "height": 900})
                page = context.new_page()
            return page

        for i, job in enumerate(jobs, 1):
            print(f"\n[{i}/{len(jobs)}] {job['title']} @ {job['company']}  ({job['location']})")
            print(f"    posted {job['posted_at']} | match {job['match_after']}% | sponsorship: {job['sponsorship']}")
            print(f"    resume: {job['resume_path']}")
            print(f"    opening the application form in Chrome: {form_url(job)}")
            print("    filling it in (takes about 15-30 seconds)...", flush=True)
            try:
                page = ensure_page()
                page.bring_to_front()
                filled = fill_application(page, job, profile, job["resume_path"])
                page.bring_to_front()
                print(f"    auto-filled: {', '.join(filled) or 'nothing (fill manually)'}")
            except Exception as e:
                print(f"    could not fill the form ({e}). Fill it manually in the browser.")
            print("    Check every field, answer the remaining questions (sponsorship: Yes), and solve any captcha.")
            print("    (Don't close the agent's Chrome window; if you do, it reopens on the next job.)")
            while True:
                choice = input("    [s] submit now  [d] I submitted it myself  [k] skip  [q] quit > ").strip().lower()
                if choice == "s":
                    if page.is_closed():
                        print("    the form's window was closed, so there's nothing to submit. Press k to move on.")
                        continue
                    if _click_submit(page):
                        page.wait_for_timeout(5000)
                        body = " ".join(_safe_text(f) for f in page.frames)
                        if CONFIRM_TEXT.search(body):
                            print("    submitted; confirmation detected")
                        else:
                            print("    no confirmation seen. The form may have errors or a captcha: check the browser.")
                            if input("    mark as applied anyway? [y/N] ").strip().lower() != "y":
                                continue
                        _mark(db, job, "applied", on_change)
                        break
                    print("    couldn't find the submit button; click it yourself, then press d")
                elif choice == "d":
                    _mark(db, job, "applied", on_change); break
                elif choice == "k":
                    _mark(db, job, "skipped", on_change); break
                elif choice == "q":
                    _close(browser); return
        _close(browser)


def _close(browser):
    try:
        if browser is not None:
            browser.close()
    except Exception:
        pass


def _mark(db, job, status, on_change):
    fields = {"status": status}
    if status == "applied":
        fields["applied_at"] = date.today().isoformat()
    db.update(job["id"], **fields)
    if on_change:
        on_change()


def _safe_text(frame) -> str:
    try:
        return frame.locator("body").inner_text(timeout=2000)[:20000]
    except Exception:
        return ""


def _click_submit(page) -> bool:
    for fr in page.frames:
        if "captcha" in fr.url:
            continue
        for role in ("button", "link"):
            try:
                loc = fr.get_by_role(role, name=SUBMIT_TEXT)
                if loc.count():
                    loc.last.click()
                    return True
            except Exception:
                continue
        try:
            loc = fr.locator("button[type='submit'], input[type='submit']")
            if loc.count() and loc.last.is_visible():
                loc.last.click()
                return True
        except Exception:
            continue
    return False


def fill_and_watch(job, profile: dict, on_open=None, timeout_s: int = 45 * 60, poll_s: float = 3.0) -> str:
    """For a request from the website: open the form in a visible Chrome window, fill it, then wait.
    Never submits: you review the form and click Submit yourself.

    Returns "applied" when a confirmation page appears after you submit, "closed" when you close the window,
    or "timeout" (the window is closed for you after timeout_s).
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = _launch(p)
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        try:
            filled = fill_application(page, job, profile, job["resume_path"])
        except Exception as e:  # leave the window open: you can still fill it in by hand
            log.warning("could not fill the form: %s", e)
            filled = []
        try:
            page.bring_to_front()
        except Exception:
            pass
        if on_open:
            on_open(filled)
        # "Thank you for your interest..." can be on the form itself, so a confirmation only counts if it
        # wasn't there before, or the form (its resume upload) is gone.
        baseline = _confirmed(context)
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            try:
                if not browser.is_connected() or all(pg.is_closed() for pg in context.pages):
                    return "closed"
                if _confirmed(context) and (not baseline or not _form_present(context)):
                    time.sleep(4)  # let you see the confirmation
                    _close(browser)
                    return "applied"
            except Exception:  # the window was closed mid-check
                if not browser.is_connected():
                    return "closed"
            time.sleep(poll_s)
        _close(browser)
        return "timeout"


def _live_frames(context):
    for pg in context.pages:
        if pg.is_closed():
            continue
        for fr in pg.frames:
            if "captcha" not in fr.url:
                yield fr


def _confirmed(context) -> bool:
    try:
        return any(CONFIRM_TEXT.search(_safe_text(fr)) for fr in _live_frames(context))
    except Exception:
        return False


def _form_present(context) -> bool:
    try:
        return any(fr.locator("input[type='file']").count() for fr in _live_frames(context))
    except Exception:
        return True
