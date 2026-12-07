"""Build the Amazon Team (AH) EOD workbook - READ ONLY, LOCAL ONLY.

    python automation/build_ah_workbook.py --work-date 2026-12-07

What it does
------------
Reads two files that were captured read-only and writes one local .xlsx plus
three .csv files into 03_Data/. It opens no database connection, holds no
credential, and has no Google write path: there is no `update`, `append_row`,
`create` or `clear` call anywhere in this file, and `--live` is not an option.
Publishing these tabs to Google is a separate, separately authorised step.

Inputs (both in 03_Data/, both git-ignored)
    ah_register_snapshot_<stamp>.json   the AH 'EOD Register' tab, read-only
    evidence_pack_<date>.json           the database-sourced facts, read-only

The three tabs carry exactly the columns the requirement names, in that order.
Columns that have no authorised source are written `NOT VERIFIED` with the
reason in the matching `(dx)` diagnostic column - never zero, never a guess.
Diagnostic columns are appended AFTER the required ones and are prefixed `(dx)`
so a reader can tell a fact we observed from a field the requirement asked for.

No PASS, FAIL, score or rank is issued anywhere: no management-approved AH
verification or scoring rule exists, so the verdict columns stay NOT VERIFIED.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "03_Data"

NV = "NOT VERIFIED"
URL_RE = re.compile(r"https?://[^\s,;)]+")

#: The register's own column order, verified on the live tab 2026-12-07.
SHEET_COLS = [
    "Date", "Person", "Task ID", "Task type", "Task", "Accounts / Warehouses",
    "ASINs / IDs", "Remarks / Links", "Hours", "Other fields", "Status",
    "Added at", "Last saved", "Saved by", "person_id",
]

TAB1 = "TAB 01 - DAILY TASK DETAILS"
TAB2 = "TAB 02 - CENTRAL TASK QUEUE"
TAB3 = "TAB 03 - EOD VALIDATION"

TAB1_COLS = [
    "Work Date", "Employee Name", "Employee ID", "Amazon Account / Marketplace",
    "Dashboard Task ID", "Task Category", "Task Description",
    "ASIN / Product Reference", "Assigned Date", "Due Date / Deadline",
    "Dashboard Completion Status", "Completion Timestamp",
    "Remarks / Work Description", "Evidence / Proof Link", "Data Source",
    "Last Synced At", "Verification Status",
]
TAB1_DX = [
    "(dx) Row Key", "(dx) Staff ID", "(dx) Added At (entry time, not completion)",
    "(dx) Hours Claimed", "(dx) Evidence Link Count", "(dx) Saved By",
    "(dx) Saved By Is The Employee",
    "(dx) Task ID Reused From An Earlier Date (NOT carry-over evidence)",
    "(dx) Source Row", "(dx) In DB Mirror",
]

TAB2_COLS = [
    "Task ID", "BP Ref", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields / Missing Fields", "Objective",
    "Business Value / Expected Benefit", "Task Source",
]

TAB3_COLS = [
    "Work Date", "Employee", "Employee ID", "Amazon Account / Marketplace",
    "Assigned Tasks", "Carried-Over Tasks", "Claimed Completed",
    "Verified Completed", "Pending / In Progress", "Blocked",
    "EOD Submitted - YES / NO / NOT VERIFIED", "EOD Submitted At",
    "Submission Deadline", "On-Time / Late / NOT VERIFIED",
    "EOD Work Description", "ASIN / Task References", "Evidence Submitted",
    "Evidence Verified", "Dashboard vs Task Reconciliation",
    "Missing Information", "Validation Result - PASS / FAIL / REVIEW / NOT VERIFIED",
    "Reviewer Notes", "Last Validated At",
]
TAB3_DX = [
    "(dx) Staff ID", "(dx) Register Rows",
    "(dx) Task IDs Reused From Earlier Dates (NOT carry-over)",
    "(dx) Max Added At (time only)", "(dx) All Added At At Or Before Deadline",
    "(dx) Mirror Rows", "(dx) Approved Leave On This Date",
    "(dx) Day Closed At Capture Time",
]


# ---------------------------------------------------------------- loading


def newest(pattern: str) -> Path:
    hits = sorted(DATA.glob(pattern))
    if not hits:
        raise SystemExit(f"BLOCKED: no file matching 03_Data/{pattern}")
    return hits[-1]


def load_register(path: Path) -> list[dict]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    rows = raw["values"]["Amazon Team"]
    header = rows[0]
    if header != SHEET_COLS:
        raise SystemExit(
            "BLOCKED: the register's columns are not the verified set.\n"
            f"  expected: {SHEET_COLS}\n  found:    {header}\n"
            "Re-map before building; a shifted column would mis-report "
            "every row."
        )
    out = []
    for i, r in enumerate(rows[1:], start=2):
        rec = dict(zip(header, r))
        rec["_source_row"] = i
        out.append(rec)
    return out


def links(text: str) -> list[str]:
    return URL_RE.findall(text or "")


def prose(text: str) -> str:
    """The remark with its URLs taken out, so description and link differ."""
    return URL_RE.sub("", text or "").strip(" \n\t,;")


# ---------------------------------------------------------------- tab 01


def build_tab1(reg: list[dict], ev: dict, work_dates: list[str]) -> list[list]:
    by_staff = {m["sheet_person_id"]: m for m in ev["roster"]["members"]}
    mirror_dates = set(ev["mirror_daily"]) - {"_what_this_is", "source",
                                              "_2026_12_07_note"}
    mirror_has = {d for d in mirror_dates if ev["mirror_daily"].get(d)}

    seen_before: dict[tuple[str, str], str] = {}
    for r in sorted(reg, key=lambda x: (x["Date"], x["Person"], x["Task ID"])):
        key = (r["person_id"], r["Task ID"])
        seen_before.setdefault(key, r["Date"])

    rows: list[list] = []
    for r in reg:
        if r["Date"] not in work_dates:
            continue
        member = by_staff.get(r["person_id"], {})
        url = links(r["Remarks / Links"]) + links(r["Other fields"])
        remark = " | ".join(x for x in (prose(r["Remarks / Links"]),
                                        prose(r["Other fields"])) if x)
        # The register's Task ID is a per-person, per-day, per-category
        # counter, so the SAME id legitimately denotes DIFFERENT work on a
        # later day (staff 27's AH001 is "Account Health Check" on 2026-12-04
        # and again on 2026-12-07 - a daily routine, not one carried task).
        # This column therefore reports id reuse and nothing more. It is NOT
        # carry-over evidence and must not be read as any.
        first_seen = seen_before.get((r["person_id"], r["Task ID"]))
        recurrence = ("FIRST USE OF THIS ID BY THIS PERSON"
                      if first_seen == r["Date"]
                      else f"ID ALSO USED ON {first_seen} AND POSSIBLY AFTER")
        in_mirror = ("YES" if r["Date"] in mirror_has
                     else "NO - loader has not read this date yet")
        saved_by_is_employee = (
            "YES" if (r["Saved by"] or "").lower()
            == (member.get("email") or "\0").lower()
            else f"NO - saved by {r['Saved by'] or 'nobody recorded'}")

        rows.append([
            r["Date"],
            r["Person"],
            member.get("employee_id", NV),
            r["Accounts / Warehouses"] or f"{NV} - blank in the register",
            r["Task ID"],
            r["Task type"] or NV,
            r["Task"] or NV,
            r["ASINs / IDs"] or "",
            f"{NV} - no assignment source for AH",
            f"{NV} - no per-task deadline source for AH",
            r["Status"] or f"{NV} - blank in the register",
            f"{NV} - the register stores no completion time",
            remark,
            " ".join(url),
            "AH 'EOD Register' sheet, tab 'Amazon Team' (live read-only)",
            r["Last saved"] or NV,
            f"{NV} - no approved AH verification rule exists",
            # diagnostics
            f"{r['Date']}|{r['person_id']}|{r['Task ID']}|row{r['_source_row']}",
            member.get("staff_id", NV),
            r["Added at"] or "",
            r["Hours"] or "",
            len(url),
            r["Saved by"] or "",
            saved_by_is_employee,
            recurrence,
            r["_source_row"],
            in_mirror,
        ])
    return rows


# ---------------------------------------------------------------- tab 02


def build_tab2(ev: dict) -> list[list]:
    """The queue template. Zero task rows: nothing may be published yet."""
    note = [
        "", "", "", "", "",
        "TEMPLATE ONLY - NO TASK MAY BE ENTERED OR PUBLISHED FROM THIS TAB "
        "YET. Four gates are shut: (1) no Task ID namespace is approved for "
        "AH - 'TMP-AH-' is PROPOSED in config/ah_pilot.json and "
        "collector.task_id_namespace refuses a PROPOSED state; (2) no "
        "publisher is authorised - no entry exists in "
        "~/.eod_secrets/ah_publishers.json and an identity is not an "
        "authorisation; (3) AH is not registered in "
        "collector.publish_profile, so no source_ref prefix or owner_bot "
        "exists for it; (4) no production-write authorisation has been "
        "given. Rows are entered by the authorised AH Team Lead only, and "
        "only after all four are open.",
        "", "", "", "", "", "", "", "", "", "", "",
    ]
    return [note]


# ---------------------------------------------------------------- tab 03


def build_tab3(reg: list[dict], ev: dict, work_dates: list[str],
               captured_at: str) -> list[list]:
    members = ev["roster"]["members"]
    deadline = ev["eod_deadline"]["value"]
    deadline_cell = (f"{deadline} Asia/Colombo (company EOD, "
                     f"staging_ai.engine_config.eod_deadline_sl, MD-064)")

    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in reg:
        grouped[(r["Date"], r["person_id"])].append(r)

    first_seen: dict[tuple[str, str], str] = {}
    for r in sorted(reg, key=lambda x: (x["Date"], x["person_id"], x["Task ID"])):
        first_seen.setdefault((r["person_id"], r["Task ID"]), r["Date"])

    vocab = ev["status_vocabulary"]
    offset = vocab["utc_offset"]
    done_set = set(vocab["done"])
    prog_set = set(vocab["in_progress"])
    block_set = set(vocab["blocked"])

    cap = datetime.fromisoformat(captured_at)
    rows: list[list] = []
    for date in work_dates:
        day_closed = (datetime.fromisoformat(f"{date}T{deadline}:00{offset}")
                      <= cap)
        leave_block = (ev["leave_on_work_date"] if date == ev["work_date"]
                       else ev.get("leave_on_comparison_date", {}))
        leave_by_staff = {str(e["staff_id"]): e
                          for e in leave_block.get("entries", [])}
        mirror = ev["mirror_daily"].get(date) or {}

        for m in members:
            sid = str(m["staff_id"])
            mine = grouped.get((date, m["sheet_person_id"]), [])
            done = sum(1 for r in mine
                       if r["Status"].strip().lower() in done_set)
            inprog = sum(1 for r in mine
                         if r["Status"].strip().lower() in prog_set)
            blocked = sum(1 for r in mine
                          if r["Status"].strip().lower() in block_set)
            no_status = sum(1 for r in mine if not r["Status"].strip())
            with_link = sum(1 for r in mine
                            if links(r["Remarks / Links"])
                            or links(r["Other fields"]))
            accounts = sorted({a.strip() for r in mine
                               for a in (r["Accounts / Warehouses"] or "").split(",")
                               if a.strip()})
            added = sorted(r["Added at"] for r in mine if r["Added at"].strip())
            recurring = sorted({r["Task ID"] for r in mine
                                if first_seen.get((m["sheet_person_id"],
                                                   r["Task ID"])) != date})
            leave = leave_by_staff.get(sid)
            mirror_rows = mirror.get(sid, {}).get("tasks") if mirror else None

            if mine:
                submitted = "YES"
                submitted_at = max(r["Last saved"] for r in mine) or NV
            elif leave and leave.get("leave_amount") == "1.0":
                submitted = f"{NV} - no register row; approved full-day leave"
                submitted_at = ""
            elif not day_closed:
                submitted = f"{NV} - no register row yet; the {deadline} deadline has not passed"
                submitted_at = ""
            else:
                submitted = "NO"
                submitted_at = ""

            missing = []
            if not accounts:
                missing.append("Amazon Account / Marketplace")
            if not any(r["ASINs / IDs"].strip() for r in mine) and mine:
                missing.append("ASIN / Product Reference on every row")
            if mine and with_link == 0:
                missing.append("Evidence / Proof Link on every row")
            if no_status:
                missing.append(f"Status blank on {no_status} row(s)")
            missing.append("Assigned Date, Due Date, Completion Timestamp "
                           "(no source exists for AH)")

            recon = (f"SHEET {len(mine)} row(s) / MIRROR "
                     f"{mirror_rows if mirror_rows is not None else 0} row(s)")
            if mirror_rows is None and mine:
                recon += " - MIRROR BEHIND: the loader has not read this date"
            elif mirror_rows is not None and mirror_rows != len(mine):
                recon += " - COUNTS DIFFER, investigate before use"
            elif mirror_rows is not None:
                recon += " - counts agree"

            notes = []
            if leave:
                notes.append(f"approved {leave['leave_type']} leave "
                             f"{leave['leave_amount']} day ({leave['status']})")
            if mine and any((r["Saved by"] or "").lower()
                            != (m.get("email") or "\0").lower() for r in mine):
                notes.append("at least one row was saved by a different "
                             "Google account than this employee's")
            if not day_closed:
                notes.append("read before the deadline; not a final reading")

            rows.append([
                date,
                m["sheet_person"],
                m.get("employee_id", NV),
                ", ".join(accounts) or f"{NV} - blank in the register",
                f"{NV} - no assignment source for AH",
                f"{NV} - no assignment source, and the register's Task ID is a "
                f"daily counter, so id reuse is not carry-over evidence",
                done,
                f"{NV} - no approved AH verification rule exists",
                inprog,
                blocked,
                submitted,
                submitted_at,
                deadline_cell,
                f"{NV} - the register keeps only the latest save, so the "
                f"original filing time is unrecoverable",
                " | ".join(r["Task"] for r in mine)[:900],
                " ".join(sorted({r["Task ID"] for r in mine}))
                + (" || ASINs: " + " ".join(r["ASINs / IDs"] for r in mine
                                            if r["ASINs / IDs"].strip())
                   if any(r["ASINs / IDs"].strip() for r in mine) else ""),
                with_link,
                f"{NV} - no link was opened by this pilot",
                recon,
                "; ".join(missing),
                f"{NV} - no management-approved AH PASS/FAIL rule exists",
                "; ".join(notes),
                captured_at,
                # diagnostics
                m["staff_id"],
                len(mine),
                " ".join(recurring),
                added[-1] if added else "",
                ("YES" if added and max(added) <= deadline
                 else ("NO" if added else "")),
                mirror_rows if mirror_rows is not None else 0,
                ("YES - " + leave["leave_type"] + " " + leave["leave_amount"]
                 if leave else "none on record"),
                "YES" if day_closed else "NO",
            ])
    return rows


# ---------------------------------------------------------------- output


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def write_xlsx(path: Path, tabs: list[tuple[str, list[str], list[list]]]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    book = Workbook()
    book.remove(book.active)
    head_fill = PatternFill("solid", fgColor="1F3864")
    dx_fill = PatternFill("solid", fgColor="7F7F7F")
    head_font = Font(color="FFFFFF", bold=True)

    for title, header, rows in tabs:
        ws = book.create_sheet(title[:31])
        ws.append(header)
        for c, name in enumerate(header, start=1):
            cell = ws.cell(row=1, column=c)
            cell.fill = dx_fill if name.startswith("(dx)") else head_fill
            cell.font = head_font
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        for c in range(1, len(header) + 1):
            ws.column_dimensions[ws.cell(row=1, column=c).column_letter].width = 26
    book.save(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work-date", default="2026-12-07")
    ap.add_argument("--also-date", default="2026-12-04",
                    help="a second, fully-synced date, so the tabs show a "
                         "closed day as well as the open one")
    args = ap.parse_args(argv)

    reg_path = newest("ah_register_snapshot_*.json")
    ev_path = newest("evidence_pack_*.json")
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    reg = load_register(reg_path)
    captured_at = ev["captured_at"]
    dates = [args.work_date] + ([args.also_date] if args.also_date else [])

    t1 = build_tab1(reg, ev, dates)
    t2 = build_tab2(ev)
    t3 = build_tab3(reg, ev, dates, captured_at)

    write_csv(DATA / "tab01_daily_task_details.csv", TAB1_COLS + TAB1_DX, t1)
    write_csv(DATA / "tab02_central_task_queue.csv", TAB2_COLS, t2)
    write_csv(DATA / "tab03_eod_validation.csv", TAB3_COLS + TAB3_DX, t3)
    xlsx = DATA / f"AH_EOD_Workbook_{args.work_date}.xlsx"
    write_xlsx(xlsx, [
        (TAB1, TAB1_COLS + TAB1_DX, t1),
        (TAB2, TAB2_COLS, t2),
        (TAB3, TAB3_COLS + TAB3_DX, t3),
    ])

    print(f"register snapshot : {reg_path.name} ({len(reg)} rows)")
    print(f"evidence pack     : {ev_path.name} (captured {captured_at})")
    print(f"dates built       : {', '.join(dates)}")
    print(f"{TAB1}: {len(t1)} rows")
    print(f"{TAB2}: template only, 0 task rows")
    print(f"{TAB3}: {len(t3)} rows")
    print(f"workbook          : {xlsx}")
    print("nothing was written to Google, to any database, or to any "
          "employee's sheet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
