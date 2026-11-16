"""
Verify a cleaned Team 18 operational spreadsheet.

    python 06_QA/verify_clean_sheet.py <exported .xlsx>

Two questions, both answered from Google's own export:
  1. is every trace of the Phase 1 sample data gone?
  2. is everything that must be preserved still there and still working?

Exit 0 when both hold, 1 otherwise.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from openpyxl import load_workbook

HEAD, DATA = 4, 5

TABS = ("Central Task Queue", "Employee Task Updates", "09-00 Assignment QA",
        "15-00 EOD Validation", "Priority Task Summary",
        "Escalation History", "Validation Errors", "Daily Archive Index")

#: Fingerprints of the sample data. If any of these appears, cleanup failed.
SAMPLE_IDS = re.compile(r"\bTMP-18-00(0[1-9]|10)\b")
SAMPLE_UPDATE_IDS = re.compile(r"\bU-000[1-7]\b")
SAMPLE_PHRASES = (
    "Publish the morning assignment list",
    "Review the overdue queue",
    "Update the first batch of listing titles",
    "Update the second batch of listing titles",
    "Tidy the completed SKU spreadsheet",
    "Re-check the flagged SKU list",
    "Look at the returns",
    "Replace the discontinued SKU codes",
    "Clear the critical pricing backlog",
    "Re-count the damaged stock shelf",
    "example.invalid",
    "Went through every overdue task",
    "Waiting for the supplier to send the replacement codes",
    "needs new photographs",
)

#: The roster rows on the reporting tabs are structure, not sample data.
ROSTER = {"Arudchelvi", "Abinaya", "Utharsika", "Jathisha", "Yathushan"}
TIERS = {"Utharsika - Subleader", "Bietrick - Main leader",
         "HR / Arun - Management", "Suman - Supervisor", "Rajiv - Admin"}

results: list[tuple[str, bool, str]] = []


def formula_of(cell) -> str:
    """The formula text, whether openpyxl gives a string or an ArrayFormula.

    Google re-exports SUMPRODUCT and TEXTJOIN formulas as array formulas,
    which openpyxl returns as an `ArrayFormula` object rather than a `str`.
    A plain `startswith('=')` check reads those as "not a formula".
    """
    v = cell.value
    if v is None:
        return ""
    text = getattr(v, "text", None)
    if isinstance(text, str):
        return text
    return str(v)


def is_formula(cell) -> bool:
    return formula_of(cell).startswith("=")


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))


def main(argv=None) -> int:
    argv = argv or sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    wb_v = load_workbook(Path(argv[0]), data_only=True)   # values
    wb_f = load_workbook(Path(argv[0]), data_only=False)  # formulas

    print("CLEANLINESS")
    print("-" * 11)
    hits: list[str] = []
    for t in TABS:
        if t not in wb_v.sheetnames:
            continue
        for row in wb_v[t].iter_rows(min_row=1):
            for c in row:
                s = str(c.value or "")
                if not s:
                    continue
                if SAMPLE_IDS.search(s) or SAMPLE_UPDATE_IDS.search(s):
                    hits.append(f"{t}!{c.coordinate}: {s[:40]}")
                for ph in SAMPLE_PHRASES:
                    if ph.lower() in s.lower():
                        hits.append(f"{t}!{c.coordinate}: {ph}")
    check("no sample task id anywhere", not hits,
          "; ".join(hits[:3]) if hits else "")

    q = wb_v["Central Task Queue"]
    typed = [r for r in q.iter_rows(min_row=DATA)
             if any(c.value not in (None, "") for c in r[:14])]
    check("Central Task Queue holds no task rows", not typed,
          f"{len(typed)} rows")

    u = wb_v["Employee Task Updates"]
    typed_u = [r for r in u.iter_rows(min_row=DATA)
               if any(c.value not in (None, "") for c in r[:7])]
    check("Employee Task Updates holds no update rows", not typed_u,
          f"{len(typed_u)} rows")

    ar = wb_v["Daily Archive Index"]
    typed_a = [r for r in ar.iter_rows(min_row=DATA)
               if any(c.value not in (None, "") for c in r)]
    check("Daily Archive Index holds no run rows", not typed_a,
          f"{len(typed_a)} rows")

    ve = wb_v["Validation Errors"]
    typed_v = [r for r in ve.iter_rows(min_row=DATA)
               if any(c.value not in (None, "") for c in r)]
    check("Validation Errors shows nothing (nothing to flag)", not typed_v,
          f"{len(typed_v)} rows")

    # The reporting tabs must still list the roster, with zeroed counts.
    for t, col in (("09-00 Assignment QA", 2), ("15-00 EOD Validation", 2),
                   ("Priority Task Summary", 1)):
        names = {str(wb_v[t].cell(DATA + i, col).value or "")
                 for i in range(5)}
        check(f"{t} still lists all five employees",
              names == ROSTER, str(sorted(names)))

    qa = wb_v["09-00 Assignment QA"]
    counts = [qa.cell(DATA + i, 3).value for i in range(5)]
    check("09:00 counts are all zero with an empty queue",
          all((c or 0) == 0 for c in counts), str(counts))
    eod = wb_v["15-00 EOD Validation"]
    scope = [eod.cell(DATA + i, 3).value for i in range(5)]
    check("15:00 tasks-in-scope are all zero", all((c or 0) == 0
                                                   for c in scope),
          str(scope))
    decisions = {str(eod.cell(DATA + i, 12).value) for i in range(5)}
    check("15:00 decision reads NO TASK IN SCOPE, not a failure",
          decisions == {"NO TASK IN SCOPE"}, str(sorted(decisions)))

    print()
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"  —  {detail}" if detail else ""))

    preserved: list[tuple[str, bool, str]] = []

    def keep(name: str, ok: bool, detail: str = "") -> None:
        preserved.append((name, bool(ok), detail))

    print("\nPRESERVED")
    print("-" * 9)
    keep("all eight tabs, in order", wb_v.sheetnames == list(TABS),
         str(len(wb_v.sheetnames)))
    for t in TABS:
        ws = wb_v[t]
        keep(f"{t}: header intact",
             sum(1 for c in ws[HEAD] if c.value) >= 8,
             f"{sum(1 for c in ws[HEAD] if c.value)} columns")
        keep(f"{t}: frozen header", ws.freeze_panes == f"A{DATA}")
        keep(f"{t}: filter", bool(ws.auto_filter.ref))
        keep(f"{t}: disclaimer",
             "NOT VERIFIED" in str(ws.cell(2, 1).value or ""))

    dv_total = sum(len(wb_f[t].data_validations.dataValidation)
                   for t in TABS)
    keep("dropdowns survived", dv_total >= 10, f"{dv_total} rules")
    for t, n in (("Central Task Queue", 5), ("Employee Task Updates", 2),
                 ("Escalation History", 2), ("Daily Archive Index", 2)):
        got = len(wb_f[t].data_validations.dataValidation)
        keep(f"{t}: {n} dropdown(s)", got >= n, f"{got}")

    cf_total = sum(len(wb_f[t].conditional_formatting._cf_rules)
                   for t in TABS)
    keep("conditional formatting survived", cf_total >= 10,
         f"{cf_total} rule sets")

    # Formulas must still be formulas, not flattened values.
    qf = wb_f["Central Task Queue"]
    keep("Required Fields is still a formula", is_formula(qf.cell(DATA, 15)),
         formula_of(qf.cell(DATA, 15))[:30])
    keep("Missing is still a formula", is_formula(qf.cell(DATA, 16)))
    uf = wb_f["Employee Task Updates"]
    keep("update Validation Result is still a formula",
         is_formula(uf.cell(DATA, 8)))
    keep("update Why is still a formula", is_formula(uf.cell(DATA, 9)),
         formula_of(uf.cell(DATA, 9))[:34])
    keep("update Why still checks ownership",
         "belongs to" in formula_of(uf.cell(DATA, 9)))
    af = wb_f["09-00 Assignment QA"]
    keep("09:00 counts are still formulas", is_formula(af.cell(DATA, 3)))
    keep("09:00 Structured counts only open tasks",
         "<>VERIFIED_COMPLETED" in formula_of(af.cell(DATA, 4)))
    keep("09:00 Highest Priority avoids MINIFS on text",
         "MINIFS" not in formula_of(af.cell(DATA, 7)))
    ef = wb_f["15-00 EOD Validation"]
    keep("15:00 no-update is still a formula", is_formula(ef.cell(DATA, 9)),
         formula_of(ef.cell(DATA, 9))[:34])
    keep("15:00 no-update still requires the assignee's own update",
         "COUNTIFS(" in formula_of(ef.cell(DATA, 9))
         and "SUMPRODUCT" in formula_of(ef.cell(DATA, 9)))

    esc = wb_v["Escalation History"]
    tiers = {str(esc.cell(DATA + i, 7).value or "") for i in range(5)}
    keep("all five escalation tiers preserved", tiers == TIERS,
         str(sorted(tiers)))
    states = {str(esc.cell(DATA + i, 9).value) for i in range(5)}
    keep("escalation still suppressed, nothing sent",
         states == {"SUPPRESSED_UNAPPROVED"}, str(sorted(states)))
    keep("every tier still states its blocker",
         all(esc.cell(DATA + i, 13).value for i in range(5)))

    print()
    for name, ok, detail in preserved:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"  —  {detail}" if detail else ""))

    allr = results + preserved
    bad = [r for r in allr if not r[1]]
    print(f"\n{len(allr) - len(bad)} of {len(allr)} checks passed"
          + (f", {len(bad)} FAILED" if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
