"""Build the three AH EOD tabs from the REAL source: Firestore.

Read-only. This script opens no network connection, holds no credential and
writes nothing anywhere but 03_Data/. Its inputs are two local snapshots:

  03_Data/firestore_capture_<stamp>.json  - the Amazon Team EOD Review System's
                                            own store (fs_capture.py)
  03_Data/evidence_pack_<date>.json       - the database facts, each with its
                                            source query
  03_Data/ah_register_snapshot_<stamp>.json  - OPTIONAL. The Google Sheet copy,
                                            used only to show what the sheet
                                            dropped.

Why this exists beside build_ah_workbook.py: that builder reads the Google
Sheet, which is a copy filtered by eod_tasks/settings_app.sheetSkipTypes and so
is NOT a complete record of AH work. See 02_Discovery/PHASE_A2_WEBSITE_FINDINGS.md.

    python automation/build_ah_workbook_firestore.py --work-date 2026-12-07
"""

import argparse
import collections
import glob
import json
import os
import re
from datetime import datetime, timedelta, timezone

NV = "NOT VERIFIED"
URL_RE = re.compile(r"https?://[^\s,;)\]]+")
SL = timezone(timedelta(hours=5, minutes=30))
DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "03_Data")

TAB1_COLS = [
    "Work Date", "Employee Name", "Employee ID",
    "Amazon Account / Marketplace", "Dashboard Task ID", "Task Category",
    "Task Description", "ASIN / Product Reference", "Assigned Date",
    "Due Date / Deadline", "Dashboard Completion Status",
    "Completion Timestamp", "Remarks / Work Description",
    "Evidence / Proof Link", "Data Source", "Last Synced At",
    "Verification Status",
]
TAB1_DX = [
    "(dx) Stable Task id (source, never reaches the sheet)",
    "(dx) Priority (source value, NOT an approved ladder)",
    "(dx) Hours", "(dx) Other fields",
    "(dx) In the Google Sheet?", "(dx) Image proofs",
    "(dx) Server Last Write (Firestore, SL)", "(dx) Line no",
]
# TAB 03 shows six columns and nothing else. The twenty-three it showed
# before are not deleted: every one of them still goes to
# tab03_eod_validation_*.csv as internal evidence, which is what keeps
# "saved EOD activity" tellable apart from "an official submission event"
# after the sheet stops showing the difference.
TAB3_COLS = [
    "Work Date", "Employee", "Employee ID", "Amazon Account / Marketplace",
    "Assigned Tasks", "EOD Submitted",
]
# Everything below is CSV-only. TAB3_SHEET_COLS is what reaches the sheet.
TAB3_EVIDENCE = [
    "Carried-Over Tasks", "Claimed Completed",
    "Verified Completed", "Pending / In Progress", "Blocked",
    "EOD Submitted At",
    "Submission Deadline", "On-Time / Late / NOT VERIFIED",
    "EOD Work Description", "ASIN / Task References", "Evidence Submitted",
    "Evidence Verified", "Dashboard vs Task Reconciliation",
    "Missing Information", "Validation Result - PASS/FAIL/REVIEW/NOT VERIFIED",
    "Reviewer Notes", "Last Validated At",
]
TAB3_DX = [
    "(dx) EOD Submitted - why",
    "(dx) Saver accounts on the rows",
    "(dx) Saver resolved to this employee?",
    "(dx) Leave (from the source itself)",
    "(dx) Carry-over by stable task id (PROPOSED RULE, UNAPPROVED)",
    "(dx) Server Last Write (Firestore, SL)",
    "(dx) Rows the Google Sheet does not have",
    "(dx) Edited after the work date?",
]
# One source of truth for the full CSV row, so a reader never has to
# reassemble the three lists in the right order. Three QA tests indexed
# TAB3_COLS + TAB3_DX and silently went off by seventeen the moment the
# evidence block appeared between them.
TAB3_ALL = TAB3_COLS + TAB3_EVIDENCE + TAB3_DX


