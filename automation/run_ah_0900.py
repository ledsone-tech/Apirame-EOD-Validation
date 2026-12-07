"""The AH 09:00 refresh phase: Firestore -> three tabs -> the AH workbook.

Task B. Dry run by default. `--live` refreshes the workbook's VALUES only and
requires every gate below to be open; it refuses, loudly and with a reason,
rather than proceeding on a default.

    python automation/run_ah_0900.py                              # dry run
    python automation/run_ah_0900.py --workbook <id>              # dry run, real target check
    python automation/run_ah_0900.py --workbook <id> --live       # refuses until approved

Gates, each checked independently:

  ACCESS       a read-only Firestore service account or ADC exists
               (automation/firestore_reader.py; B-13)
  OPERATIONAL  config/ah_morning_run.json names approved_by AND approved_at
  TARGET       the workbook's tab titles are exactly the three expected ones

Exit codes:  0 ok  |  2 bad usage  |  3 ACCESS gate shut  |
             4 OPERATIONAL gate shut  |  5 TARGET gate shut  |  6 read/write failed

What it does NOT do: it installs no scheduled task, writes to no database,
touches no employee's My Work sheet, publishes no task, and modifies no file in
the shared PH engine. It cannot write to Firestore - the reader issues GET only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_DIR = HERE.parent
DATA = PROJECT_DIR / "03_Data"
CONFIG = PROJECT_DIR / "config" / "ah_morning_run.json"
SL = timezone(timedelta(hours=5, minutes=30))
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"

sys.path.insert(0, str(HERE))


class Gate(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


# --------------------------------------------------------------- the config

def load_config() -> dict:
    if not CONFIG.is_file():
        raise Gate(4, f"no configuration at {CONFIG}. It carries the approved "
                      f"state of this phase; without it the runner would have "
                      f"to assume it was approved, and assuming that is how a "
                      f"team gets reported on without authorisation.")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    if cfg.get("team_key") != "ah":
        raise Gate(2, f"{CONFIG.name} is not the AH configuration "
                      f"(team_key={cfg.get('team_key')!r}).")
    return cfg


def operational_gate(cfg: dict) -> tuple[bool, str]:
    by = str(cfg.get("approved_by") or "").strip()
    at = str(cfg.get("approved_at") or "").strip()
    if by and at:
        return True, f"approved by {by} at {at}"
    return False, (f"{CONFIG.name} has approved_by={by or None!r} "
                   f"approved_at={at or None!r}; both must name a person and a "
                   f"date. Joining a scheduler five other teams depend on is a "
                   f"business decision, so this refuses rather than defaulting.")


# ------------------------------------------------- previous working day (B.2)

def previous_working_day(today: datetime | None = None) -> str:
    """Mon-Fri only. No holiday calendar is approved, so none is invented."""
    d = (today or datetime.now(SL)).date()
    while True:
        d -= timedelta(days=1)
        if d.weekday() < 5:
            return d.isoformat()


# ------------------------------------------------- revision detection (B.6/7)

def revision_token(doc: dict) -> tuple[str, str]:
    """What identifies this day document's current state, and of what kind.

    Firestore gives a server write time, which also answers WHEN the change
    happened. The Register gives neither a server clock nor a reliable per-row
    time - its `Last saved` moves for a whole person-day block on every push -
    so in sheet+postgres mode the token is the block hash instead. A hash says
    THAT the block changed. It never says when, and nothing here pretends
    otherwise.
    """
    srv = doc.get("_updateTime")
    if srv:
        return "server_update_time", srv
    blk = doc.get("_block_hash")
    if blk:
        return "block_hash", blk
    return "none", ""


def day_doc_keys(docs: dict) -> dict:
    """{'<date>_<person>': revision token} for day documents only."""
    out = {}
    for key, doc in docs.items():
        if len(key) > 11 and key[:4].isdigit() and key[4] == "-" \
                and "_" in key[10:]:
            out[key] = revision_token(doc)[1]
    return out


def count_rows(doc: dict) -> int:
    return sum(len(v) for v in doc.values()
               if isinstance(v, list) and v and isinstance(v[0], dict))


def detect_revisions(docs: dict, ledger: dict) -> list[dict]:
    """Day documents whose server timestamp or row count moved since last run."""
    seen, out = day_doc_keys(docs), []
    for key, stamp in sorted(seen.items()):
        was = (ledger.get("documents") or {}).get(key)
        rows = count_rows(docs[key])
        if was is None:
            out.append({"document": key, "change": "NEW",
                        "update_time": stamp, "rows": rows})
        elif was.get("update_time") != stamp:
            out.append({"document": key, "change": "REVISED",
                        "update_time_was": was.get("update_time"),
                        "update_time_now": stamp,
                        "rows_was": was.get("rows"), "rows_now": rows,
                        "row_delta": rows - (was.get("rows") or 0),
                        "token_kind": revision_token(docs[key])[0],
                        # Only a server timestamp can answer this. With a block
                        # hash the answer is unknown, not False.
                        "backdated": (key[:10] < stamp[:10]
                                      if stamp[:4].isdigit() else None)})
    for key, was in sorted((ledger.get("documents") or {}).items()):
        if key not in seen:
            out.append({"document": key, "change": "DISAPPEARED",
                        "update_time_was": was.get("update_time"),
                        "rows_was": was.get("rows")})
    return out


def save_ledger(docs: dict, path: Path) -> None:
    payload = {
        "_what": "Per day document, its revision token and row count at the "
                 "last run. The token is the Firestore server _updateTime in "
                 "firestore mode, and the person-day block hash in "
                 "sheet+postgres mode, where no server clock exists. Used to "
                 "detect a historical revision - a closed work date edited "
                 "later. Never deleted; every change is also appended to the "
                 "audit file.",
        "updated_at": datetime.now(SL).isoformat(timespec="seconds"),
        "documents": {k: {"update_time": v,
                          "token_kind": revision_token(docs[k])[0],
                          "rows": count_rows(docs[k])}
                      for k, v in day_doc_keys(docs).items()},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                    encoding="utf-8")


# ----------------------------------------------------------------- the sheet

def sheets_session():
    sys.path.insert(0, r"C:\Users\LED 222"
                       r"\Peries-EOD-Validation-Team-Configurable\automation")
    import google_credentials as gcred
    client = gcred.authorize(gcred.credential_path())
    for holder in (getattr(client, "http_client", None), client):
        s = getattr(holder, "session", None)
        if s is not None:
            return s
    raise Gate(6, "could not reach the authorised Sheets session.")


def target_gate(session, book_id: str, expected: list[str]) -> tuple[bool, str]:
    r = session.get(f"{SHEETS_API}/{book_id}"
                    "?fields=properties.title,sheets.properties.title",
                    timeout=60)
    if r.status_code >= 300:
        return False, (f"cannot read the target workbook: HTTP "
                       f"{r.status_code}. {r.text[:200]}")
    meta = r.json()
    have = [s["properties"]["title"] for s in meta["sheets"]]
    # PRESENT, not identical. This gate and the one inside
    # publish_ah_workbook are independent, and BOTH compared the tab list
    # for equality until 2026-12-07. That mattered more than it looks: the
    # single Amazon workbook gained a 'Publish Requests' tab and an
    # assignment mirror, so both the 17:50 and the 09:00 phase would have
    # collected their data, shut this gate, written NOTHING and still
    # exited 0 - a silent no-op refresh, which is worse than a failure
    # because nothing would have looked wrong. Caught by running the 17:50
    # chain supervised rather than waiting for the trigger.
    #
    # What the gate is for is unchanged: never rewrite a workbook that is
    # not ours. Requiring the tabs this phase writes to be PRESENT serves
    # that, and the phase still writes to no other tab.
    missing = [t for t in expected if t not in have]
    if missing:
        return False, ("the target does not carry the tabs this phase "
                       "writes, so it is not ours." "\n"
                       f"  needs   : {expected}\n"
                       f"  missing : {missing}\n"
                       f"  found   : {have}\nNothing was written.")
    return True, meta["properties"]["title"]


# --------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true",
                    help="refresh the workbook (needs every gate open)")
    ap.add_argument("--workbook", default=os.environ.get("AH_WORKBOOK_ID", ""),
                    help="target spreadsheet id (or $AH_WORKBOOK_ID)")
    ap.add_argument("--work-date", default="",
                    help="override the computed previous working day")
    ap.add_argument("--from-capture", metavar="FILE",
                    help="TEST PATH (Task B.8): replay a captured Firestore "
                         "snapshot from disk instead of reading Firestore. It "
                         "exercises revision detection, the build and the "
                         "target gate without a credential. It can never "
                         "reach live data, and it refuses --live.")
    ap.add_argument("--source", default="firestore",
                    choices=["firestore", "sheet+postgres"],
                    help="firestore: the system of record, needs the read-only "
                         "service account (B-13). sheet+postgres: the approved "
                         "partial scope - the Google Register plus, once its "
                         "credential is rotated, registry.team_eod. The second "
                         "needs no Firebase credential and excludes the two "
                         "filtered task types.")
    a = ap.parse_args()

    stamp = datetime.now(SL)
    cfg = load_config()
    work_date = a.work_date or previous_working_day(stamp)
    tabs = cfg["workbook"]["expected_tabs"]

    print(f"AH 09:00 refresh phase   {stamp.isoformat(timespec='seconds')}")
    print(f"  mode        : {'LIVE' if a.live else 'DRY RUN'}")
    print(f"  work date   : {work_date}  (previous working day)")
    if a.source == "sheet+postgres":
        print("  source      : Google EOD Register (authoritative for THIS "
              "mode) + registry.team_eod for reconciliation. The system of "
              "record is still Firestore; this mode reads a filtered copy of "
              "it.")
    else:
        print(f"  source      : {cfg['source']['store']}  (authoritative)")

    if a.from_capture and a.live:
        print("\nREFUSED: --from-capture is a test path and replays a file "
              "from disk; it must never refresh the production workbook.")
        return 2

    # ---- ACCESS gate
    #
    # Two modes, two different things to check. In sheet+postgres mode there is
    # no Firebase credential to look for: the gate is the Sheets read, which is
    # already authorised, so ACCESS opens. PostgreSQL is NOT part of this gate -
    # it is a second reading for reconciliation, and its own credential gate
    # reports separately, so a run still produces the tabs with the mirror
    # column marked NOT VERIFIED rather than failing outright.
    if a.source == "sheet+postgres":
        import pg_credential_gate as pgg
        pg_state = pgg.state()
        print("  ACCESS gate : open - the Google Register read is already "
              "authorised; no Firebase credential is used in this mode")
        print(f"  PG credential: "
              f"{'open - ' + pg_state['reason'] if pg_state['usable'] else 'SHUT - ' + pg_state['reason']}")
        if not pg_state["usable"]:
            print("                 reconciliation against registry.team_eod "
                  "will report NOT VERIFIED; no mirror figure is invented.")
        print("  SCOPE       : EXCLUDES the task types Note and Team Related "
              "Tasks (7.4% of rows on measured dates); leave, task priority, "
              "the stable task id and the server write clock are NOT VERIFIED "
              "in this mode (B-13, B-15)")
        ok_op_s, why_op_s = operational_gate(cfg)
        print(f"  OPERATIONAL : "
              f"{'open - ' + why_op_s if ok_op_s else 'SHUT - ' + why_op_s}")
        if not ok_op_s and a.live:
            print()
            print(f"REFUSED: {why_op_s}")
            return 4
        print()
        print("The remaining steps of this mode - capture, revision "
              "detection, build and refresh - run through "
              "automation/run_ah_sheetpg.py. No scheduler change has been "
              "made and nothing was written anywhere.")
        return 0 if ok_op_s else 4

    # ---- ACCESS gate (firestore mode)
    import firestore_reader as fsr
    state = fsr.credential_state()
    print(f"  ACCESS gate : ", end="")
    if a.from_capture:
        print("BYPASSED - replaying a captured snapshot (TEST PATH, "
              "cannot reach live data, --live refused)")
    elif not fsr.available():
        print("SHUT - no read-only Firestore credential")
        print(f"\n{fsr.IAM_SETUP}")
        print(f"\ncredential state: "
              f"{json.dumps({k: v for k, v in state.items()}, indent=1)}")
        print("\nNo Firestore read was attempted. Nothing was written "
              "anywhere. This phase stays disabled until the key exists.")
        # A dry run still reports the OTHER gates, so one command gives the
        # whole deployment-readiness picture instead of stopping at the first
        # shut gate. It reads; it writes nothing; it still exits 3.
        if not a.live and a.workbook:
            ok_op2, why_op2 = operational_gate(cfg)
            print(f"\n  OPERATIONAL : "
                  f"{'open - ' + why_op2 if ok_op2 else 'SHUT - ' + why_op2}")
            try:
                ok_t2, why_t2 = target_gate(sheets_session(), a.workbook, tabs)
                print(f"  TARGET gate : "
                      f"{'open - ' + why_t2 if ok_t2 else 'SHUT - ' + why_t2}")
            except Exception as exc:                          # noqa: BLE001
                print(f"  TARGET gate : could not be checked - {exc}")
            print("\nREADINESS: ACCESS shut, so the phase cannot run. "
                  "A dry run is not a deployment.")
        return 3
    else:
        print("open - service account / ADC present, no password in use")

    # ---- OPERATIONAL gate
    ok_op, why_op = operational_gate(cfg)
    print(f"  OPERATIONAL : {'open - ' + why_op if ok_op else 'SHUT'}")
    if not ok_op and a.live:
        print(f"\nREFUSED: {why_op}")
        return 4

    # ---- read Firestore (allowed in a dry run; it is read-only)
    if a.from_capture:
        snap = Path(a.from_capture)
        if not snap.is_absolute():
            snap = DATA / snap.name
        if not snap.is_file():
            print(f"\nno such capture: {snap}")
            return 2
        cap = json.loads(snap.read_text(encoding="utf-8"))
        print(f"  replayed    : {cap['_source']['document_count']} documents "
              f"<- {snap.name} (captured {cap['_source']['captured_at']})")
    else:
        try:
            cap = fsr.capture()
        except Exception as exc:                              # noqa: BLE001
            print(f"\nFirestore read failed: {exc}")
            return 6
        snap = DATA / f"firestore_capture_{stamp:%Y-%m-%dT%H%M}.json"
        snap.write_text(json.dumps(cap, ensure_ascii=False, indent=1),
                        encoding="utf-8")
        print(f"  captured    : {cap['_source']['document_count']} documents "
              f"-> {snap.name}")
    docs = cap["documents"]

    # ---- revision detection (B.6, B.7)
    led_path = DATA / "ah_revision_ledger.json"
    ledger = (json.loads(led_path.read_text(encoding="utf-8"))
              if led_path.is_file() else {})
    revisions = detect_revisions(docs, ledger)
    hist = [r for r in revisions
            if r["change"] == "REVISED" and r.get("backdated")]
    print(f"  revisions   : {len(revisions)} change(s) since the last run, "
          f"{len(hist)} of them edits to a CLOSED date")
    for r in revisions[:12]:
        print(f"      {r['change']:12s} {r['document']:26s} "
              + (f"rows {r.get('rows_was')} -> {r.get('rows_now')}"
                 if r["change"] == "REVISED" else f"rows {r.get('rows', r.get('rows_was'))}"))
    if len(revisions) > 12:
        print(f"      ... and {len(revisions) - 12} more")

    if revisions:
        with (DATA / "ah_revision_audit.jsonl").open(
                "a", encoding="utf-8") as fh:
            for r in revisions:
                fh.write(json.dumps(
                    {"observed_at": stamp.isoformat(timespec="seconds"),
                     "snapshot": snap.name, "mode": "live" if a.live else "dry",
                     **r}, ensure_ascii=False) + "\n")
    save_ledger(docs, led_path)

    # ---- build the tabs from the capture just taken
    import subprocess
    # --also-date MUST be cleared. Its default is 2026-12-04, which is the
    # previous working day of 2026-12-07, so leaving it would build the same
    # date twice and double every row in both tabs (observed: 58 instead of 29).
    build = subprocess.run(
        [sys.executable, str(HERE / "build_ah_workbook_firestore.py"),
         "--work-date", work_date, "--also-date", ""],
        capture_output=True, text=True, cwd=str(PROJECT_DIR))
    if build.returncode:
        print(f"\nbuild failed rc={build.returncode}\n{build.stderr[-1200:]}")
        return 6
    print("  built       : "
          + "; ".join(l.strip() for l in build.stdout.splitlines()
                      if l.strip().startswith("TAB")))

    # ---- TARGET gate + refresh
    if not a.workbook:
        print("\nno --workbook given, so the target was not checked and "
              "nothing was refreshed.")
        print("DRY RUN COMPLETE. A dry run is not a deployment.")
        return 0

    session = sheets_session()
    ok_t, why_t = target_gate(session, a.workbook, tabs)
    print(f"  TARGET gate : {'open - ' + why_t if ok_t else 'SHUT'}")
    if not ok_t:
        print(f"\nREFUSED: {why_t}")
        return 5

    if not a.live:
        print("\nDRY RUN COMPLETE. Everything above was read-only: the "
              "capture, the build and the target check. Nothing was written "
              "to the workbook. A dry run is not a deployment.")
        return 0

    refresh = subprocess.run(
        [sys.executable, str(HERE / "publish_ah_workbook.py"),
         "--refresh", a.workbook], capture_output=True, text=True,
        cwd=str(PROJECT_DIR))
    if refresh.returncode:
        print(f"\nrefresh failed rc={refresh.returncode}\n"
              f"{refresh.stderr[-1200:]}")
        return 6

    # TAB 02's read-only zone, refreshed at 09:00 as well: overnight the
    # board moves, and a block still showing yesterday evening's open tasks
    # is worse than no block, because it reads as current. Confined to row
    # 53 and below by the module's own guard, so the lead's entry rows 3-52
    # are out of reach from here. A failure is reported, not fatal: the
    # morning reconciliation is this phase's real output.
    blk = subprocess.run(
        [sys.executable, str(HERE / "ah_queue_mywork_block.py"),
         "--apply", "--workbook", a.workbook], capture_output=True,
        text=True, cwd=str(PROJECT_DIR))
    _tail = (blk.stdout or "").strip().splitlines()
    print("my work block  : " + (_tail[-1] if _tail else "(no output)"))
    if blk.returncode:
        print(f"my work block  : FAILED rc={blk.returncode} - TAB 02's "
              f"read-only zone may be stale; the rest of this phase stands.")

    # ---- read-back verification (B.10 for the sheet half)
    r = session.get(f"{SHEETS_API}/{a.workbook}/values:batchGet"
                    f"?ranges={'&ranges='.join(f'%27{t}%27!A1:A200' for t in tabs)}",
                    timeout=90)
    counts = ([len([v for v in rng.get('values', []) if v and v[0]])
               for rng in r.json().get("valueRanges", [])]
              if r.status_code < 300 else [])
    print(f"  read-back   : rows per tab {counts}")
    print("\nLIVE REFRESH COMPLETE. Values only; no cell format, frozen row, "
          "filter, column width or validation rule was touched. The AH EOD "
          "Register, every employee's My Work sheet and every database were "
          "untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
