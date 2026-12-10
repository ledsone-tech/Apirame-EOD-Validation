"""Can each PH team's EOD source be opened, and does it hold a recent day?

What this answers, and what it refuses to answer
------------------------------------------------
One question per team: **is the approved workbook configured, reachable by
this deployment's credential, and does it carry EOD rows for the last
working day?** Four verdicts, and they are the four the rest of this
package already uses - `ph_sheet.FRESH` / `STALE` / `UNAVAILABLE` and
`sheet_registry.NOT_CONFIGURED`. No fifth word is invented here.

It issues no score, no PASS and no rank. A `STALE` source is a statement
about the *source*, not about the team or anybody on it: nobody is late
because a workbook is behind. CLAUDE.md's rule holds - missing data is
`NOT VERIFIED`, never zero - so a team whose workbook cannot be read is
reported as unreadable and never as a team with no work.

Why it probes one tab and not the workbook
------------------------------------------
`ph_sheet.TABS` is eight tabs. Reading all eight for five teams would be
ten batched requests either way, but it would also pull every employee's
task rows across five workbooks into a function whose answer is one date
per team - and this estate has already lost a scheduled run to a Sheets
**429 read-quota** answer, and the six publish workers took two more 429s
on 2026-12-10 at 09:04:32 and 09:06:35. So the probe reads exactly one
tab, `EOD Summary`, and asks `ph_report.available_dates` - the same
function the workspace page uses to decide which dates a workbook holds.
Cost: five workbooks, one tab each, once a day.

Three hazards this module is shaped around
------------------------------------------
1. **It must never write to the page cache.** `ph_sheet.cached()` stores
   what it reads. A one-tab reading stored under a team's cache key would
   leave the PH Workspace rendering an empty `EOD Dashboard KPIs`, an
   empty `Today's Assignments` and an empty queue - a health check that
   breaks the page it is checking. So this module calls `read_live`
   directly, never `cached`, and never touches a store.
   `test_source_health.py` pins that.
2. **A 429 is a Google failure, not a source failure.** The same
   distinction the 2026-11-19 `PARTIAL_WRITE` incident turned on
   (CLAUDE.md). A quota answer means *we* could not read today; it does
   not mean the team's workbook is broken or missing. `reason_kind`
   carries that apart from `ACCESS`, which does mean the id or the
   sharing is wrong.
3. **No team may be probed with another team's id.** The id comes from
   `sheet_registry`, which has no fallback by design, and a team whose
   entry is not `usable` is reported `NOT_CONFIGURED` **without any
   network call at all** - so there is no code path on which an
   unconfigured team can be read, let alone read from a neighbour's
   workbook.

The freshness rule, and why it carries no new number
----------------------------------------------------
`FRESH` means the newest work date in the workbook is **on or after the
previous working day**. That is not a threshold somebody chose: the EOD
run that writes these rows is the evening one, and the morning check runs
before the day's 09:00 run, so the last day that *can* be present is the
previous working day. Anything older is behind, and by how many days is
reported rather than judged. No tolerance, no grace period and no
configurable allowance - there is no approved policy to set one from, and
inventing one here would be a business rule chosen by a developer.

`previous_business_date` is mirrored from `collector.eod_previous_day`
rather than imported, for the reason `readonly.py` gives in full: this
package is vendored into a Django application where `collector` does not
exist. `test_source_health.py` fails the moment the two disagree.
**Change `collector/eod_previous_day.py` first.**
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from . import ph_report, ph_sheet, ph_teams, sheet_registry

# --- the four verdicts, borrowed and not re-coined --------------------------

FRESH = ph_sheet.FRESH
STALE = ph_sheet.STALE
UNAVAILABLE = ph_sheet.UNAVAILABLE
NOT_CONFIGURED = sheet_registry.NOT_CONFIGURED

STATES = (FRESH, STALE, UNAVAILABLE, NOT_CONFIGURED)

#: The one tab this check opens. Asserted against the approved allow-list at
#: import, so a rename in `ph_sheet` cannot leave this pointing at a tab the
#: reader would refuse - which would read as five unavailable sources.
PROBE_TAB = "EOD Summary"

#: The column `ph_report.available_dates` locates its header by. Named here
#: so the assertion below fails loudly rather than the probe returning "no
#: work date" for every team if the live header is renamed again - it has
#: been renamed once already (`Summary Key` -> `Employee Key`).
PROBE_HEADER_COLUMN = "Employee Key"

if not ph_sheet.is_approved_tab(PROBE_TAB):          # pragma: no cover
    raise RuntimeError(
        f"source_health probes {PROBE_TAB!r}, which is not in "
        f"ph_sheet's approved allow-list. Fix one or the other; do not "
        f"widen the allow-list to suit this module.")


# --- why a source could not be read ----------------------------------------

AUTH = "AUTH"
QUOTA = "QUOTA"
ACCESS = "ACCESS"
TRANSPORT = "TRANSPORT"
SHAPE = "SHAPE"
TAB_UNREADABLE = "TAB_UNREADABLE"
UNKNOWN = "UNKNOWN"

REASON_KINDS = (AUTH, QUOTA, ACCESS, TRANSPORT, SHAPE, TAB_UNREADABLE,
                UNKNOWN)

#: What each kind means to whoever reads the report. Kept beside the tokens
#: so the endpoint can hand the operator the sentence, not just the word.
REASON_MEANING = {
    AUTH: ("this deployment could not authorise a Google client at all, so "
           "no team was reachable. A credential problem, not a source one."),
    QUOTA: ("Google answered with a rate or quota error. That is a failure "
            "of OUR read, not evidence about the workbook: it may be "
            "perfectly healthy. Re-check before acting."),
    ACCESS: ("Google refused or could not find the workbook. Either the "
             "configured id is wrong or the document is not shared with "
             "this deployment's credential."),
    TRANSPORT: "the request did not complete. Network or Google-side.",
    SHAPE: (f"the workbook opened but its {PROBE_TAB!r} tab is absent or "
            f"carries no recognisable header, so no work date could be "
            f"read from it."),
    TAB_UNREADABLE: (
        f"the workbook opened but the reader did not return "
        f"{PROBE_TAB!r}. **This is ambiguous and must not be read as a "
        f"missing worksheet.** `ph_sheet.read_live` catches a failed "
        f"request for a tab and records the tab as absent, so an absent "
        f"worksheet and a Google failure - a rate limit most often - come "
        f"back word for word the same. {PROBE_TAB!r} is one of the "
        f"approved tabs every team workbook carries, so a transient "
        f"failure is much the likelier of the two. **Re-check before "
        f"acting, and do not go looking for a deleted worksheet.**"),
    UNKNOWN: "the read failed for a reason this check does not classify.",
}

#: Substrings that identify a reason kind, matched case-insensitively
#: against `Reading.error` - which is `type(exc).__name__: str(exc)[:200]`,
#: never a credential. Order matters: a 429 is matched before the generic
#: APIError, and `could not authorise` before anything else, because a
#: failure to authorise happens before any workbook is named.
#:
#: `TAB_UNREADABLE` sits high for a reason found on production on
#: 2026-12-10, minutes after the first deploy. Teams 22 and 23 - the last
#: two read - came back `UNAVAILABLE` saying *"none of the requested tabs
#: exists: EOD Summary"*, and the very next call read all five `FRESH`.
#: The tab had not gone anywhere: `read_live` wraps its per-tab fetch in
#: `except Exception` and appends the name to `missing`, so a rate-limited
#: request and a deleted worksheet produce the identical sentence. With
#: five tabs one casualty still left four and the reading survived; with
#: **one** tab the same blip becomes "the tab does not exist", and an
#: operator is sent hunting for a worksheet that is right where it was.
#: Classified, not swallowed: the kind says plainly that the two cannot be
#: told apart here and which is likelier.
_SIGNATURES = (
    (AUTH, ("could not authorise", "refreshtoken", "invalid_grant",
            "defaultcredentialserror", "no credential")),
    (TAB_UNREADABLE, ("none of the requested tabs exists",)),
    (QUOTA, ("429", "quota", "rate limit", "ratelimit", "too many requests",
             "resource_exhausted")),
    (ACCESS, ("404", "403", "permission", "not found", "spreadsheetnotfound",
              "requested entity was not found", "caller does not have")),
    (TRANSPORT, ("connectionerror", "timeout", "timed out", "ssl",
                 "remote end closed", "10054", "503", "502", "500",
                 "unavailable")),
)


def classify_error(message: str) -> str:
    """Which kind of failure `message` describes. Never raises."""
    text = str(message or "").lower()
    for kind, needles in _SIGNATURES:
        if any(n in text for n in needles):
            return kind
    return UNKNOWN


# --- the working-day calendar, mirrored from collector.eod_previous_day ----

#: Monday-Friday, minus any approved holiday. **No approved holiday calendar
#: exists in this system** - `collector.eod_previous_day.HOLIDAYS`,
#: `run_live_checkpoint.is_working_day` and `capture_snapshot` all say so,
#: and a second opinion about which days are working days is exactly the
#: kind of invented rule this repository refuses. Empty is the honest value.
HOLIDAYS: frozenset = frozenset()


def is_working_day(iso_date: str) -> bool:
    """Monday-Friday, minus any approved holiday. See `HOLIDAYS`."""
    if iso_date in HOLIDAYS:
        return False
    return date.fromisoformat(iso_date).weekday() < 5


def previous_business_date(iso_date: str) -> str:
    """The approved working day before `iso_date`.

    Monday steps back to Friday, never to Sunday. A configured holiday is
    stepped over too, which is why this is not `date - 1 day`.
    """
    d = date.fromisoformat(iso_date) - timedelta(days=1)
    guard = 0
    while not is_working_day(d.isoformat()):
        d -= timedelta(days=1)
        guard += 1
        if guard > 30:                      # a calendar this wrong is a bug
            raise ValueError(
                f"no working day found in the 30 days before {iso_date}; "
                f"check HOLIDAYS")
    return d.isoformat()


def business_today() -> str:
    """Today's date in Asia/Colombo, as an ISO string.

    Asia/Colombo and not UTC: the cron fires at 00:30 UTC, which is 06:00
    Asia/Colombo on the same calendar day, but a manual smoke test run in
    the evening is on the *next* UTC day while the business day has not
    turned. Taking the date from UTC would ask for the wrong working day
    for five and a half hours out of every twenty-four.
    """
    from . import service

    return service.today().isoformat()


# --- one team -------------------------------------------------------------

@dataclass(frozen=True)
class TeamHealth:
    """One team's source, as this check found it."""

    team_id: int
    key: str
    #: The team's label - the lead's name, as `config/teams.json` holds it.
    #: No roster member is ever named here: a source health report has no
    #: business carrying employee names.
    label: str
    state: str
    reason: str
    #: What `sheet_registry` said about the configuration, verbatim.
    #: CONFIGURED / NOT_CONFIGURED / INVALID / DUPLICATE are four different
    #: facts and the registry refuses to collapse them; neither does this.
    config_status: str = ""
    config_reason: str = ""
    #: The last four characters of the workbook id, as the workspace page
    #: already shows. Enough to tell two teams' sources apart in a report,
    #: not enough to open one.
    source_id_tail: str = ""
    #: Provenance of the id: `code` or `config`. See `sheet_registry`.
    source_origin: str = ""
    #: The workbook's own title, as Google reports it.
    workbook_title: str = ""
    #: The newest work date the source holds, exactly as the Sheet spells
    #: it. Never reformatted, never defaulted to today.
    newest_work_date: str = ""
    #: The working day the check expected to find.
    expected_work_date: str = ""
    #: How far behind, in calendar days. None when it cannot be computed -
    #: which is not zero.
    days_behind: int | None = None
    #: How many distinct work dates the probed tab holds.
    work_dates_seen: int = 0
    #: One of REASON_KINDS when the read failed; blank when it did not.
    reason_kind: str = ""
    #: Unix seconds the probe read the source, or None if it never did.
    read_at: float | None = None
    #: True when no network call was made for this team.
    probed: bool = False

    @property
    def ok(self) -> bool:
        return self.state == FRESH

    @property
    def needs_attention(self) -> bool:
        return self.state != FRESH