def newest(pattern):
    hits = sorted(glob.glob(os.path.join(DATA, pattern)))
    if not hits:
        raise SystemExit(f"BLOCKED: no file matching 03_Data/{pattern}")
    return hits[-1]


def load_inputs(source="firestore"):
    """Load the capture for the requested source mode.

    Both modes produce the same `documents` shape, so everything downstream of
    this function is shared: one set of tab rules, one set of NOT VERIFIED
    reasons. See automation/sheet_pg_source.py for why.
    """
    pattern = ("sheetpg_capture_*.json" if source == "sheet+postgres"
               else "firestore_capture_*.json")
    cap = json.load(open(newest(pattern), encoding="utf-8"))
    ev = json.load(open(newest("evidence_pack_*.json"), encoding="utf-8"))
    try:
        snap = json.load(open(newest("ah_register_snapshot_*.json"),
                              encoding="utf-8"))
    except SystemExit:
        snap = None
    return cap, ev, snap


def type_labels(docs, cap=None):
    """category key -> (code, label), from the app's own settings.

    In sheet+postgres mode the app's settings documents are not available -
    they live in Firestore - so the adapter supplies the map it derived from
    the Register instead.
    """
    if cap is not None and cap.get("_labels"):
        return ({k: tuple(v) for k, v in cap["_labels"].items()},
                set(cap.get("_hours_ids") or []),
                dict(cap.get("_col_names") or {}))
    st = docs.get("settings_task_types", {})
    lbl = {"health": ("AH", "Account Health Related"),
           "mail": ("ML", "Mail Related"),
           "listing": ("LF", "Listing Fine Tuning"),
           "notes": ("NOTE", "Note")}
    for k, v in (st.get("base") or {}).items():
        lbl[k] = (v.get("code", lbl.get(k, ("?", "?"))[0]),
                  v.get("name", lbl.get(k, ("?", "?"))[1]))
    for t in st.get("types", []):
        lbl["c_" + t["id"]] = (t.get("code", "?"), t.get("name", "?"))
    hours = {c["id"] for c in st.get("cols", []) if c.get("type") == "hours"}
    names = {c["id"]: c.get("name", c["id"]) for c in st.get("cols", [])}
    return lbl, hours, names


def skipped_types(docs, cap=None):
    """Task-type names the sheet export drops, from the app's own settings.

    In sheet+postgres mode these rows are not in the Register at all, so the
    set comes from the adapter's record of the filter rather than from
    settings_app. Requirement 12: flagged as intentionally excluded, never
    silently treated as absent work.
    """
    if cap is not None and cap.get("_source", {}).get("excluded_task_types"):
        return set(cap["_source"]["excluded_task_types"])
    return set((docs.get("settings_app", {}) or {}).get("sheetSkipTypes") or [])


def day_rows(docs, date, person, lbl, hours_ids, col_names):
    """Every task row of one person's day document, in the source's own order."""
    doc = docs.get(f"{date}_{person}")
    if not doc:
        return None, []
    out = []
    for cat, arr in doc.items():
        if not (isinstance(arr, list) and arr and isinstance(arr[0], dict)):
            continue
        code, label = lbl.get(cat, (cat, cat))
        for t in arr:
            cf = t.get("cf") or {}
            out.append({
                "cat": cat, "code": code, "label": label,
                "tid": t.get("tid", ""), "sid": t.get("id", ""),
                "name": t.get("name", ""), "account": t.get("account", ""),
                "asins": t.get("asins", ""), "remarks": t.get("remarks", ""),
                "status": t.get("status", ""), "at": t.get("at", ""),
                "priority": t.get("priority", ""),
                "imgs": len(t.get("imgs") or []),
                # WHO saved this row. This is the only field that is
                # evidence an employee FILED an EOD update, as opposed to
                # a task merely existing on their board, so it is carried
                # all the way through to the EOD Submitted decision.
                "saved_by": (t.get("_saved_by") or "").strip().lower(),
                "hours": ", ".join(str(cf[i]) for i in hours_ids if cf.get(i)),
                "other": "; ".join(f"{col_names.get(k, k)}: {v}"
                                   for k, v in cf.items()
                                   if k not in hours_ids and v),
            })
    out.sort(key=lambda r: (r["code"], r["tid"]))
    return doc, out


