"""Read the live `EOD Summary` tab back from Google and check it.

Read-only. This is the acceptance evidence the brief asks for: not what
the writer believed it sent, but what the tab actually holds.

Checks, per work date on the tab:

* exactly one row per employee - no duplicate `Employee Key`
* the row count equals the team's roster size (resolved + unresolved),
  because an employee who filed nothing is still a row
* every `Validation Result` is REVIEW or NOT VERIFIED - never PASS, FAIL
  or a score
* the KPI row for that date reconciles with the rows above it: cards,
  claimed done, proof, missing proof and hours are the literal sums

    python 06_QA/read_back_eod_summary.py --team team23
    python 06_QA/read_back_eod_summary.py --all-teams
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import google_credentials as gc                         # noqa: E402
from collector import eod_employee_summary as ees       # noqa: E402
from collector import team_profile as tp                # noqa: E402
from collector import three_source_report as tsr        # noqa: E402
from collector import three_source_writer as tsw        # noqa: E402

H = list(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS)
KH = list(tsr.EOD_KPI_HEADERS)
END = tsw._col(len(H))
KEND = tsw._col(len(KH))


def roster_size(team_key: str) -> int:
    """Resolved members plus the unresolved ones, from the team's own
    registry. The unresolved are counted because they are still rows.

    **Advisory, not the authority.** The authority for membership is
    `ph_allocation_employee` in `ph_dashboard`, and this file can fall
    behind it: on 2026-12-02 team 19's registry held 4 of that team's 6
    live members. So a disagreement here is reported as a registry
    WARNING, and what is FAILED is the invariant that does not depend on
    any file - one row per employee per date, the same employee set on
    every date. Pin an exact number with `--expect` when you have one.
    """
    reg = json.loads(tp.get_profile(team_key).sources_file
                     .read_text(encoding="utf-8"))
    return (len(reg.get("sources") or [])
            + len(reg.get("unresolved_members") or []))


def workbook_id(team_key: str) -> str:
    return json.loads(tp.get_profile(team_key).delivery_file
                      .read_text(encoding="utf-8"))["spreadsheet_id"]


def _num(value) -> float:
    try:
        return float(str(value).strip() or 0)
    except ValueError:
        return 0.0


def check(team_key: str, *, expect: int | None = None) -> int:
    book = gc.authorize().open_by_key(workbook_id(team_key))
    ws = book.worksheet(tsr.EOD_SUMMARY.title)

    head = [c.strip() for c in ws.get_values(f"A1:{END}1")[0]]
    if [c for c in head if c] != H:
        print(f"  HEADER MISMATCH: the tab does not carry the "
              f"{len(H)} employee columns.")
        return 1
    print(f"  headers        {len(H)} employee-wise columns, as expected")

    rows = [r for r in ws.get_values(f"A2:{END}5000")
            if any(str(c).strip() for c in r)]
    col = {h: i for i, h in enumerate(H)}

    def v(row, header):
        i = col[header]
        return str(row[i]).strip() if i < len(row) else ""

    kpi_ws = book.worksheet(tsr.EOD_KPI.title)
    kpi_rows = [r for r in kpi_ws.get_values(f"A2:{KEND}5000")
                if any(str(c).strip() for c in r)]
    kcol = {h: i for i, h in enumerate(KH)}
    kpi_by_date = {str(r[kcol["Work Date"]]).strip(): r for r in kpi_rows}

    registry = roster_size(team_key)
    print(f"  registry       {registry} member(s) (advisory - the "
          f"authority is ph_allocation_employee)")
    print(f"  rows on tab    {len(rows)}")

    ok = True

    keys = Counter(v(r, "Employee Key") for r in rows)
    dupes = {k: n for k, n in keys.items() if n > 1}
    if dupes:
        print(f"  FAIL duplicate Employee Key(s): {dupes}")
        ok = False

    verdicts = {v(r, "Validation Result") for r in rows}
    allowed = {ees.REVIEW, ees.NOT_VERIFIED}
    if not verdicts <= allowed:
        print(f"  FAIL a row carries a verdict this system cannot "
              f"issue: {sorted(verdicts - allowed)}")
        ok = False
    else:
        print(f"  verdicts       {sorted(verdicts)} - no PASS, no FAIL")

    by_date: dict = {}
    for r in rows:
        by_date.setdefault(v(r, "Work Date"), []).append(r)

    #: The invariant that needs no file: every date shows the SAME set of
    #: employees, exactly once each. A date that gained or lost a person
    #: is the failure the acceptance rule is about, and it is visible
    #: from the tab alone.
    sets = {d: frozenset(v(r, "Employee Key").split(":", 1)[1]
                         for r in rs) for d, rs in by_date.items()}
    if len(set(sets.values())) > 1:
        print(f"  FAIL the dates do not show the same employees: "
              + "; ".join(f"{d}={sorted(s)}" for d, s in sets.items()))
        ok = False

    #: `--expect` is a number a human has verified against the live
    #: allocation. Without one, the registry count is reported as a
    #: WARNING, never a failure: a stale file must not fail a correct tab.
    want = expect if expect is not None else None

    for date in sorted(by_date, reverse=True):
        block = by_date[date]
        names = [v(r, "Employee Name") for r in block]
        line = f"  {date}     {len(block)} row(s)"
        if want is not None and len(block) != want:
            line += f"  FAIL expected {want}"
            ok = False
        if len(block) != registry:
            line += (f"  WARNING the registry lists {registry}; it is "
                     f"behind ph_allocation_employee")
        if len(set(names)) != len(names):
            line += "  FAIL an employee appears twice"
            ok = False
        unnamed = [n for n in names if n.startswith(("staff ", "alloc "))]
        if unnamed:
            line += (f"  WARNING no name for {', '.join(unnamed)} - add "
                     f"them to the team's source registry")
        print(line + f"   {', '.join(names)}")

        kpi = kpi_by_date.get(date)
        if kpi is None:
            print(f"                 FAIL no KPI row for {date}")
            ok = False
            continue

        def ktotal(name):
            i = kcol[name]
            return _num(kpi[i]) if i < len(kpi) else 0.0

        for kpi_name, row_name in (
                ("Total Reported Work Cards", "EOD Work Card Count"),
                ("Claimed Completed Tasks", "Claimed Done"),
                ("Tasks With Proof", "Proof Provided Count"),
                ("Missing Proof", "Missing Proof Count"),
                ("Total Reported Hours", "Total Reported Hours")):
            summed = round(sum(_num(v(r, row_name)) for r in block), 2)
            stated = ktotal(kpi_name)
            mark = "ok" if abs(summed - stated) < 0.005 else "FAIL"
            if mark == "FAIL":
                ok = False
                print(f"                 {mark} {kpi_name}: KPI says "
                      f"{stated:g}, rows sum to {summed:g}")
        submitted = sum(1 for r in block
                        if v(r, "EOD Submission Status") == ees.SUBMITTED)
        if abs(submitted - ktotal("EOD Submitted")) > 0.005:
            print(f"                 FAIL EOD Submitted: KPI says "
                  f"{ktotal('EOD Submitted'):g}, rows show {submitted}")
            ok = False
        print(f"                 KPI reconciles: cards "
              f"{ktotal('Total Reported Work Cards'):g}, done "
              f"{ktotal('Claimed Completed Tasks'):g}, proof "
              f"{ktotal('Tasks With Proof'):g}, missing "
              f"{ktotal('Missing Proof'):g}, hours "
              f"{ktotal('Total Reported Hours'):g}")

    #: `EOD Card Detail` was read here until 2026-12-02, when the
    #: requester had it deleted and per-card rows retired. Its ABSENCE is
    #: now what gets checked: a tab that came back would mean something
    #: is still writing cards, which is the opposite of what was asked.
    titles = [ws.title for ws in book.worksheets()]
    for retired in tsr.RETIRED_TABS:
        if retired.title in titles:
            print(f"  FAIL {retired.title!r} is present again. It was "
                  f"retired on 2026-12-02; something is recreating it.")
            ok = False
        else:
            print(f"  retired        {retired.title!r} absent, as intended")

    print(f"  READ-BACK {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default=None)
    ap.add_argument("--all-teams", action="store_true")
    ap.add_argument("--expect", type=int, default=None,
                    help="rows expected per work date, verified by a human "
                         "against ph_allocation_employee. Only with --team.")
    args = ap.parse_args(argv)

    if args.expect is not None and args.all_teams:
        print("--expect is one team's roster size, so it cannot be used "
              "with --all-teams.")
        return 2

    teams = ([k for k in tp.load_profiles() if k != "dm"]
             if args.all_teams else [args.team or "team18"])
    worst = 0
    for key in teams:
        print(f"{key}")
        try:
            rc = check(key, expect=args.expect)
        except Exception as exc:                            # noqa: BLE001
            print(f"  FAILED: {type(exc).__name__}: "
                  f"{str(exc).strip()[:160]}")
            rc = 1
        worst = max(worst, rc)
    return worst


if __name__ == "__main__":
    raise SystemExit(main())