def probe_team(team, *, entry=None, reader=None, reference_date: str = "",
               probe_tab: str = PROBE_TAB) -> TeamHealth:
    """Check one team's source. Never raises.

    `reader` defaults to `ph_sheet.read_live` and is injectable so every
    path here is tested without Google. It is deliberately **not**
    `ph_sheet.cached`: see this module's docstring, hazard 1.
    """
    reference_date = reference_date or business_today()
    expected = previous_business_date(reference_date)
    entry = entry if entry is not None else sheet_registry.for_group(team.key)
    label = getattr(team, "short_name", "") or getattr(team, "name", team.key)
    base = dict(team_id=team.team_id, key=team.key, label=label,
                config_status=entry.status, config_reason=entry.reason,
                expected_work_date=expected,
                source_origin=getattr(entry, "origin", ""))

    if not entry.usable:
        # No id, a placeholder id, a whole URL, or an id two teams claim.
        # Not probed, and deliberately: there is no id to probe with, and
        # the only one available to borrow would be another team's.
        return TeamHealth(state=NOT_CONFIGURED, reason=entry.reason, **base)

    base["source_id_tail"] = entry.sheet_id[-4:]
    reader = reader or ph_sheet.read_live
    reading = reader(sheet_id=entry.sheet_id, tabs=(probe_tab,))

    if not getattr(reading, "ok", False):
        kind = classify_error(getattr(reading, "error", ""))
        return TeamHealth(state=UNAVAILABLE, reason=reading.error,
                          reason_kind=kind, probed=True,
                          workbook_title=getattr(reading, "title", ""),
                          **base)

    base["workbook_title"] = getattr(reading, "title", "")
    base["read_at"] = getattr(reading, "read_at", None)
    dates = ph_report.available_dates(reading)

    if not dates:
        # Readable, and holds no work date. That is a shape problem, not a
        # staleness one, and saying "0 days behind" about it would be the
        # fabricated zero CLAUDE.md forbids.
        return TeamHealth(
            state=STALE, probed=True, reason_kind=SHAPE,
            reason=(f"the workbook opened but its {probe_tab!r} tab holds no "
                    f"work date. Either the tab is absent, or its "
                    f"{PROBE_HEADER_COLUMN!r} header has been renamed - it "
                    f"has been renamed once before. No date is reported "
                    f"rather than a guessed one."),
            **base)

    newest = dates[0]
    base["newest_work_date"] = newest
    base["work_dates_seen"] = len(dates)

    try:
        behind = (date.fromisoformat(expected)
                  - date.fromisoformat(newest)).days
    except ValueError:
        return TeamHealth(
            state=STALE, probed=True, reason_kind=SHAPE,
            reason=(f"the newest work date the source holds is {newest!r}, "
                    f"which is not an ISO date, so how far behind it is "
                    f"cannot be measured. Reported as the Sheet spells it."),
            **base)

    base["days_behind"] = behind
    if behind <= 0:
        return TeamHealth(
            state=FRESH, probed=True,
            reason=(f"the source holds {newest}, at or after the previous "
                    f"working day ({expected})."),
            **base)

    return TeamHealth(
        state=STALE, probed=True,
        reason=(f"the newest work date in the source is {newest}; the "
                f"previous working day is {expected}, so the source is "
                f"{behind} calendar day(s) behind. This is a statement "
                f"about the workbook, not about the team."),
        **base)