def load_identity():
    """The canonical saver-email -> staff_id bridge, or None if absent.

    Built from ``registry.staff_contacts``. Absent means we cannot resolve
    any saver, which makes every verdict NOT VERIFIED rather than a guess.
    """
    p = os.path.expanduser("~/.eod_secrets/ah_identity.json")
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def eod_submitted(rows, doc, own_email, identity, source_ok=True,
                  in_register=True):
    """Did THIS employee file an EOD update for THIS date?

    Returns ``(verdict, why, savers, resolved)``.

    The evidence is ``_saved_by`` on the employee's own task rows - the
    account that saved them. Nothing else in this source can tell a filed
    update apart from a task that merely exists on somebody's board, and
    the difference is the whole question:

      * The document's ``_last_saved_seen`` CANNOT serve. One value,
        ``2026-12-05 20:17``, is shared by 26 person-day documents,
        because an export rewrites whole blocks at once. Reading it as a
        filing time would credit 26 person-days to one bulk refresh.
      * The presence of task rows CANNOT serve either, which is what the
        earlier version of this function used (``if rows: "YES"``). A row
        can exist because a task was assigned, and an assignment is not a
        submission.
      * ``status == "done"`` CANNOT serve: it is the employee's own claim,
        not proof, and the pilot does not require it anyway.
    """
    savers = sorted({r["saved_by"] for r in rows if r.get("saved_by")})

    if not source_ok:
        return (f"{NV} - the source could not be read for this date",
                "source unavailable", savers, "")
    if not own_email:
        # No canonical address for this employee, so no saver can be
        # matched to them either way.
        return (f"{NV} - no canonical email for this employee, so a "
                f"saving account cannot be matched to them",
                "employee identity unresolved", savers, "")
    if not in_register:
        return (f"{NV} - this employee has NO person_id in the EOD "
                f"Register, so a missing filing and a missing account "
                f"cannot be told apart",
                "employee not in the register", savers, "")

    # The employee's own canonical address comes from the evidence pack's
    # roster, which was built from the database. The identity bridge is
    # consulted only to say whether an OTHER saver is a known colleague or
    # an account no canonical source knows - so a missing bridge weakens
    # the explanation, never the verdict.
    by_email = (identity or {}).get("by_email") or {}
    mine = [e for e in savers if e == own_email.strip().lower()]
    others = [e for e in savers if e not in mine]

    if mine:
        # An evidenced saved EOD update by this employee. Per the pilot
        # rule that is enough; not every task has to be Done.
        return ("YES",
                f"{len(rows)} row(s) saved by this employee's own account",
                savers, "yes")
    if savers and not mine:
        # Rows exist and were saved by somebody - but not by this
        # employee, or by an account no canonical source knows. That is
        # saved EOD activity without proof THIS employee filed it, so it
        # is neither YES nor NO.
        unknown = [e for e in others if e not in by_email]
        return (f"{NV} - {len(rows)} saved row(s), but the saving "
                f"account is "
                + ("not in any canonical identity source"
                   if unknown else "another employee's")
                + ", so this employee's own filing is unproven",
                "saver is not this employee", savers,
                "no - unresolved" if unknown else "no - another employee")
    if rows and not savers:
        return (f"{NV} - {len(rows)} row(s) exist but none records a "
                f"saving account, so they may be assignments rather than "
                f"a filed update",
                "rows carry no saver", savers, "")
    if doc is None:
        return ("NO",
                "the source was read and holds NO day document for this "
                "employee and date",
                savers, "")
    return ("NO",
            "the source was read, the day document exists and holds no "
            "task row saved by this employee",
            savers, "")


