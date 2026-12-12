"""Excel reference sheet of every job worth considering, its links, and whether you've applied.

Rebuilt after every run and after each apply decision. Your own edits to the "Status" and "Notes"
columns are kept: marking a row "Applied" in Excel also marks it applied in the tracker database.
"""
from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

log = logging.getLogger(__name__)

COLUMNS = [  # header, width
    ("Status", 16), ("Applied On", 12), ("Date Posted", 12), ("Company", 18), ("Role", 46), ("Location", 26),
    ("Match %", 9), ("Sponsorship", 16), ("How to Apply", 16), ("Job Posting", 12), ("Tailored Resume", 16),
    ("Notes", 40), ("Job ID", 18),
]
STATUSES = ["Not applied", "Applied", "Skipped", "Interviewing", "Offer", "Rejected"]
STATUS_FROM_DB = {"applied": "Applied", "skipped": "Skipped"}
FILLS = {"Applied": "E2F0D9", "Interviewing": "FFF2CC", "Offer": "C6E0B4", "Rejected": "F4CCCC", "Skipped": "EDEDED"}
LINK = Font(color="0563C1", underline="single")


def _read_user_edits(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    try:
        ws = load_workbook(path).active
    except Exception as e:
        log.warning("couldn't read existing tracker (%s); your notes in it won't be carried over", e)
        return {}
    header = [c.value for c in ws[1]]
    if "Job ID" not in header:
        return {}
    idx = {h: i for i, h in enumerate(header)}
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        jid = row[idx["Job ID"]]
        if jid:
            out[jid] = {"status": row[idx["Status"]], "notes": row[idx["Notes"]], "applied_on": row[idx["Applied On"]]}
    return out


def write_tracker(db, path: Path, cutoff_title_filter) -> Path:
    edits = _read_user_edits(path)

    # Status changes made in Excel flow back into the database.
    for jid, e in edits.items():
        st = (e.get("status") or "").strip()
        if st in ("Applied", "Interviewing", "Offer", "Rejected"):
            row = db.conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if row and row["status"] != "applied":
                db.update(jid, status="applied", applied_at=str(e.get("applied_on") or date.today().isoformat())[:10])

    rows = [r for r in db.jobs("status IN ('eligible','tailored','applied','skipped')", order="posted_at DESC")
            if cutoff_title_filter(r["title"]) or r["status"] == "applied" or r["source"] == "pasted"]

    wb = Workbook()
    ws = wb.active
    ws.title = "Jobs"
    ws.append([h for h, _ in COLUMNS])
    for i, (_, w) in enumerate(COLUMNS, 1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
        c.alignment = Alignment(vertical="center")

    for r in rows:
        e = edits.get(r["id"], {})
        status = e.get("status") or STATUS_FROM_DB.get(r["status"], "Not applied")
        if r["status"] == "applied" and status in ("Not applied", "Skipped"):
            status = "Applied"
        applied_on = e.get("applied_on") or (r["applied_at"] if "applied_at" in r.keys() else None) or ""
        match = r["match_after"] if r["match_after"] is not None else r["match_before"]
        how = "Agent fills form" if not r["manual_reason"] else "Apply yourself"
        ws.append([status, applied_on, r["posted_at"], r["company"], r["title"], r["location"],
                   round(match) if match is not None else None, (r["sponsorship"] or "").replace("_", " "),
                   how, "Open posting", "Open resume" if r["resume_path"] else "Not tailored yet",
                   e.get("notes") or (r["manual_reason"] or ""), r["id"]])
        n = ws.max_row
        posting = r["url"] or r["apply_url"]
        if posting:
            ws.cell(n, 10).hyperlink = posting
            ws.cell(n, 10).font = LINK
        if r["resume_path"]:
            ws.cell(n, 11).hyperlink = Path(r["resume_path"]).resolve().as_uri()
            ws.cell(n, 11).font = LINK
        if status in FILLS:
            for c in ws[n][:9]:
                c.fill = PatternFill("solid", fgColor=FILLS[status])

    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"A2:A{max(ws.max_row, 2) + 500}")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{ws.cell(1, len(COLUMNS)).column_letter}{ws.max_row}"
    ws.column_dimensions[ws.cell(1, len(COLUMNS)).column_letter].hidden = True  # Job ID: used to keep your edits

    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        wb.save(path)
    except PermissionError:
        alt = path.with_name(path.stem + " (new).xlsx")
        wb.save(alt)
        log.warning("tracker is open in Excel; saved the update as %s instead", alt)
        return alt
    return path