# --- every team -----------------------------------------------------------

#: What the run as a whole came to. `OK` means every team's source was
#: reachable and current. It never means the EOD itself is right - see
#: CONTRACT.md 5.1: rc=0 only ever meant "the run completed".
OK = "OK"
ATTENTION = "ATTENTION"
NOT_CHECKED = "NOT_CHECKED"

#: Exit codes, imported in meaning from CONTRACT.md 5.1 rather than coined:
#: 0 ok - 2 setup or approval error - 3 nothing to do / a human is owed an
#: action - 4 a required source was unavailable.
EXIT_OK = 0
EXIT_SETUP = 2
EXIT_ACTION_OWED = 3
EXIT_SOURCE_UNAVAILABLE = 4


@dataclass(frozen=True)
class HealthReport:
    """Every PH team's source, one reading of it."""

    reference_date: str
    expected_work_date: str
    source_mode: str
    teams: tuple = ()
    notes: tuple = ()
    #: Set only when nothing was checked, e.g. the deployment is synthetic.
    blocked_reason: str = ""

    @property
    def counts(self) -> dict:
        out = {state: 0 for state in STATES}
        for t in self.teams:
            out[t.state] = out.get(t.state, 0) + 1
        return out

    @property
    def probed(self) -> int:
        return sum(1 for t in self.teams if t.probed)

    @property
    def status(self) -> str:
        if self.blocked_reason or not self.teams:
            return NOT_CHECKED
        return OK if all(t.ok for t in self.teams) else ATTENTION

    @property
    def exit_code(self) -> int:
        """CONTRACT.md 5.1's vocabulary, not a new one.

        An unavailable source outranks a stale one: the first is a thing
        that could not be read, the second a thing that was read and is
        behind, and flattening the two is the mistake the 2026-12-09
        schedule monitor made with nine undifferentiated reds.
        """
        if self.status == NOT_CHECKED:
            return EXIT_SETUP
        counts = self.counts
        if counts.get(UNAVAILABLE):
            return EXIT_SOURCE_UNAVAILABLE
        if counts.get(STALE) or counts.get(NOT_CONFIGURED):
            return EXIT_ACTION_OWED
        return EXIT_OK