def to_sl(iso):
    if not iso:
        return ""
    try:
        return (datetime.fromisoformat(iso.replace("Z", "+00:00"))
                .astimezone(SL).strftime("%Y-%m-%d %H:%M"))
    except ValueError:
        return iso


def sheet_index(snap):
    """(date, person) -> list of Task IDs present in the Google Sheet copy."""
    if not snap:
        return None
    vals = (snap.get("values") or {}).get("Amazon Team") or []
    if not vals:
        return None
    hdr, idx = vals[0], collections.defaultdict(list)
    for r in vals[1:]:
        if not any(r):
            continue
        row = dict(zip(hdr, r))
        idx[(row.get("Date", ""), row.get("person_id", ""))].append(
            row.get("Task ID", ""))
    return idx


def build(work_date, also_date, source="firestore"):
    cap, ev, snap = load_inputs(source)
    docs = cap["documents"]
    lbl, hours_ids, col_names = type_labels(docs, cap)
    skip = skipped_types(docs, cap)
    sheet = sheet_index(snap)
    # When the sheet snapshot was taken. A source row written after it is
    # simply newer than the snapshot, which is not an unexplained mismatch.
    snap_stamp = ""
    if snap is not None:
        base = os.path.basename(newest("ah_register_snapshot_*.json"))
        m = re.search(r"(\d{4}-\d{2}-\d{2})T(\d{2})(\d{2})", base)
        if m:
            snap_stamp = f"{m.group(1)} {m.group(2)}:{m.group(3)}"
    captured = cap["_source"]["captured_at"]
    # The REAL source's own vocabulary, not the Google Sheet's display values.
    # ev["status_vocabulary"] describes the sheet copy and must not be used here.
    try:
        vocab = ev["firestore_status_vocabulary"]
    except KeyError:
        raise SystemExit(
            "BLOCKED: the evidence pack has no 'firestore_status_vocabulary' "
            "block. Falling back to 'status_vocabulary' would count the Google "
            "Sheet's display values ('in progress', 'to do') against the "
            "source's raw values ('progress', 'pending') and silently report "
            "every in-progress task as zero. Declare the block first.")
    done_v = set(vocab["done"])
    prog_v = set(vocab["in_progress"])
    block_v = set(vocab.get("blocked") or [])
    deadline = ev["eod_deadline"]["value"]
    roster = ev["roster"]["members"]
    mirror = ev.get("mirror_daily", {})
    # Requirement 5/8: when the adapter supplied a LIVE PostgreSQL reading, use
    # it in preference to the evidence pack's older copy. When the credential
    # gate refused, say NOT VERIFIED with the reason - never "has not loaded",
    # which would assert something we did not observe.
    # True when the capture came from the Register rather than Firestore. Three
    # TAB 03 cells then cannot be answered from the data and must say so: the
    # Register has no leave column, no stable task id and no server clock.
    # Printing "none recorded", "0" or "no" there would be an invented finding.
    sheet_mode = cap.get("_source", {}).get("mode") == "sheet+postgres"
    identity = load_identity()
    # Which employees the EOD Register actually knows. An employee with no
    # person_id there cannot be reported NO: a missing filing and a
    # missing dashboard account would look identical.
    register_people = {k.split("_", 1)[1]
                       for k in (cap.get("documents") or {})
                       if "_" in k}
    mirror_blocked = ""
    pgx = cap.get("_postgres")
    if pgx is not None:
        if pgx.get("_available"):
            mirror = {}
            for key, val in (pgx.get("by_day") or {}).items():
                d, _, _p = key.partition("_")
                mirror.setdefault(d, {})[str(val["staff_id"])] = val
        else:
            mirror_blocked = pgx.get("_reason") or "PostgreSQL not available"

    dates = [d for d in (work_date, also_date) if d]
    now_sl = datetime.now(SL)

    # ---- which stable ids were seen before, and whether they were closed ----
    history = collections.defaultdict(list)          # (person, sid) -> [(date, status)]
    for key, doc in docs.items():
        if not (len(key) > 11 and key[:4] == "2026" and key[4] == "-"):
            continue
        d, _, p = key.partition("_")
        for cat, arr in doc.items():
            if isinstance(arr, list) and arr and isinstance(arr[0], dict):
                for t in arr:
                    if t.get("id"):
                        history[(p, t["id"])].append((d, t.get("status", "")))

    tab1, tab3 = [], []
    for date in dates:
        closed = (datetime.strptime(f"{date} {deadline}", "%Y-%m-%d %H:%M")
                  .replace(tzinfo=SL) < now_sl)
        for m in roster:
            person, name = m["sheet_person_id"], m["sheet_person"]
            emp = m.get("employee_id") or NV
            doc, rows = day_rows(docs, date, person, lbl, hours_ids, col_names)
            srv = to_sl((doc or {}).get("_updateTime"))

            # ------------------------------- TAB 01
            for i, r in enumerate(rows, 1):
                urls = URL_RE.findall(r["remarks"] or "")
                ev_cell = "; ".join(urls) if urls else ""
                if r["imgs"]:
                    ev_cell = ((ev_cell + " | ") if ev_cell else "") + \
                        f"{r['imgs']} image proof(s) held in Firestore"
                if r["label"] in skip:
                    in_sheet = ("NEVER - this task type is in "
                                "settings_app.sheetSkipTypes (B-15)")
                elif not sheet:
                    in_sheet = NV
                elif r["tid"] in sheet.get((date, person), []):
                    in_sheet = "YES"
                else:
                    in_sheet = ("ABSENT from the sheet snapshot - the row may "
                                "post-date the snapshot, or the export may "
                                "have failed silently (B-16)")
                tab1.append([
                    date, name, emp,
                    r["account"] or f"{NV} - not recorded on this row",
                    r["tid"] or f"{NV} - no Task ID on this row",
                    f"{r['code']} - {r['label']}",
                    r["name"] or f"{NV} - no description",
                    r["asins"] or f"{NV} - no ASIN recorded",
                    f"{NV} - no AH assignment source exists (B-03)",
                    f"{NV} - no AH due-date source exists (B-03)",
                    {"done": "Done", "progress": "In progress",
                     "pending": "To do"}.get(r["status"], r["status"] or NV),
                    r["at"] or f"{NV} - no entry time on this row",
                    r["remarks"] or "",
                    ev_cell or f"{NV} - no evidence recorded on this row",
                    (f"GOOGLE REGISTER 'Amazon Team' row for "
                     f"{date}_{person} (a filtered copy of FIRESTORE "
                     f"eod_tasks/{date}_{person}, which was not read)"
                     if sheet_mode else
                     f"FIRESTORE eod_tasks/{date}_{person}"),
                    captured,
                    f"{NV} - no approved AH verification rule (B-09)",
                    r["sid"] or NV, r["priority"] or NV, r["hours"], r["other"],
                    in_sheet,
                    # The export turns image proofs into "Image N: <drive
                    # link>" inside Remarks, so the source's own image array
                    # is empty here. Reporting 0 would read as "no proof".
                    (f"{NV} - the export converts image proofs to Drive links "
                     f"inside Remarks; see Evidence / Proof Link"
                     if sheet_mode else r["imgs"]),
                    srv or NV, i,
                ])

            # ------------------------------- TAB 03
            claimed = sum(1 for r in rows if r["status"] in done_v)
            inprog = sum(1 for r in rows if r["status"] in prog_v)
            blocked = sum(1 for r in rows if r["status"] in block_v)
            lv = {}
            if doc and doc.get("leave"):
                lv = {"type": doc.get("leaveType") or "unspecified",
                      "note": doc.get("leaveNote") or ""}
            full_leave = bool(lv) and lv.get("type") != "half"

            # Leave and the not-yet-passed deadline still override, but
            # only to hold back a NO - they can never manufacture a YES.
            submitted, why, savers, resolved = eod_submitted(
                rows, doc, m.get("email"), identity,
                in_register=person in register_people)
            if submitted == "NO" and full_leave:
                submitted = f"{NV} - no filed update; the source records leave"
                why = "approved full-day leave"
            elif submitted == "NO" and not closed:
                submitted = (f"{NV} - nothing filed yet; the {deadline} "
                             f"deadline has not passed")
                why = "the day is not closed yet"

            carried = [sid for sid in
                       {r["sid"] for r in rows if r["sid"]}
                       if any(d < date and s not in done_v
                              for d, s in history[(person, sid)])]

            accounts = sorted({a.strip() for r in rows
                               for a in (r["account"] or "").split(",")
                               if a.strip()})
            asins = sorted({r["asins"] for r in rows if r["asins"]})
            refs = sorted({f"{r['tid']}" for r in rows if r["tid"]})
            n_urls = sum(1 for r in rows if URL_RE.search(r["remarks"] or ""))
            n_imgs = sum(r["imgs"] for r in rows)

            # three-way reconciliation
            s_rows = sheet.get((date, person), []) if sheet else None
            missing_from_sheet = [r["tid"] for r in rows if r["label"] in skip]
            if s_rows is None:
                recon = f"{NV} - no Google Sheet snapshot to compare"
            elif len(rows) == len(s_rows):
                recon = f"SOURCE {len(rows)} row(s) = SHEET {len(s_rows)}"
            else:
                recon = f"SOURCE {len(rows)} row(s) vs SHEET {len(s_rows)}"
                if missing_from_sheet:
                    recon += (f" - {len(missing_from_sheet)} dropped by "
                              f"settings_app.sheetSkipTypes (B-15)")
                elif srv and srv[:10] > date:
                    recon += (f" - the day was EDITED AFTER the work date "
                              f"(last server write {srv} SL), so the sheet "
                              f"snapshot predates the change")
                elif srv and snap_stamp and srv > snap_stamp:
                    recon += (f" - the source was written at {srv} SL, AFTER "
                              f"the sheet snapshot of {snap_stamp} SL; "
                              f"re-snapshot the sheet before reading this as "
                              f"a delivery failure (B-16)")
                else:
                    recon += " - UNEXPLAINED"
            loaded = mirror.get(date) or {}
            md = loaded.get(str(m["staff_id"]))
            if mirror_blocked:
                recon += f" | MIRROR NOT VERIFIED - {mirror_blocked}"
                md = None
                loaded = None
            elif md:
                recon += f" | MIRROR {md['tasks']} row(s)"
            elif loaded:
                recon += " | MIRROR loaded this date but holds no row for them"
            elif loaded is not None:
                recon += " | MIRROR has not loaded this date at all"

            missing = []
            if doc is None:
                missing.append("no day document at all")
            if not accounts and rows:
                missing.append("no account on any row")
            if not asins:
                missing.append("no ASIN on any row")
            missing += ["no assignment source (B-03)",
                        "no approved filing deadline (B-04)",
                        "no approved PASS/FAIL rule (B-09)"]

            tab3.append([
                # --- the six columns the sheet shows ---
                date, name, emp,
                ", ".join(accounts) or f"{NV} - none recorded",
                # Assigned Tasks: the task rows the source records for this
                # employee and date. With no day document the list cannot
                # be read at all, which is not the same as none assigned.
                (len(rows) if doc is not None else
                 f"{NV} - no day document"),
                submitted,
                # --- evidence from here on; CSV only ---
                f"{NV} - carry-over rule not approved; see the (dx) column",
                claimed,
                f"{NV} - nothing was independently verified (B-09)",
                inprog,
                f"{blocked} - the source has NO 'blocked' status value, so this "
                f"can only ever be 0 (not evidence that nobody was blocked)",
                (f"{NV} - the source records NO submission event; last server "
                 f"write {srv} SL" if srv else
                 f"{NV} - the source records no submission event"),
                f"{NV} - no approved AH register filing deadline (B-04); "
                f"{deadline} is the My Work item deadline (MD-064), not this",
                f"{NV} - no filing time and no approved deadline (B-04, B-05)",
                " | ".join(f"{r['tid']}: {r['name']}" for r in rows)
                or (f"leave: {lv['type']}" + (f" - {lv['note']}"
                    if lv.get("note") else "") if lv else
                    f"{NV} - nothing recorded"),
                ", ".join(refs) or f"{NV} - none",
                (f"{n_urls} row(s) with a link, {n_imgs} image proof(s)"
                 if (n_urls or n_imgs) else f"{NV} - none recorded"),
                f"{NV} - no link or image was opened",
                recon,
                "; ".join(missing),
                f"{NV} - no management-approved AH PASS/FAIL rule (B-09)",
                "",
                captured,
                # --- (dx) diagnostics ---
                # The three that record HOW EOD Submitted was decided.
                # Requirement: keep "saved EOD activity" tellable apart
                # from "an official submission event" in the evidence,
                # now that the sheet shows only the verdict.
                why,
                ", ".join(savers) or "none recorded on any row",
                resolved or "n/a",
                (f"{lv['type']}" + (f" - {lv['note']}" if lv.get("note") else "")
                 if lv else (f"{NV} - the Register has no leave column, so "
                             f"leave cannot be read in this mode; take it from "
                             f"registry.staff_leave or from Firestore (B-13)"
                             if sheet_mode else "none recorded in the source")),
                (f"{len(carried)} task id(s) also open on an earlier date: "
                 + ", ".join(carried)) if carried else
                (f"{NV} - the export drops the stable per-task id, so "
                 f"carry-over cannot be computed in this mode (B-03)"
                 if sheet_mode else "0 by this proposed rule"),
                srv or NV,
                ", ".join(missing_from_sheet) or "none",
                (f"YES - last server write {srv} SL, which is AFTER the work "
                 f"date. A closed day is MUTABLE in this source: rows can be "
                 f"added days later and they carry the editing day's 'at' "
                 f"clock. Any figure taken for this date earlier may be stale."
                 if srv and srv[:10] > date else
                 ("no" if srv else
                  (f"{NV} by server clock - this mode has none. Block hash "
                   f"{(doc or {}).get('_block_hash', 'n/a')[:12]}, sheet "
                   f"'Last saved' {(doc or {}).get('_last_saved_seen') or 'n/a'}"
                   f" - compare against the revision ledger to see THAT the "
                   f"block changed; the Register cannot say when the work was "
                   f"filed (B-20)"
                   if sheet_mode else f"{NV} - no day document exists"))),
            ])

    note = (
        "TAB 02 - CENTRAL TASK QUEUE: template only, 0 task rows. Four gates "
        "are shut: (1) TMP-AH- is PROPOSED in config/ah_pilot.json and "
        "collector.task_id_namespace refuses a PROPOSED state; (2) no "
        "authorised publisher exists - ~/.eod_secrets/ah_publishers.json is "
        "absent and creating it IS the approval; (3) AH is not registered in "
        "collector.publish_profile; (4) no production-write authorisation was "
        "given. Separately VERIFIED this round: the Amazon Team EOD Review "
        "System has NO task-assignment feature at all - settings_task_types "
        "defines task TYPES, not assignments - so a queue cannot be sourced "
        "from it and must stay on the approved PH fn_task_submit rail.")

    return tab1, tab3, note, captured, cap["_source"]


