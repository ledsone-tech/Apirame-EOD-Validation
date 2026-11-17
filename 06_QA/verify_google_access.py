"""
Prove real Google Sheets access, read-only, through automation/google_credentials.py.

    python 06_QA/verify_google_access.py --sheet-id <operational workbook id>
    python 06_QA/verify_google_access.py            # id from EOD_TEAM18_SHEET_ID

What it does, and nothing else:

  1. builds an authorised gspread client (service account, or OAuth via the
     stored token - never opens a browser here)
  2. opens the operational workbook and lists every worksheet
  3. reads one small sample range
  4. opens each authorised employee My Work sheet and reads its header plus a
     few rows

Every call is a read. There is no write path in this file: no `update`, no
`append_row`, no `clear`. It must stay that way - `test_verify_google_access.py`
asserts it.

Spreadsheet ids are secrets by this project's rules, so they are masked in all
output and never written to the repository.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

SHEET_ID_ENV = "EOD_TEAM18_SHEET_ID"
MYWORK_CONFIG = ROOT / "config" / "team18_mywork_sources.json"

#: The nine tabs the operational workbook must carry.
EXPECTED_TABS = [
    "Central Task Queue",
    "Employee Task Updates",
    "09-00 Assignment QA",
    "09-00 Task Trace",
    "15-00 EOD Validation",
    "Priority Task Summary",
    "Escalation History",
    "Validation Errors",
    "Daily Archive Index",
]


def mask(value: str) -> str:
    """`1n8M2v…_jwk` - enough to tell two ids apart, not enough to use."""
    if not value:
        return "(empty)"
    if len(value) <= 12:
        return value[:3] + "..."
    return f"{value[:6]}...{value[-4:]}"


def describe_api_error(exc: Exception) -> str:
    """Turn a gspread/Google error into one honest line."""
    name = type(exc).__name__
    code = getattr(getattr(exc, "response", None), "status_code", None)
    text = str(exc)
    hint = ""
    if code == 403:
        hint = (" -> 403: the authorising account cannot see this file, or the "
                "token lacks the spreadsheets scope")
    elif code == 404:
        hint = " -> 404: no such spreadsheet id, or it is in a Drive we cannot read"
    elif code == 401:
        hint = " -> 401: the token is rejected; re-run --authorize"
    elif "invalid_grant" in text or "expired" in text.lower():
        hint = " -> the stored refresh token is no longer valid; re-run --authorize"
    return f"{name}" + (f" HTTP {code}" if code else "") + hint + f": {text[:200]}"


def load_mywork_sources() -> list[dict]:
    if not MYWORK_CONFIG.exists():
        return []
    with open(MYWORK_CONFIG, encoding="utf-8") as fh:
        return json.load(fh).get("sources", [])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--sheet-id", default=os.environ.get(SHEET_ID_ENV))
    ap.add_argument("--sample-tab", default="09-00 Assignment QA")
    ap.add_argument("--skip-employee-sheets", action="store_true")
    args = ap.parse_args(argv)

    import google_credentials as gcred

    failures: list[str] = []

    print("=" * 70)
    print(" GOOGLE SHEETS ACCESS CHECK - read-only")
    print("=" * 70)

    # --- 1. credential ----------------------------------------------------
    try:
        cred_path = gcred.credential_path()
        info = gcred.describe(cred_path)
    except gcred.CredentialError as exc:
        print(f"BLOCKED: {exc}")
        return 2

    tok = gcred.token_path()
    print(f"credential kind : {info['kind']}")
    print(f"project         : {info.get('project_id')}")
    print(f"scopes          : {', '.join(info['scopes'])}")
    print(f"token exists    : {tok.exists()}")

    # --- 2. authorised client --------------------------------------------
    try:
        client = gcred.authorize(cred_path)
    except Exception as exc:
        print(f"\nFAILED to build a client: {describe_api_error(exc)}")
        return 2
    print("gspread client  : built OK (no browser opened)")

    if not args.sheet_id:
        print(f"\nBLOCKED: no spreadsheet id. Pass --sheet-id or set "
              f"{SHEET_ID_ENV}.")
        return 2

    # --- 3. operational workbook -----------------------------------------
    print(f"\n--- operational workbook {mask(args.sheet_id)} ---")
    try:
        book = client.open_by_key(args.sheet_id)
    except Exception as exc:
        print(f"FAILED to open: {describe_api_error(exc)}")
        return 2

    print(f"title           : {book.title}")
    names = [ws.title for ws in book.worksheets()]
    print(f"worksheets ({len(names)}):")
    for i, n in enumerate(names, 1):
        print(f"  {i}. {n}")

    missing = [t for t in EXPECTED_TABS if t not in names]
    extra = [t for t in names if t not in EXPECTED_TABS]
    if missing:
        failures.append(f"missing tabs: {missing}")
        print(f"MISSING TABS    : {missing}")
    if extra:
        print(f"extra tabs      : {extra}")
    if not missing:
        print(f"all {len(EXPECTED_TABS)} expected tabs present : YES")

    # --- 4. sample range (read-only) -------------------------------------
    print(f"--- sample read: '{args.sample_tab}'!A1:D6 ---")
    try:
        ws = book.worksheet(args.sample_tab)
        rows = ws.get("A1:D6")
        for r in rows:
            cells = [str(c)[:34] for c in r]
            print("  | " + " | ".join(cells))
        if not rows:
            print("  (range is empty)")
    except Exception as exc:
        failures.append(f"sample read failed: {type(exc).__name__}")
        print(f"FAILED: {describe_api_error(exc)}")

    # --- 5. employee My Work sheets (read-only) --------------------------
    if not args.skip_employee_sheets:
        sources = load_mywork_sources()
        print(f"\n--- employee My Work sheets ({len(sources)}) - READ ONLY ---")
        if not sources:
            print(f"  no {MYWORK_CONFIG.name}; skipped")
        for src in sources:
            label = f"{src.get('employee')} ({src.get('staff_id')})"
            sid = src.get("sheet_id", "")
            try:
                ebook = client.open_by_key(sid)
                esheet = ebook.sheet1
                vals = esheet.get("A1:E4")
                rows_with_data = sum(1 for r in vals if any(str(c).strip() for c in r))
                first = " / ".join(str(c)[:18] for c in (vals[0] if vals else []))
                print(f"  OK   {label:34} {mask(sid)}  rows={rows_with_data}  "
                      f"tab='{esheet.title}'")
                print(f"       row1: {first}")
            except Exception as exc:
                failures.append(f"{label}: {type(exc).__name__}")
                print(f"  FAIL {label:34} {mask(sid)}  "
                      f"{describe_api_error(exc)}")

    # --- verdict ----------------------------------------------------------
    print("\n" + "=" * 70)
    if failures:
        print(f"RESULT: {len(failures)} problem(s)")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("RESULT: every read succeeded. Nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
