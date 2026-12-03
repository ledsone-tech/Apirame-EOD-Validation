"""
Build the "Team 18 Sheet Links" reference tab: one clickable link per
employee, from the authorised registry.

    python automation/build_sheet_links_tab.py              # dry run
    python automation/build_sheet_links_tab.py --apply

Why a tab of its own
--------------------
A sixteenth column was added to `09-00 Assignment QA` by hand. That tab has
an approved fifteen-column contract and the checkpoint rewrites its whole
width every morning, so anything added beside it is erased on the next run.
This tab is nobody's output: no checkpoint writes it, so it survives every
09:00 and 15:00 run, and it is the permanent home for the links.

Where the URLs come from
------------------------
`config/team18_mywork_sources.json` only - the same registry the checkpoint
reads to collect the feeds. No URL is composed, guessed or typed here.

What "verified" means, and does not
-----------------------------------
The status column says what was actually tested, which is only this: whether
**the automation's own Google identity** can open the file and find a task
table. That is not the employee's access. The automation runs as a different
account, so a sheet it can read may still be unreachable for the person whose
work it holds, and this tab never claims otherwise - the status wording and
the header note both say so.

Nothing here touches an employee's sheet (it opens them read-only, values
only), and nothing changes a sharing permission.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

SL = ZoneInfo("Asia/Colombo")

TAB = "Team 18 Sheet Links"
SOURCES = ROOT / "config" / "team18_mywork_sources.json"
SHEET_URL = "https://docs.google.com/spreadsheets/d/{id}/edit"

#: The active team. Team 18 until `set_team` says otherwise.
TEAM_KEY = "team18"
TEAM_LABEL = "Team 18"


def set_team(key: str | None):
    """Point this module at one team's registry and its own links tab.

    The tab NAME is per team, because the workbook copies were renamed
    `<Team> Sheet Links` - writing "Team 18 Sheet Links" into Jasmini's
    book would both create a stray tab and label another team's links
    with Team 18's name.
    """
    global TEAM_KEY, TEAM_LABEL, TAB, SOURCES
    from collector import team_profile as tp

    profile = tp.get_profile(key)
    TEAM_KEY = profile.key
    if profile.key == tp.DEFAULT_TEAM_KEY:
        TEAM_LABEL, TAB = "Team 18", "Team 18 Sheet Links"
    else:
        reg = json.loads(profile.sources_file.read_text(encoding="utf-8"))
        # the display name without the "(PH team NN)" suffix
        TEAM_LABEL = profile.display_name.split(" (PH team")[0]
        TAB = "%s Sheet Links" % TEAM_LABEL
        _ = reg          # read to fail early if the registry is unreadable
    SOURCES = profile.sources_file
    if not SOURCES.is_file():
        raise RuntimeError(
            f"{profile.display_name}: registry not found: {SOURCES}")
    return TEAM_KEY

HEADERS = ["Employee Name", "Staff ID", "Team", "My Work Sheet Link",
           "Access / Verification Status", "Last Verified At"]

BANNER = ("Yarl PH - {team} | {tab} | reference tab, not a report | "
          "links from {registry} | checked {when}")

NOTE = ("The status column reports ONE thing: whether the automation's own "
        "Google identity could open the file and find a task table. That is "
        "NOT the employee's access - the automation runs as a different "
        "account, so a sheet it can read may still be unreachable for the "
        "person whose work it holds. Employee access has not been tested "
        "and is not claimed. No checkpoint writes this tab, so it survives "
        "the 09:00 and 15:00 runs.")

# Status values. None of them says an employee can reach their sheet.
OK_READ = "AUTOMATION CAN READ - employee access NOT tested"
#: The file opens but the feed has not put a table in it. The read state
#: matters: LOADING is IMPORTDATA still fetching (seen on three of the five
#: sheets at 11:10 on 2026-11-17 while all five were fine at 09:10), EMPTY
#: is a rendered but empty feed, LAYOUT_CHANGED is a feed whose columns
#: moved. Reporting them as one "no task table" hid which.
OK_NO_TABLE = ("AUTOMATION CAN OPEN but the feed has not rendered a task "
               "table ({state}: {detail}) - employee access NOT tested")
CANNOT_OPEN = "AUTOMATION CANNOT OPEN: {reason}"


def load_sources() -> list[dict]:
    if not SOURCES.is_file():
        raise RuntimeError(f"registry not found: {SOURCES}")
    return json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]


def team_label() -> str:
    raw = json.loads(SOURCES.read_text(encoding="utf-8"))
    return f"Team {raw.get('team_id', 18)}"


def probe(client, source: dict) -> str:
    """Open one employee sheet read-only and report what came back."""
    from collector import live_team18 as live
    from collector import mywork_sheet as mw
    try:
        book = client.open_by_key(source["sheet_id"])
        worksheets = book.worksheets()
        last = None
        for ws in worksheets:
            parsed = mw.parse_csv(live.values_to_csv(ws.get_all_values()),
                                  staff_id=source["staff_id"],
                                  employee=source["employee"],
                                  source_sheet_id=source["sheet_id"])
            if parsed.read_state == mw.READ_OK:
                return f"{OK_READ} ({len(parsed.tasks)} task rows read)"
            last = parsed
        return OK_NO_TABLE.format(
            state=getattr(last, "read_state", "UNKNOWN"),
            detail=(getattr(last, "detail", "") or "")[:90])
    except Exception as exc:                            # noqa: BLE001
        return CANNOT_OPEN.format(
            reason=f"{type(exc).__name__}: {str(exc)[:120]}")


def build_rows(client, sources: list[dict], *, when: datetime,
               probe_access: bool = True) -> list[list]:
    team = team_label()
    stamp = when.isoformat(timespec="seconds")
    rows = []
    for s in sorted(sources, key=lambda x: x["staff_id"]):
        url = SHEET_URL.format(id=s["sheet_id"])
        status = probe(client, s) if probe_access else "NOT CHECKED"
        rows.append([
            s["employee"], s["staff_id"], team,
            # A native hyperlink, so the cell is clickable and the raw id is
            # not what the reader has to look at.
            f'=HYPERLINK("{url}","Open {s["employee"]}\'s My Work sheet")',
            status, stamp,
        ])
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sheet-id", default=None)
    ap.add_argument("--no-probe", action="store_true",
                    help="do not open the employee sheets; status reads "
                         "NOT CHECKED")
    ap.add_argument("--team", default=None,
                    help="a collector.team_profile key: team18 (default), "
                         "team19, team22 or team23.")
    args = ap.parse_args(argv)

    import google_credentials as gc
    import run_live_checkpoint as runner

    try:
        key = set_team(args.team)
        # the destination workbook comes from the SAME team
        runner.set_team(args.team)
    except Exception as exc:                            # noqa: BLE001
        print(f"blocked: {exc}")
        return 2
    print(f"team     : {key}")

    sources = load_sources()
    sheet_id = runner.operational_sheet_id(args.sheet_id)
    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    now = datetime.now(SL)

    existing = [ws.title for ws in book.worksheets()]
    print(f"workbook : {book.title}")
    print(f"tab      : {TAB} "
          f"({'exists, will be refreshed' if TAB in existing else 'new'})")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print(f"registry : {SOURCES.name}, {len(sources)} employees")
    print()

    # A name clash with a tab the automation writes would mean the
    # checkpoint erased this one every morning.
    reserved = {runner.TAB_QA, runner.TAB_TODAY, runner.TAB_UPDATES,
                runner.TAB_EOD, runner.TAB_ESC, runner.TAB_ARCHIVE,
                runner.TAB_QUEUE}
    if TAB in reserved:
        print(f"REFUSED: {TAB!r} is a tab the checkpoint writes.")
        return 2
    print(f"name clash with an automation tab: no "
          f"({len(reserved)} reserved names checked)")

    rows = build_rows(client, sources, when=now,
                      probe_access=not args.no_probe)
    for r in rows:
        print(f"  {r[0][:24]:<24} {r[1]:>4}  {r[4][:72]}")

    if not args.apply:
        print("\nNothing was sent.")
        return 0

    width = len(HEADERS)
    payload = [[BANNER.format(tab=TAB, team=TEAM_LABEL,
                              registry="config/" + SOURCES.name,
                              when=now.isoformat(timespec="seconds"))]
               + [""] * (width - 1),
               [NOTE] + [""] * (width - 1),
               [""] * width,
               list(HEADERS)] + rows
    if TAB in existing:
        ws = book.worksheet(TAB)
    else:
        ws = book.add_worksheet(title=TAB, rows=40, cols=width + 2)
    runner.retry(lambda: ws.batch_clear(
        [f"A1:{chr(64 + width + 2)}{max(len(payload) + 20, 40)}"]))
    # USER_ENTERED so the HYPERLINK formula is a link, not text.
    runner.retry(lambda: ws.update(payload, "A1",
                                   value_input_option="USER_ENTERED"))

    # -- read back ---------------------------------------------------------
    got = runner.retry(lambda: ws.get_all_values())
    formulas = runner.retry(
        lambda: ws.get_values(f"D5:D{4 + len(rows)}",
                              value_render_option="FORMULA"))
    print()
    print(f"wrote {len(rows)} rows to {TAB!r}")
    ok_links = sum(1 for f in formulas
                   if f and f[0].startswith("=HYPERLINK("))
    print(f"clickable links read back : {ok_links} of {len(rows)}")
    ids_in_sheet = sum(1 for f in formulas if f and any(
        s["sheet_id"] in f[0] for s in sources))
    print(f"links carrying a registry id: {ids_in_sheet} of {len(rows)}")
    print(f"header row read back      : "
          f"{got[3][:len(HEADERS)] == HEADERS}")

    try:
        import style_team18_workbook as style
        out = style.style_workbook(book, tabs=[TAB], apply=True,
                                   log=lambda *a: None)
        print(f"formatting applied        : {out['requests']} requests")
    except Exception as exc:                            # noqa: BLE001
        print(f"formatting                : FAILED "
              f"{type(exc).__name__}: {str(exc)[:120]}")
    return 0 if ok_links == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