def write_out(tab1, tab3, note, work_date, captured, src):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = openpyxl.Workbook()
    navy = PatternFill("solid", fgColor="1F3864")
    grey = PatternFill("solid", fgColor="808080")
    white = Font(bold=True, color="FFFFFF")

    def sheet(title, cols, dx, rows):
        ws = wb.create_sheet(title)
        ws.append(cols + dx)
        for i in range(1, len(cols) + len(dx) + 1):
            c = ws.cell(row=1, column=i)
            c.fill = navy if i <= len(cols) else grey
            c.font = white
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        for i in range(1, len(cols) + len(dx) + 1):
            ws.column_dimensions[
                openpyxl.utils.get_column_letter(i)].width = 26
        return ws

    sheet("01 DAILY TASK DETAILS", TAB1_COLS, TAB1_DX, tab1)
    ws2 = wb.create_sheet("02 CENTRAL TASK QUEUE")
    ws2.append(["Task ID", "BP Ref", "Assigned To", "Publisher", "Task Title",
                "Instructions", "Deliverable", "Acceptance Criteria",
                "Priority", "Assignment Date", "Deadline", "Current Status",
                "Created At", "Sync Status", "Required Fields / Missing Fields",
                "Objective", "Business Value / Expected Benefit",
                "Task Source"])
    for i in range(1, 19):
        c = ws2.cell(row=1, column=i)
        c.fill, c.font = navy, white
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws2.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 26
    ws2.append([note] + [""] * 17)
    # The local .xlsx keeps every column: the six in navy as the report,
    # the rest in grey as evidence. Only the GOOGLE SHEET tab is reduced
    # to six, and that is done by the publisher, which reads the CSV.
    sheet("03 EOD VALIDATION", TAB3_COLS, TAB3_EVIDENCE + TAB3_DX, tab3)
    del wb["Sheet"]

    # The filename carries the source mode: two modes produce different
    # scopes for the same date, and a file called FIRESTORE that actually
    # excludes 7.4% of the rows would be a trap for whoever opens it next.
    tag = ("SHEETPG" if src.get("mode") == "sheet+postgres" else "FIRESTORE")
    out = os.path.join(DATA, f"AH_EOD_Workbook_{tag}_{work_date}.xlsx")
    wb.save(out)

    import csv
    for fn, cols, dx, rows in (
            (f"tab01_daily_task_details_{tag.lower()}.csv",
             TAB1_COLS, TAB1_DX, tab1),
            (f"tab03_eod_validation_{tag.lower()}.csv",
             TAB3_COLS + TAB3_EVIDENCE, TAB3_DX, tab3)):
        with open(os.path.join(DATA, fn), "w", newline="",
                  encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(cols + dx)
            w.writerows(rows)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-date", required=True)
    ap.add_argument("--also-date", default="2026-12-04")
    ap.add_argument("--source", default="firestore",
                    choices=["firestore", "sheet+postgres"],
                    help="which captured source to build from")
    a = ap.parse_args()

    tab1, tab3, note, captured, src = build(a.work_date, a.also_date or None,
                                            a.source)
    out = write_out(tab1, tab3, note, a.work_date, captured, src)

    print(f"mode              : {src.get('mode', 'firestore')}")
    print(f"source            : {src['store']}")
    print(f"captured at       : {captured}  ({src['document_count']} documents)")
    print(f"dates built       : {a.work_date}"
          + (f", {a.also_date}" if a.also_date else ""))
    print(f"TAB 01            : {len(tab1)} rows")
    print("TAB 02            : template only, 0 task rows")
    print(f"TAB 03            : {len(tab3)} rows")
    print(f"workbook          : {out}")
    print("nothing was written to Google, to Firestore, to any database, "
          "or to any employee's sheet.")


if __name__ == "__main__":
    main()
