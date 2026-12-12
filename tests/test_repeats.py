"""The same role posted for several cities (or under several links) stops showing once you've applied to one."""
from datetime import date

from sidequest.db import DB, role_key
from sidequest.models import Job


def job(db, n, company, title, status, location="Remote"):
    j = Job(url=f"https://boards.greenhouse.io/x/jobs/{n}", title=title, company=company, location=location,
            posted_at=date.today().isoformat(), source="greenhouse", ats="greenhouse", description="d")
    db.add_job(j)
    db.update(j.id, status=status)
    return j.id


def status(db, jid):
    return db.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()[0]


def test_role_key_ignores_case_punctuation_and_company_suffixes():
    assert role_key("Chime Financial, Inc", "Principal PM — Credit") == role_key("chime financial", "principal pm credit")
    assert role_key("Capital One", "PM") != role_key("Capital Group", "PM")


def test_other_listings_of_an_applied_role_are_skipped(tmp_path):
    db = DB(tmp_path / "t.db")
    applied = job(db, 1, "Oscar Health", "Group Product Manager, Lucie Platform", "applied", "San Francisco")
    boston = job(db, 2, "Oscar Health", "Group Product Manager, Lucie Platform", "tailored", "Boston")
    la = job(db, 3, "Oscar Health Inc.", "Group Product Manager - Lucie Platform", "eligible", "Los Angeles")
    other_role = job(db, 4, "Oscar Health", "Senior Product Manager, Claims", "tailored")
    other_co = job(db, 5, "Acme", "Group Product Manager, Lucie Platform", "tailored")
    moved = {r["id"] for r in db.skip_repeats_of_applied()}
    assert moved == {boston, la}
    assert [status(db, j) for j in (applied, boston, la, other_role, other_co)] == \
        ["applied", "skipped", "skipped", "tailored", "tailored"]
    assert db.skip_repeats_of_applied() == []  # nothing left to move
