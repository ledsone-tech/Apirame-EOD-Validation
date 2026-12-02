"""Verify a BP reference's delivery to a v3 My Work sheet. READ ONLY.

    python 06_QA/verify_v3_delivery.py --team team20 --bp BP-710301
    python 06_QA/verify_v3_delivery.py --team team20 --staff 144 --bp BP-273198
    python 06_QA/verify_v3_delivery.py --team team20 --inventory

WHY THIS CAN EXIST AT ALL
-------------------------
A v3 sheet was thought to be unverifiable from here, because its `B4` is
the header word `Ref` rather than an `=IMPORTDATA(...)` formula, so there
is no formula to refresh and nothing to read back.

`B4` is not the whole story. **`B3` on a v3 sheet still holds that
employee's own feed URL** - the same `ph-sheet-feed` endpoint the v2
sheets import from. The v3 rows are *written* into the sheet by the
external writer instead of imported, but the feed behind them is still
there and still per-employee. So both halves of delivery are observable
without writing anything and without touching the database:

    FEED  - GET the URL in B3 and look for the reference
    SHEET - read the sheet's own Ref column and look for the reference

That maps onto the existing lifecycle exactly:

    reference in neither          -> V3_FEED_NOT_BUILT
    in the feed, not on the sheet -> FEED_PUBLISHED / SHEET_PENDING
    on the correct employee sheet -> DELIVERED
    on the WRONG employee's sheet -> MISROUTED  (never DELIVERED)

WHAT IT REFUSES TO DO
---------------------
* It never writes a cell. Not `B4`, not a header, not column A, J or K.
* It never writes to PostgreSQL, and needs no `mywork_feed_slot`
  privilege - which is exactly why it works while the v3 feed *rebuild*
  is blocked (see `11_Closure/sql/`).
* It never prints a feed key or a feed URL. A key identifies an employee's
  private feed; only its fingerprint is shown.
* It reports `SHEET_PENDING` rather than guessing. An absent reference is
  never read as "probably arriving".

The latency it prints is MEASURED between the two observations it made,
and is not a promise about any future task.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

TZ = ZoneInfo("Asia/Colombo")

#: Where the feed URL and the written Ref column live on a v3 sheet.
URL_CELL = "B3"
REF_COLUMN = "B"
REF_FIRST_ROW = 6           # row 4 is the header, row 5 is `BP-MSG`

V3_FEED_NOT_BUILT = "V3_FEED_NOT_BUILT"
FEED_PUBLISHED = "FEED_PUBLISHED"          # feed verified, sheet pending
DELIVERED = "DELIVERED"
MISROUTED = "MISROUTED"
UNREADABLE = "UNREADABLE"

BP_RE = re.compile(r"\bBP-\d+\b")


def fingerprint(text: str) -> str:
    """Eight hex characters, so two feeds can be told apart in a log
    without the value ever being written down."""
    return hashlib.md5((text or "").encode("utf-8")).hexdigest()[:8]


def fetch_feed(url: str, *, timeout: int = 30) -> tuple[str, str]:
    """`(body, note)`. Never raises, so one bad feed cannot end a sweep."""
    req = urllib.request.Request(url, headers={
        #: A generic client name on purpose: no employee, project or
        #: account detail belongs in a User-Agent.
        "User-Agent": "eod-validation-readonly/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace"), f"HTTP {resp.status}"
    except urllib.error.HTTPError as exc:
        return "", f"HTTP {exc.code}"
    except Exception as exc:                                # noqa: BLE001
        return "", f"{type(exc).__name__}: {str(exc)[:70]}"


def read_sheet(client, sheet_id: str) -> tuple[str, list[str], str]:
    """`(feed_url, refs_written_on_the_sheet, note)`, reading nothing else."""
    ws = client.open_by_key(sheet_id).sheet1
    url = (ws.get_values(f"{URL_CELL}:{URL_CELL}",
                         value_render_option="FORMULA") or [[""]])[0]
    url = (url[0] if url else "").strip()
    col = ws.get_values(f"{REF_COLUMN}{REF_FIRST_ROW}:{REF_COLUMN}2000") or []
    refs = [c.strip() for row in col for c in row
            if c and BP_RE.fullmatch(c.strip())]
    return url, refs, f"{len(refs)} ref(s) written"


def classify(bp: str, *, in_feed: bool, on_sheet: bool,
             on_other_sheet: list[int]) -> str:
    if on_other_sheet:
        return MISROUTED
    if on_sheet:
        return DELIVERED
    if in_feed:
        return FEED_PUBLISHED
    return V3_FEED_NOT_BUILT


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--team", default="team20")
    ap.add_argument("--bp", default=None,
                    help="the exact reference to look for, e.g. BP-710301")
    ap.add_argument("--staff", type=int, default=None,
                    help="only this employee; default is every member")
    ap.add_argument("--inventory", action="store_true",
                    help="report each sheet's shape without looking for a ref")
    args = ap.parse_args(argv)

    if args.bp and not BP_RE.fullmatch(args.bp.strip()):
        print(f"REFUSED: {args.bp!r} is not a BP reference.")
        return 2
    if not args.bp and not args.inventory:
        print("REFUSED: give --bp, or --inventory to describe the sheets.")
        return 2

    import google_credentials as gc
    from collector import team_profile as tp

    sources_file = tp.get_profile(args.team).sources_file
    if not sources_file.is_file():
        print(f"REFUSED: {sources_file.name} is not on this machine.")
        return 2
    members = json.loads(sources_file.read_text(encoding="utf-8"))["sources"]
    if args.staff is not None:
        members = [m for m in members if m["staff_id"] == args.staff]
        if not members:
            print(f"REFUSED: staff {args.staff} is not in {args.team}.")
            return 2

    client = gc.authorize()
    started = datetime.now(TZ)
    print(f"{args.team}  {len(members)} member(s)  "
          f"{started.isoformat(timespec='seconds')}")
    if args.bp:
        print(f"looking for {args.bp}\n")

    seen_feed: dict[int, bool] = {}
    seen_sheet: dict[int, bool] = {}
    rc = 0

    for m in members:
        staff = m["staff_id"]
        layout = m.get("mywork_layout", "?")
        try:
            url, refs, note = read_sheet(client, m["sheet_id"])
        except Exception as exc:                            # noqa: BLE001
            print(f"  staff {staff:4} {layout:24} {UNREADABLE}: "
                  f"{type(exc).__name__}: {str(exc)[:60]}")
            rc = max(rc, 1)
            continue

        body, http = ("", "not fetched")
        if url.startswith("http"):
            body, http = fetch_feed(url)
        feed_refs = set(BP_RE.findall(body))

        print(f"  staff {staff:4} {layout:24}")
        print(f"      feed   {fingerprint(url)}  {http}  "
              f"{len(feed_refs)} ref(s)")
        #: On a v2 sheet the references are IMPORTDATA output, not written
        #: cells, so a written-ref count of 0 is correct and says nothing
        #: about delivery. v2 is verified by `collector.sheet_refresh` and
        #: its own read-back; this tool is for the written v3 layout.
        if str(layout).startswith("v2"):
            print(f"      sheet  {note} - v2 IMPORTS its rows, so 0 written "
                  f"is expected here, not a fault (v2 is verified by "
                  f"sheet_refresh)")
        else:
            print(f"      sheet  {note}")
        if args.bp:
            seen_feed[staff] = args.bp in feed_refs
            seen_sheet[staff] = args.bp in set(refs)

    if not args.bp:
        return rc

    target = args.staff
    print()
    for m in members:
        staff = m["staff_id"]
        if staff not in seen_sheet:
            continue
        others = [s for s, hit in seen_sheet.items() if hit and s != staff]
        if target is not None and staff != target:
            continue
        state = classify(args.bp,
                         in_feed=seen_feed.get(staff, False),
                         on_sheet=seen_sheet.get(staff, False),
                         on_other_sheet=others if staff == target else [])
        print(f"  staff {staff:4} -> {state}")
        if state == MISROUTED:
            print(f"      {args.bp} is on staff {others}'s sheet, not this "
                  f"one. NOT delivered.")
            rc = max(rc, 1)
        elif state == FEED_PUBLISHED:
            print(f"      in the feed, not yet written to the sheet. The "
                  f"external v3 writer has not pushed it; this is "
                  f"SHEET_PENDING, not DELIVERED.")
        elif state == V3_FEED_NOT_BUILT:
            print(f"      not in this employee's feed at all.")

    wrong = [s for s, hit in seen_sheet.items()
             if hit and target is not None and s != target]
    if wrong:
        print(f"\n  MISROUTING: {args.bp} appears on staff {wrong}")
        rc = max(rc, 1)

    took = (datetime.now(TZ) - started).total_seconds()
    print(f"\nobserved in {took:.1f}s. These are two readings at one moment, "
          f"not a delivery guarantee.")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
