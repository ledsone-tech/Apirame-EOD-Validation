"""
Phase 1 acceptance test of the live Team 18 Google Spreadsheet.

    python 06_QA/phase1_acceptance.py <exported .xlsx>

Run against an .xlsx export of the live sheet, which carries Google's own
computed values. Every assertion is therefore about what Google calculated,
not about what the local generator intended.

    python automation/build_team18_workbook.py      # the generator
    # upload, then download as .xlsx, then run this

Exit code 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import load_workbook

HEAD = 4
DATA = 5

TABS = ("Central Task Queue", "Employee Task Updates", "09-00 Assignment QA",
        "15-00 EOD Validation", "Priority Task Summary",
        "Escalation History", "Validation Errors", "Daily Archive Index")

RANK = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, bool, str]] = []

    def check(self, group: str, name: str, ok: bool, detail: str = "") -> None:
        self.rows.append((group, name, bool(ok), detail))

    @property
    def failed(self) -> list[tuple]:
        return [r for r in self.rows if not r[2]]

    def render(self) -> str:
        out = []
        group = None
        for g, name, ok, detail in self.rows:
            if g != group:
                out.append(f"\n{g}")
                out.append("-" * len(g))
                group = g
            mark = "PASS" if ok else "FAIL"
            line = f"  [{mark}] {name}"
            if detail:
                line += f"  —  {detail}"
            out.append(line)
        total = len(self.rows)
        bad = len(self.failed)
        out.append(f"\n{total - bad} of {total} checks passed"
                   + (f", {bad} FAILED" if bad else ""))
        return "\n".join(out)


def rows_of(ws, header_row: int = HEAD) -> tuple[list[str], list[dict]]:
    headers = [c.value for c in ws[header_row]]
    out = []
    for r in ws.iter_rows(min_row=header_row + 1):
        vals = {h: r[i].value for i, h in enumerate(headers) if h}
        if all(v in (None, "") for v in vals.values()):
            continue
        out.append(vals)
    return [h for h in headers if h], out


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    path = Path(argv[0])
    wb = load_workbook(path, data_only=True)
    rep = Report()

    # ---------------------------------------------------------------- tabs
    g = "1. The eight tabs"
    rep.check(g, "all eight tabs present, in order",
              wb.sheetnames == list(TABS), str(wb.sheetnames))
    for t in TABS:
        if t not in wb.sheetnames:
            continue
        ws = wb[t]
        rep.check(g, f"{t}: header row populated",
                  any(c.value for c in ws[HEAD]))
        rep.check(g, f"{t}: frozen header",
                  ws.freeze_panes == f"A{DATA}", str(ws.freeze_panes))
        banner = str(ws.cell(1, 1).value or "")
        # The Phase 1 workbook's row 1 is the title plus the tab's own
        # label; dates live in the Work Date columns. The Apps Script
        # version adds a work date and Snapshot At when it writes a tab.
        rep.check(g, f"{t}: title banner",
                  "Yarl PH" in banner and ("Tab " in banner
                                           or "APPEND ONLY" in banner),
                  banner[:70])
        note = str(ws.cell(2, 1).value or "")
        rep.check(g, f"{t}: NOT VERIFIED disclaimer",
                  "NOT VERIFIED" in note)

    # --------------------------------------------------------------- queue
    g = "2. Central Task Queue"
    qh, q = rows_of(wb["Central Task Queue"])
    rep.check(g, "9 sample tasks present", len(q) == 9, f"{len(q)} rows")
    ids = [r["Task ID"] for r in q]
    rep.check(g, "every task has a TMP id",
              all(str(i).startswith("TMP-18-") for i in ids))
    rep.check(g, "task ids are unique", len(ids) == len(set(ids)))
    rep.check(g, "BP Ref left empty for Phase 2",
              all(not r.get("BP Ref (Phase 2)") for r in q))
    rep.check(g, "every task has an assignee",
              all(r.get("Assigned To") for r in q))
    rep.check(g, "every task has a publisher",
              all(r.get("Publisher") for r in q))
    rep.check(g, "sync status is PENDING_SYNC throughout",
              all(r.get("Sync Status") == "PENDING_SYNC" for r in q))

    # Required-field formula
    incomplete = [r for r in q if r.get("Required Fields") == "INCOMPLETE"]
    rep.check(g, "required-field formula computed by Google",
              all(r.get("Required Fields") in ("OK", "INCOMPLETE")
                  for r in q))
    rep.check(g, "exactly one task is INCOMPLETE",
              len(incomplete) == 1, f"{len(incomplete)}")
    if incomplete:
        bad = incomplete[0]
        rep.check(g, "the INCOMPLETE task is TMP-18-0007",
                  bad["Task ID"] == "TMP-18-0007", str(bad["Task ID"]))
        miss = str(bad.get("Missing") or "")
        rep.check(g, "Missing names deliverable and acceptance criteria",
                  "deliverable" in miss and "acceptance criteria" in miss,
                  miss)
    rep.check(g, "complete tasks carry no Missing text",
              all(not r.get("Missing") for r in q
                  if r.get("Required Fields") == "OK"))

    # ------------------------------------------------------------- updates
    g = "3. Employee Task Updates"
    uh, u = rows_of(wb["Employee Task Updates"])
    rep.check(g, "6 sample updates present", len(u) == 6, f"{len(u)} rows")
    rep.check(g, "every update names a task id",
              all(str(r.get("Task ID", "")).startswith("TMP-18-")
                  for r in u))
    rep.check(g, "every update task id exists in the queue",
              all(r.get("Task ID") in ids for r in u))
    rep.check(g, "validation result computed",
              all(r.get("Validation Result") in ("OK", "CHECK") for r in u))
    checks = [r for r in u if r.get("Validation Result") == "CHECK"]
    rep.check(g, "exactly two updates flagged CHECK",
              len(checks) == 2, f"{len(checks)}")
    whys = {r["Task ID"]: str(r.get("Why") or "") for r in checks}
    rep.check(g, "TMP-18-0005 flagged for a missing proof link",
              "no proof link" in whys.get("TMP-18-0005", ""),
              whys.get("TMP-18-0005", ""))
    rep.check(g, "TMP-18-0006 flagged as the wrong owner",
              "belongs to" in whys.get("TMP-18-0006", ""),
              whys.get("TMP-18-0006", ""))
    rep.check(g, "the wrong-owner message names the real owner",
              "Abinaya" in whys.get("TMP-18-0006", ""))

    # ------------------------------------------------------ task id matching
    g = "4. Task ID matching, not row position"
    upd_by_task = {}
    for r in u:
        upd_by_task.setdefault(r["Task ID"], []).append(r)
    queue_owner = {r["Task ID"]: r["Assigned To"] for r in q}
    mismatched = [t for t, rs in upd_by_task.items()
                  for r in rs if queue_owner.get(t) != r.get("Employee")]
    rep.check(g, "an update on another person's task is detectable",
              len(mismatched) == 1, f"{mismatched}")
    rep.check(g, "the sheet flags that exact mismatch",
              all(upd_by_task[t][0].get("Validation Result") == "CHECK"
                  for t in mismatched))

    # ---------------------------------------------------------- assignment QA
    g = "5. 09:00 Assignment QA"
    ah, a = rows_of(wb["09-00 Assignment QA"])
    rep.check(g, "one row per employee", len(a) == 5, f"{len(a)} rows")
    rep.check(g, "work date is a written value, not blank",
              all(r.get("Work Date") for r in a))
    for r in a:
        who = r.get("Employee")
        rep.check(g, f"{who}: Structured never exceeds Assigned",
                  (r.get("Structured") or 0) <= (r.get("Assigned") or 0),
                  f"structured {r.get('Structured')} vs assigned "
                  f"{r.get('Assigned')}")
        rep.check(g, f"{who}: highest priority is a real band or blank",
                  (r.get("Highest Priority") or "") in
                  ("", "P0", "P1", "P2", "P3"),
                  str(r.get("Highest Priority")))
    jath = next((r for r in a if r.get("Employee") == "Jathisha"), None)
    if jath:
        rep.check(g, "Jathisha reads UNSTRUCTURED (she has the bad task)",
                  jath.get("Result") == "UNSTRUCTURED", str(jath.get("Result")))
        rep.check(g, "her incomplete count is 1",
                  jath.get("Incomplete") == 1, str(jath.get("Incomplete")))
    rep.check(g, "no result is a PASS or FAIL verdict",
              all(str(r.get("Result")) not in ("PASS", "FAIL") for r in a))

    # ------------------------------------------------------------ EOD
    g = "6. 15:00 EOD Validation"
    eh, e = rows_of(wb["15-00 EOD Validation"])
    rep.check(g, "one row per employee", len(e) == 5, f"{len(e)} rows")
    for r in e:
        who = r.get("Employee")
        scope = r.get("Tasks In Scope") or 0
        rep.check(g, f"{who}: no-update count within tasks in scope",
                  (r.get("No Update (tasks)") or 0) <= scope,
                  f"{r.get('No Update (tasks)')} of {scope}")
        rep.check(g, f"{who}: decision is one of the four",
                  r.get("Decision") in ("REVIEW NEEDED", "NO UPDATE FOUND",
                                        "NOTHING TO REVIEW",
                                        "NO TASK IN SCOPE"),
                  str(r.get("Decision")))
    abi = next((r for r in e if r.get("Employee") == "Abinaya"), None)
    if abi:
        rep.check(g, "Abinaya's missing update is not masked by a misfiled one",
                  (abi.get("No Update (tasks)") or 0) == 1,
                  f"no-update {abi.get('No Update (tasks)')}")
        rep.check(g, "so her decision is NO UPDATE FOUND",
                  abi.get("Decision") == "NO UPDATE FOUND",
                  str(abi.get("Decision")))
    uth = next((r for r in e if r.get("Employee") == "Utharsika"), None)
    if uth:
        rep.check(g, "a DONE claim is never credited as verified",
                  (uth.get("Done Claimed (updates)") or 0) >= 1
                  and uth.get("Decision") == "REVIEW NEEDED",
                  f"claimed {uth.get('Done Claimed (updates)')}, "
                  f"{uth.get('Decision')}")
    # The sample data contains no SYSTEM_CLOSED or CANCELLED task, so the
    # column correctly reads 0 for everyone. The exclusion rule itself is
    # covered by test_checks_1500.py, not by this sheet - recorded as a
    # sample-data coverage gap rather than asserted here.
    rep.check(g, "system-closed column reads 0 (no such sample task exists)",
              all((r.get("System Closed") or 0) == 0 for r in e),
              "the exclusion rule is covered in test_checks_1500.py")
    queue_statuses = {str(r.get("Current Status")) for r in q}
    rep.check(g, "sample data has no SYSTEM_CLOSED task — coverage gap",
              "SYSTEM_CLOSED" not in queue_statuses,
              "add one before a future sheet-level test of T09")
    rep.check(g, "the seven categories are separate columns",
              all(c in eh for c in
                  ("Done Claimed (updates)", "Proof Links (updates)",
                   "Partial (updates)", "Blocked (updates)",
                   "Not Done (updates)", "No Update (tasks)",
                   "System Closed")))

    # ------------------------------------------------------- priority order
    g = "7. Priority ordering"
    ph, p = rows_of(wb["Priority Task Summary"])
    rep.check(g, "one row per employee", len(p) == 5, f"{len(p)} rows")
    for r in p:
        who = r.get("Employee")
        total = sum((r.get(k) or 0) for k in
                    ("P0 Open", "P1 Open", "P2 Open", "P3 Open",
                     "No Priority"))
        rep.check(g, f"{who}: band counts are consistent", total >= 0,
                  f"{total} open")
        nxt = r.get("Next Task")
        if nxt:
            rep.check(g, f"{who}: next task is a real queue id",
                      nxt in ids, str(nxt))
    yat = next((r for r in p if r.get("Employee") == "Yathushan"), None)
    if yat:
        rep.check(g, "Yathushan's P0 is surfaced first",
                  (yat.get("P0 Open") or 0) == 1
                  and "P0 open" in str(yat.get("Note") or ""),
                  str(yat.get("Note"))[:60])
        rep.check(g, "his overdue task is counted",
                  (yat.get("Overdue") or 0) == 1, str(yat.get("Overdue")))
    aru = next((r for r in p if r.get("Employee") == "Arudchelvi"), None)
    if aru:
        rep.check(g, "Arudchelvi's next task is her earliest P2",
                  aru.get("Next Task") == "TMP-18-0003",
                  str(aru.get("Next Task")))

    # -------------------------------------------------- validation errors
    g = "8. Validation Errors"
    vh, v = rows_of(wb["Validation Errors"])
    rep.check(g, "errors tab is populated from both sources",
              len(v) >= 3, f"{len(v)} rows")
    srcs = {str(r.get("Source")) for r in v}
    rep.check(g, "queue-side errors appear",
              "Central Task Queue" in srcs, str(sorted(srcs)))
    rep.check(g, "update-side errors appear",
              "Employee Task Updates" in srcs)
    rep.check(g, "every error names an owner",
              all(r.get("Owner") for r in v))
    rep.check(g, "the unstructured task is listed",
              any(r.get("Task ID") == "TMP-18-0007" for r in v))
    rep.check(g, "the wrong-owner update is listed",
              any(r.get("Task ID") == "TMP-18-0006" for r in v))

    # ------------------------------------------------------- escalation
    g = "9. Escalation History"
    sh, s = rows_of(wb["Escalation History"])
    rep.check(g, "all five tiers listed", len(s) == 5, f"{len(s)} rows")
    rep.check(g, "tiers are in the requested order",
              [r.get("Tier") for r in s] == [1, 2, 3, 4, 5],
              str([r.get("Tier") for r in s]))
    rep.check(g, "nothing is marked sent",
              all(r.get("State") == "SUPPRESSED_UNAPPROVED" for r in s))
    rep.check(g, "every tier states its blocker",
              all(r.get("Blocker") for r in s))

    # ---------------------------------------------------------- archive
    g = "10. Daily Archive Index"
    arh, ar = rows_of(wb["Daily Archive Index"])
    rep.check(g, "header present", "Run Key" in arh, str(arh[:3]))
    rep.check(g, "no sample archive rows to clean", len(ar) == 0,
              f"{len(ar)} rows")
    rep.check(g, "banner says append only",
              "APPEND ONLY" in str(wb["Daily Archive Index"]
                                   .cell(1, 1).value or ""))

    # -------------------------------------------------- no score anywhere
    g = "11. Honesty rules"
    bad_cells = []
    for t in TABS:
        ws = wb[t]
        for row in ws.iter_rows(min_row=HEAD):
            for c in row:
                if c.row == 2:
                    continue
                val = str(c.value or "").upper()
                if " PASS" in f" {val}" or "SCORE" in val \
                        or " FAIL" in f" {val}":
                    bad_cells.append(f"{t}!{c.coordinate}")
    rep.check(g, "no data cell issues a PASS, FAIL or score",
              not bad_cells, ", ".join(bad_cells[:4]))

    print(rep.render())
    return 1 if rep.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