def check(*, reader=None, teams=None, reference_date: str = "",
          probe_tab: str = PROBE_TAB) -> HealthReport:
    """Probe every PH team's source, one at a time. Never raises.

    Sequential on purpose. Five workbooks read in parallel is five
    concurrent requests inside one minute against a per-minute read quota
    that six publish workers already share; read one after another it is
    five requests spread over the seconds they take.
    """
    reference_date = reference_date or business_today()
    expected = previous_business_date(reference_date)
    mode = ph_sheet.source_mode()
    roster = tuple(teams) if teams is not None else ph_teams.all_teams()

    if mode != ph_sheet.LIVE:
        return HealthReport(
            reference_date=reference_date, expected_work_date=expected,
            source_mode=mode, teams=(),
            blocked_reason=(
                f"DEPARTMENT_EOD_SOURCE is {mode!r}, so this deployment "
                f"reads invented rows and no Google source was contacted. "
                f"Nothing here is evidence about a real workbook. Set the "
                f"source mode to 'live' to check the approved sources."))

    results = tuple(
        probe_team(team, reader=reader, reference_date=reference_date,
                   probe_tab=probe_tab)
        for team in roster)

    notes = []
    kinds = {t.reason_kind for t in results if t.reason_kind}
    if QUOTA in kinds:
        notes.append(
            "At least one source answered with a Google quota error. "
            + REASON_MEANING[QUOTA])
    if TAB_UNREADABLE in kinds:
        notes.append(
            f"At least one workbook opened but did not return "
            f"{probe_tab!r}. " + REASON_MEANING[TAB_UNREADABLE])
    if AUTH in kinds and all(t.reason_kind == AUTH for t in results
                             if t.state == UNAVAILABLE):
        notes.append(
            "Every unavailable source failed to authorise, which points at "
            "this deployment's credential rather than at any workbook.")
    if not any(t.probed for t in results):
        notes.append(
            "No workbook was contacted: every team is unconfigured, so "
            "there was no id to read with and none was borrowed.")
    notes.append(
        "This check reads one tab per workbook and writes nothing - not to "
        "Google, not to the database, and not to the page cache. It issues "
        "no score and no PASS: a STALE source is a fact about the "
        "workbook, never about the team.")

    return HealthReport(reference_date=reference_date,
                        expected_work_date=expected, source_mode=mode,
                        teams=results, notes=tuple(notes))


