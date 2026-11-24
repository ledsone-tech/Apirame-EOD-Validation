"""Add Utharsika's completion-review columns to `Escalation History`.

Safe to run twice. It adds columns to the right of the existing thirteen,
puts a dropdown on two of them, and adds one conditional-format rule that
flags the single combination that must never pass quietly. It writes no
decision, touches no existing cell, and never writes the delivery `State`.

Why these columns may live on this tab at all
---------------------------------------------
`run_live_checkpoint.ElapsedWriter.append_escalations` is append-only - it
writes columns A..M and clears nothing - so a value a human types in column
N survives every checkpoint. On a tab that `write_block` rewrote, this
design would silently eat the lead's work every morning, and the review
would have needed a tab of its own.

Run:
    python automation/add_escalation_review_columns.py --sheet-id <id>
    python automation/add_escalation_review_columns.py --sheet-id <id> --apply
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import completion_review as cr      # noqa: E402
from collector import sheets_team18 as st          # noqa: E402

from collector import escalation as esc          # noqa: E402

TAB = st.TAB_ESCALATION

#: Every state `escalation.py` can write, in the order a reader meets them.
#: Taken from the engine's own constants so the list cannot drift from it;
#: `test_the_state_dropdown_offers_every_engine_state` fails if it does.
DELIVERY_STATES: tuple[str, ...] = (
    esc.RECORDED_NOT_SENT, esc.SUPPRESSED_UNAPPROVED,
    esc.SUPPRESSED_DUPLICATE, esc.SENT, esc.FAILED,
    esc.ACKNOWLEDGED, esc.RESOLVED,
)
R_HEAD = 4          # the header row on every Team 18 tab
R_DATA = 5
AMBER = {"red": 1.0, "green": 0.956, "blue": 0.80}     # #FFF4CE
RED = {"red": 0.988, "green": 0.910, "blue": 0.902}    # #FCE8E6


def a1_col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def plan(header: list[str]) -> dict:
    """What would change, decided from the header alone."""
    present = [c for c in cr.REVIEW_COLUMNS if c in header]
    missing = [c for c in cr.REVIEW_COLUMNS if c not in header]
    first_new = len(header) + 1
    positions: dict[str, int] = {}
    for c in cr.REVIEW_COLUMNS:
        if c in header:
            positions[c] = header.index(c) + 1
        else:
            positions[c] = first_new
            first_new += 1
    return {"present": present, "missing": missing, "positions": positions,
            "width_needed": max(positions.values())}


def build_requests(sheet_id: int, header: list[str], row_count: int) -> list:
    p = plan(header)
    reqs: list = []

    # 1. headers for whatever is missing
    for name in p["missing"]:
        col = p["positions"][name]
        reqs.append({"updateCells": {
            "range": {"sheetId": sheet_id, "startRowIndex": R_HEAD - 1,
                      "endRowIndex": R_HEAD, "startColumnIndex": col - 1,
                      "endColumnIndex": col},
            "rows": [{"values": [{"userEnteredValue": {"stringValue": name}}]}],
            "fields": "userEnteredValue"}})

    last = max(row_count, R_DATA)

    # The delivery State column gets its own dropdown of the seven states
    # `escalation.py` defines. Two of them - ACKNOWLEDGED and RESOLVED -
    # are set by `escalation.acknowledge()` and `escalation.resolve()`,
    # which exist precisely so a human can advance an escalation, so this
    # column was never purely machine-written.
    #
    # It is still the DELIVERY record, not a completion verdict: changing
    # it says something about whether the notice went out, never about
    # whether the employee finished the work. That question lives in
    # `Employee Completion Review`.
    if "State" in header:
        scol = header.index("State") + 1
        reqs.append({"setDataValidation": {
            "range": {"sheetId": sheet_id, "startRowIndex": R_DATA - 1,
                      "endRowIndex": last, "startColumnIndex": scol - 1,
                      "endColumnIndex": scol},
            "rule": {
                "condition": {"type": "ONE_OF_LIST",
                              "values": [{"userEnteredValue": v}
                                         for v in DELIVERY_STATES]},
                "strict": False, "showCustomUi": True,
                "inputMessage": (
                    "Escalation DELIVERY state - was the notice sent, "
                    "suppressed, acknowledged or resolved. This is not a "
                    "judgement about the employee's work; that is "
                    "'Employee Completion Review'.")}}})

    # 2. the dropdowns. strict=False so an existing odd value is flagged
    #    rather than rejected outright - refusing the paste would lose it.
    for name, values in cr.DROPDOWNS.items():
        col = p["positions"][name]
        reqs.append({"setDataValidation": {
            "range": {"sheetId": sheet_id, "startRowIndex": R_DATA - 1,
                      "endRowIndex": last, "startColumnIndex": col - 1,
                      "endColumnIndex": col},
            "rule": {
                "condition": {"type": "ONE_OF_LIST",
                              "values": [{"userEnteredValue": v}
                                         for v in values]},
                "strict": False, "showCustomUi": True,
                "inputMessage": (
                    "A review decision. This records what the lead concluded; "
                    "it does not change the employee's My Work status and it "
                    "does not send anything."
                    if name == cr.REVIEW_COLUMNS[0] else
                    "Was supporting evidence actually examined?")}}})

    # 3. the one rule that matters: COMPLETED_VERIFIED without PROOF_SEEN.
    dec = a1_col(p["positions"]["Employee Completion Review"])
    prf = a1_col(p["positions"]["Proof Verified"])
    reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
        "ranges": [{"sheetId": sheet_id, "startRowIndex": R_DATA - 1,
                    "endRowIndex": last,
                    "startColumnIndex": p["positions"][
                        "Employee Completion Review"] - 1,
                    "endColumnIndex": p["positions"]["Proof Verified"]}],
        "booleanRule": {
            "condition": {"type": "CUSTOM_FORMULA", "values": [
                {"userEnteredValue":
                 f'=AND(${dec}{R_DATA}="{cr.COMPLETED_VERIFIED}",'
                 f'${prf}{R_DATA}<>"{cr.PROOF_SEEN}")'}]},
            "format": {"backgroundColor": RED,
                       "textFormat": {"bold": True}}}}}})

    # 4. a reviewed-but-unattributed row is amber, not red: it is an
    #    omission to chase, not a false claim.
    rev = a1_col(p["positions"]["Reviewed By"])
    reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
        "ranges": [{"sheetId": sheet_id, "startRowIndex": R_DATA - 1,
                    "endRowIndex": last,
                    "startColumnIndex": p["positions"]["Reviewed By"] - 1,
                    "endColumnIndex": p["positions"]["Reviewed By"]}],
        "booleanRule": {
            "condition": {"type": "CUSTOM_FORMULA", "values": [
                {"userEnteredValue":
                 f'=AND(${dec}{R_DATA}<>"",${rev}{R_DATA}="")'}]},
            "format": {"backgroundColor": AMBER}}}}})

    return reqs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sheet-id", required=True)
    ap.add_argument("--apply", action="store_true",
                    help="write. Without it, nothing is sent.")
    args = ap.parse_args(argv)

    import google_credentials as gc
    client = gc.authorize(os.environ.get("EOD_GSHEETS_CRED_FILE"))
    book = client.open_by_key(args.sheet_id)
    ws = book.worksheet(TAB)

    header = [h.strip() for h in ws.row_values(R_HEAD)]
    p = plan(header)

    print(f"tab        : {TAB!r}  ({ws.row_count} rows x {ws.col_count} cols)")
    print(f"header row {R_HEAD}: {len(header)} columns")
    print(f"mode       : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()
    if p["present"]:
        print("  already present:", ", ".join(p["present"]))
    for name in p["missing"]:
        print(f"  + {a1_col(p['positions'][name])}  {name}")
    print()
    print("  dropdown  Employee Completion Review ->",
          ", ".join(cr.DECISIONS))
    print("  dropdown  Proof Verified             ->",
          ", ".join(cr.PROOF_STATES))
    print(f"  flag RED   {cr.COMPLETED_VERIFIED} without "
          f"Proof Verified = {cr.PROOF_SEEN}")
    print("  flag AMBER a decision with no reviewer named")
    print()
    print("  dropdown  State (delivery)             ->",
          ", ".join(DELIVERY_STATES))
    print("  no State VALUE is changed: the dropdown only constrains what")
    print("  can be typed there. Completion verdicts stay in column N.")

    if p["width_needed"] > ws.col_count:
        print(f"\n  grid must grow to {p['width_needed']} columns "
              f"(now {ws.col_count})")

    reqs = build_requests(ws.id, header, ws.row_count)
    print(f"\n{len(reqs)} request(s) planned")

    if not args.apply:
        print("DRY RUN: nothing was written. Add --apply to write.")
        return 0

    if p["width_needed"] > ws.col_count:
        ws.add_cols(p["width_needed"] - ws.col_count)
    book.batch_update({"requests": reqs})
    back = [h.strip() for h in ws.row_values(R_HEAD)]
    ok = all(c in back for c in cr.REVIEW_COLUMNS)
    print(f"applied. header now {len(back)} columns; "
          f"review columns present: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
