"""One read, one report. The layer a view calls, and the only one it needs.

Django-free on purpose, so the behaviour a reader of the page depends on can
be tested without starting a web framework or a database.

The business day
----------------
Asia/Colombo, always - the source works in Asia/Colombo and the host Django
app is configured `TIME_ZONE = 'UTC'`, which is 5h30m away. A module that
took "today" from the host's clock would show yesterday's page for the first
five and a half hours of every day, and would have done so silently. So the
timezone is named here and never inherited.

The snapshot behind each day lands at about 15:10 Asia/Colombo, so today's
row does not exist until the afternoon. That is reported as what it is - the
source holds no row for that date yet, and the newest day it does hold is
shown beside it - never as a day on which nobody did anything.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import access, alignment, contracts, source

BUSINESS_TZ = ZoneInfo("Asia/Colombo")

#: Roughly when the daily snapshot lands, Asia/Colombo. Used only to explain
#: an absent row for today - never to judge anyone, and never as a deadline.
SNAPSHOT_HOUR = 15


def today():
    """The business date, in Asia/Colombo."""
    return datetime.now(BUSINESS_TZ).date()


def parse_day(raw, *, fallback=None):
    """A date from a URL, or the fallback. A bad value is never fatal.

    Returns `(day, note)`. `note` is empty unless the input was unusable, in
    which case it says so - a mistyped date must not silently show a
    different day's figures as though they were the ones asked for.
    """
    fallback = fallback or today()
    if not raw:
        return fallback, ""
    try:
        return datetime.strptime(str(raw).strip(), "%Y-%m-%d").date(), ""
    except ValueError:
        return fallback, (
            f"'{raw}' is not a date in YYYY-MM-DD form, so {fallback} is "
            f"shown instead.")


def before_todays_snapshot(day, now=None) -> bool:
    """True when `day` is today and the snapshot has not landed yet."""
    now = now or datetime.now(BUSINESS_TZ)
    return day == now.date() and now.hour < SNAPSHOT_HOUR


def landing_day(reports, requested_day):
    """The day a visitor who asked for no day should land on.

    Why this exists
    ---------------
    The overview defaulted to today, and today's snapshot lands at about
    15:10 Asia/Colombo. So from midnight until mid-afternoon - more than
    fifteen hours of every working day - the landing page showed every
    department with no figures at all, under five caveat banners. The page
    was telling the exact truth and was useless: the reader's next question
    is always "then what DID happen", and they had to find the date picker
    to ask it.

    Returns ``(day, note)``. The day is unchanged unless **every** visible
    department holds no row for the requested day and at least one of them
    holds a newer or older day that does.

    Two things it deliberately will not do:

    * **It only applies when the caller asked for no day at all.** The
      decision is the view's, not this function's, but it is the reason this
      takes `requested_day` rather than reading the clock: somebody who
      explicitly asks for today gets today's honest empty state, because
      `parse_day` already promises that a requested day is never silently
      swapped for another.
    * **It never moves the day when some department has rows.** A partial
      reading is a real reading, and jumping off it would hide the
      departments that did report.
    """
    if not reports:
        return requested_day, ""
    if any(r.rows for r in reports):
        return requested_day, ""

    held = [r.source_max_day for r in reports if r.source_max_day]
    if not held:
        return requested_day, ""

    best = max(held)
    if best == requested_day:
        return requested_day, ""

    return best, (
        f"No department holds a row for {requested_day} yet, so the most "
        f"recent day the source does hold is shown instead: {best}. Today's "
        f"snapshot lands at about {SNAPSHOT_HOUR}:10 Asia/Colombo. This is a "
        f"different day's figures, not today's - use the date picker above "
        f"to ask for another.")


def department_report(dept, day, *, dsn=None, connect=None, scope=None):
    """Read one department and build its tab."""
    rows_reading, latest_reading = source.read_department(
        dept, day, dsn=dsn, connect=connect)

    latest_row = latest_reading.rows[0] if latest_reading.rows else {}

    report = alignment.build_report(
        dept,
        day=day,
        rows=rows_reading.rows,
        source_state=rows_reading.state,
        source_error=rows_reading.error,
        source_max_day=latest_row.get("max_day"),
        snapshot_at=latest_row.get("max_snapshot"),
    )

    if scope is not None and report.rows:
        kept = access.filter_rows(scope, report.rows)
        report = _replace_rows(report, kept)

    return report


def _replace_rows(report, rows):
    """A new report with `rows`, or an unavailable one when none survived.

    Narrowing to nothing is not the same as the source holding nothing, so it
    gets its own reason rather than borrowing the empty-source one.
    """
    from dataclasses import replace

    if rows:
        return replace(report, rows=tuple(rows))
    return replace(
        report, rows=(),
        unavailable_reason=(
            "Your access covers no row in this department for this day. "
            "That is an access limit, not a statement about the work."))


def overview(scope, day, *, dsn=None, connect=None):
    """Every department this user may open, with the estate-level caveats.

    Returns `(reports, notes)`. `notes` are statements about the reading
    itself - what is unmapped, what is stale, what could not be reached - and
    they belong on the page, because a reader who cannot see them will take
    the tables at face value.
    """
    reports = [department_report(d, day, dsn=dsn, connect=connect, scope=scope)
               for d in access.visible_departments(scope)]

    notes = []
    if not reports:
        notes.append(
            "You have access to no department. Access is granted in the "
            "module's access file; the default is deny.")

    unmapped = [r.label for r in reports
                if r.mapping_status == contracts.UNMAPPED]
    if unmapped:
        notes.append(
            f"No source is mapped for: {', '.join(unmapped)}. Those tabs show "
            f"no figures at all, and what is needed to map them is on each.")

    provisional = [r.label for r in reports
                   if r.mapping_status == contracts.PROVISIONAL]
    if provisional:
        notes.append(
            f"Provisional mapping, not confirmed by a lead: "
            f"{', '.join(provisional)}. The figures are the source's own, but "
            f"whether that department is the same population as the team of "
            f"that name has not been signed off.")

    unreachable = [r.label for r in reports
                   if not r.is_available
                   and r.mapping_status != contracts.UNMAPPED]
    if unreachable:
        notes.append(
            f"The source did not answer for: {', '.join(unreachable)}. No "
            f"figures are shown for them - an empty table would read as a "
            f"quiet day, which is not what happened.")

    stale = []
    for r in reports:
        gap = alignment.staleness_days(day, r.source_max_day)
        if isinstance(gap, int) and gap > 0:
            stale.append(f"{r.label} ({gap}d behind)")
    if stale:
        notes.append(
            f"The source's newest row is older than the day shown for: "
            f"{', '.join(stale)}.")

    if before_todays_snapshot(day):
        notes.append(
            f"Today's snapshot lands at about {SNAPSHOT_HOUR}:10 Asia/"
            f"Colombo and has not run yet, so today's rows do not exist "
            f"yet. This is not a gap in anyone's work.")

    notes.append(
        "No PASS, score or rank is issued anywhere on these pages: no BLOS "
        "threshold for EOD validation has been approved. Every validation "
        "result reads NOT VERIFIED by design.")

    return reports, notes


def recent_days(day, count=7):
    """The day picker's options: `day` and the days before it."""
    return [day - timedelta(days=i) for i in range(count)]