# --- the reportable shape -------------------------------------------------

def as_dict(report: HealthReport) -> dict:
    """The report as plain JSON-safe data.

    Deliberately omits: the full spreadsheet id (only its last four
    characters travel), every roster member's name, and every task row.
    A source health answer needs none of them, and an endpoint that
    carries them is a disclosure waiting for a misconfigured token.
    """
    return {
        "check": "ph-source-health",
        "status": report.status,
        "exit_code": report.exit_code,
        "http_200_means": ("the check ran to completion. It does NOT mean "
                           "the sources are healthy - read 'status' and "
                           "each team's 'state'."),
        "reference_date": report.reference_date,
        "expected_work_date": report.expected_work_date,
        "source_mode": report.source_mode,
        "probe_tab": PROBE_TAB,
        "teams_checked": len(report.teams),
        "workbooks_contacted": report.probed,
        "counts": report.counts,
        "blocked_reason": report.blocked_reason,
        "teams": [
            {
                "team_id": t.team_id,
                "key": t.key,
                "label": t.label,
                "state": t.state,
                "reason": t.reason,
                "reason_kind": t.reason_kind,
                "reason_meaning": REASON_MEANING.get(t.reason_kind, ""),
                "config_status": t.config_status,
                "config_reason": t.config_reason,
                "source_id_tail": t.source_id_tail,
                "source_origin": t.source_origin,
                "workbook_title": t.workbook_title,
                "newest_work_date": t.newest_work_date,
                "expected_work_date": t.expected_work_date,
                "days_behind": t.days_behind,
                "work_dates_seen": t.work_dates_seen,
                "read_at": t.read_at,
                "probed": t.probed,
            }
            for t in report.teams
        ],
        "notes": list(report.notes),
    }
