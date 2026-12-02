"""Force an employee's My Work sheet to re-fetch its feed, and prove it did.

WHY THIS EXISTS
---------------
`fn_task_submit` puts a task in `person_board_post`; the employee sees it
only after two further things happen, neither of which the publisher
controls:

    1. `staging_ai.fn_job_person_sheet_feed_v2(<staff id>)` rebuilds that
       person's CSV and pushes it to Supabase. The scheduled job
       PERSON_SHEET_FEED does 20 people per 5-minute pass, so each person
       is rebuilt about every 30 minutes.
    2. the sheet's own `=IMPORTDATA(B3&"&r=<stamp>")` in B4 re-fetches it.
       Google caches an IMPORTDATA result and refreshes it on its own
       schedule; changing the formula's text is what makes it re-fetch now.

Verified on Prasath's sheet (staff 216) on 2026-12-02 at 14:20 Asia/Colombo:

    B3 = https://<host>/functions/v1/ph-sheet-feed?k=<feed key>
    B4 = =IMPORTDATA(B3&"&r=20261202133701")

So the whole refresh is: rewrite the digits of `r`. That is the only cell
this module ever writes, and it writes it only when the formula it finds is
exactly that shape and B3 carries the feed key the database says belongs to
that employee. Anything else is REFUSED - a sheet whose formula we do not
recognise is somebody's layout, not ours to rewrite.

WHAT IT NEVER TOUCHES
---------------------
Columns A, J, K and every other employee-entered cell. The plan carries one
cell address and one formula string; there is no code path here that can
write anywhere else.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

SL = ZoneInfo("Asia/Colombo")

#: Where the two cells live on a My Work sheet. Positions, not business
#: values: they are the sheet's own structure, read back and checked before
#: anything is written.
URL_CELL = "B3"
FORMULA_CELL = "B4"

#: The cache-busting parameter already present in the live formula.
PARAM = "r"

#: The feed endpoint a My Work sheet is allowed to point at. A formula whose
#: B3 points anywhere else is refused rather than refreshed.
FEED_PATH = "/functions/v1/ph-sheet-feed"

#: How hard to look for the task after the refresh. These are bounds on
#: waiting for Google, not business rules, and they are overridable so that
#: a caller (or a test) is never waiting on a constant. Recorded in
#: CONTRACT.md under the names they would carry in BLOS.
DEFAULTS = {
    "sheet_refresh_read_attempts": 6,
    "sheet_refresh_read_pause_seconds": 10,
}

# --- outcomes -------------------------------------------------------------
READY = "READY"                  # a new formula is ready to write
ALREADY_FRESH = "ALREADY_FRESH"  # the stamp we would write is already there
REFUSED = "REFUSED"              # the formula or the URL is not ours

#: Delivery states this module can produce, in order. `TASK_SAVED` and
#: `DELIVERY_FAILED` come from the caller; the three in the middle are this
#: module's own.
TASK_SAVED = "TASK_SAVED"
FEED_UPDATED = "FEED_UPDATED"
SHEET_REFRESH_PENDING = "SHEET_REFRESH_PENDING"
DELIVERED = "DELIVERED"
DELIVERY_FAILED = "DELIVERY_FAILED"

_FORMULA = re.compile(
    r"""^\s*=\s*IMPORTDATA\(\s*          # =IMPORTDATA(
        (?P<cell>\$?[A-Z]{1,3}\$?\d{1,7})  # the cell holding the URL
        \s*&\s*(?P<q>["'])&(?P<param>[A-Za-z_]+)=(?P<stamp>[^"']*)(?P=q)
        \s*\)\s*$""",
    re.I | re.X)


def stamp_now(now: datetime | None = None) -> str:
    """The cache-buster value: the live sheet's own format, to the second."""
    return (now or datetime.now(SL)).strftime("%Y%m%d%H%M%S")


@dataclass
class RefreshPlan:
    state: str
    reason: str
    cell: str = FORMULA_CELL
    old_formula: str = ""
    new_formula: str | None = None
    stamp: str = ""
    param: str = ""

    @property
    def writes(self) -> bool:
        return self.state == READY and bool(self.new_formula)


def plan_refresh(formula: str, *, url_cell_value: str, feed_key: str,
                 stamp: str, url_cell: str = URL_CELL) -> RefreshPlan:
    """Decide whether B4 may be rewritten, and to what.

    `feed_key` is the employee's own key from `staging_ai.ph_sheet_link`.
    It must already be in B3, which is what ties the sheet being refreshed
    to the employee whose task was published - the same check that stops a
    task being confirmed against somebody else's sheet.
    """
    raw = (formula or "").strip()
    if not raw:
        return RefreshPlan(REFUSED, f"{FORMULA_CELL} is empty: there is no "
                                    f"IMPORTDATA formula to refresh")

    m = _FORMULA.match(raw)
    if not m:
        return RefreshPlan(
            REFUSED,
            f"{FORMULA_CELL} is not the expected "
            f"=IMPORTDATA({url_cell}&\"&{PARAM}=<stamp>\") shape, so it "
            f"will not be rewritten", old_formula=raw)

    cell = m.group("cell").replace("$", "").upper()
    if cell != url_cell.upper():
        return RefreshPlan(
            REFUSED,
            f"{FORMULA_CELL} reads its URL from {cell}, not {url_cell}",
            old_formula=raw)

    url = (url_cell_value or "").strip()
    if FEED_PATH not in url:
        return RefreshPlan(
            REFUSED,
            f"{url_cell} does not hold a {FEED_PATH} URL", old_formula=raw)
    if not feed_key or f"k={feed_key}" not in url:
        return RefreshPlan(
            REFUSED,
            f"{url_cell} does not carry this employee's own feed key from "
            f"ph_sheet_link, so this is not their sheet", old_formula=raw)

    param, old_stamp = m.group("param"), m.group("stamp")
    if old_stamp == stamp:
        return RefreshPlan(
            ALREADY_FRESH,
            f"{FORMULA_CELL} already carries {param}={stamp}; nothing to "
            f"write", old_formula=raw, stamp=stamp, param=param)

    start, end = m.span("stamp")
    new = raw[:start] + stamp + raw[end:]
    return RefreshPlan(
        READY,
        f"{param} moves from {old_stamp or '(empty)'} to {stamp}, which "
        f"makes IMPORTDATA fetch the feed again",
        old_formula=raw, new_formula=new, stamp=stamp, param=param)


@dataclass
class DeliveryAttempt:
    """What a refresh-and-read-back actually did. Evidence, not a claim."""

    state: str
    reason: str
    bp_ref: str = ""
    staff_id: int | None = None
    plan: RefreshPlan | None = None
    reads: int = 0
    refs_seen: tuple = ()
    at: str = ""
    notes: list = field(default_factory=list)

    @property
    def delivered(self) -> bool:
        return self.state == DELIVERED


def refresh_and_confirm(*, bp_ref: str, staff_id: int, feed_key: str,
                        read_formula, write_formula, read_sheet,
                        build_feed=None, attempts: int | None = None,
                        pause_seconds: float | None = None,
                        sleep=None, now: datetime | None = None
                        ) -> DeliveryAttempt:
    """Rebuild the feed, make the sheet re-fetch it, then read the sheet.

    Every outside effect is injected, so this function holds the order and
    the judgement and nothing else:

        read_formula()   -> (B4 formula, B3 value)
        write_formula(cell, formula)
        read_sheet()     -> collector.mywork_sheet.MyWorkSheet
        build_feed()     -> str, the database's own answer (optional)

    `DELIVERED` is returned only when `bp_ref` was read back from a sheet
    that belongs to `staff_id`. A sheet that stays stale is
    `SHEET_REFRESH_PENDING`, not a failure: the task is saved and the feed
    is published, and Google will fetch it. `DELIVERY_FAILED` is for a
    concrete fault - the wrong employee's sheet, or an error.
    """
    import time as _time
    sleep = sleep or _time.sleep
    attempts = int(attempts or DEFAULTS["sheet_refresh_read_attempts"])
    pause = float(pause_seconds
                  if pause_seconds is not None
                  else DEFAULTS["sheet_refresh_read_pause_seconds"])
    at = (now or datetime.now(SL)).isoformat(timespec="seconds")
    notes: list = []
    state = TASK_SAVED

    if build_feed is not None:
        try:
            notes.append(f"feed build: {str(build_feed()).strip()[:200]}")
            state = FEED_UPDATED
        except Exception as exc:                            # noqa: BLE001
            return DeliveryAttempt(
                DELIVERY_FAILED,
                f"the feed builder failed for staff {staff_id}: {exc}",
                bp_ref, staff_id, None, 0, (), at, notes)

    try:
        formula, url_value = read_formula()
    except Exception as exc:                                # noqa: BLE001
        return DeliveryAttempt(
            DELIVERY_FAILED, f"{FORMULA_CELL} could not be read: {exc}",
            bp_ref, staff_id, None, 0, (), at, notes)

    p = plan_refresh(formula, url_cell_value=url_value, feed_key=feed_key,
                     stamp=stamp_now(now))
    notes.append(f"{p.state}: {p.reason}")
    if p.writes:
        try:
            write_formula(p.cell, p.new_formula)
            state = SHEET_REFRESH_PENDING
        except Exception as exc:                            # noqa: BLE001
            return DeliveryAttempt(
                DELIVERY_FAILED,
                f"{p.cell} could not be written: {exc}",
                bp_ref, staff_id, p, 0, (), at, notes)
    elif p.state == ALREADY_FRESH:
        state = SHEET_REFRESH_PENDING

    reads = 0
    refs: tuple = ()
    for i in range(max(1, attempts)):
        try:
            sheet = read_sheet()
        except Exception as exc:                            # noqa: BLE001
            notes.append(f"read {i + 1} failed: {exc}")     # transient
            if i + 1 < attempts:
                sleep(pause)
            continue
        reads += 1
        if sheet is None:
            notes.append(f"read {i + 1}: no sheet for staff {staff_id}")
        elif int(sheet.staff_id) != int(staff_id):
            return DeliveryAttempt(
                DELIVERY_FAILED,
                f"the sheet read belongs to staff {sheet.staff_id}, not "
                f"{staff_id}", bp_ref, staff_id, p, reads, (), at, notes)
        elif not sheet.usable:
            notes.append(f"read {i + 1}: {sheet.read_state} - {sheet.detail}")
        else:
            refs = tuple(sorted(sheet.by_ref()))
            if bp_ref in sheet.by_ref():
                row = sheet.by_ref()[bp_ref].row_number
                return DeliveryAttempt(
                    DELIVERED,
                    f"{bp_ref} was read back from staff {staff_id}'s own My "
                    f"Work sheet at row {row} after {reads} read(s)",
                    bp_ref, staff_id, p, reads, refs, at, notes)
            notes.append(f"read {i + 1}: {len(refs)} refs, {bp_ref} absent")
        if i + 1 < attempts:
            sleep(pause)

    return DeliveryAttempt(
        SHEET_REFRESH_PENDING,
        f"{bp_ref} was not on staff {staff_id}'s sheet within {reads} "
        f"read(s). The task is saved and the feed was rebuilt; Google had "
        f"not served the new feed yet. This is not a failed delivery.",
        bp_ref, staff_id, p, reads, refs, at, notes)
