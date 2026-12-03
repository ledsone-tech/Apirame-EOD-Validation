"""The employee-wise EOD Summary: ONE row per employee per work date.

Why this module exists
----------------------
The `EOD Summary` tab carried one row per PH Dashboard work card. An
employee who filed four cards occupied four rows, so the question a
manager actually opens the tab with - "did each of my people file, and
is it answered?" - could only be answered by scrolling and adding up.
On 2026-12-01 Jasmini Team produced 16 card rows for 6 people.

This module aggregates those cards back to the person. It is the ONLY
place the aggregation happens, and it is pure: no I/O, no clock, no
Google, no database. Everything it needs is handed to it, so every
number on the tab can be reproduced in a test from the same inputs.

What it refuses to invent
-------------------------
1. **No PASS and no FAIL.** `Validation Result` can only read `REVIEW`
   or `NOT VERIFIED`. The vocabulary carries PASS and FAIL because the
   brief names them, and `VALIDATION_RESULTS` lists them so a reader can
   see they are deliberately unreachable: no scoring policy is approved,
   and the brief itself forbids introducing one. CLAUDE.md: "No score,
   rank or PASS is issued."
2. **No VERIFIED evidence.** A proof URL is PROVIDED, never verified.
   Nothing in this repository fetches a proof link -
   `evidence.PROOF_CONTENT_INSPECTED` is an observation no code produces
   - and `daily_task.review` is empty on all 4,960 rows ever stored. So
   `evidence_state` returns `VERIFIED` only when a card is actually
   recorded as inspected, which is unreachable today and will become
   reachable the day an inspector exists. It is not hard-wired to
   PARTIAL, because that would have to be found and undone later.
3. **No synthesised BLOCKED.** `Blocked` counts the SOURCE's own status
   word and nothing else. `daily_task.status` holds only `Done` (4,947)
   and `In Progress` (13) across every row ever stored, and `blocker` is
   empty on all 4,960, so this column reads 0 for every employee today.
   That is the source's answer, not a gap in this code: a non-empty
   blocker or a review comment is NOT a blocked task, which is the
   brief's own rule and the 2026-12-01 card-layout decision 2.
4. **No false NOT SUBMITTED.** Three submission states, never two.
   `NOT VERIFIED` covers "the register did not answer", "this person's
   identity is unresolved" and "the cutoff has not passed yet, so
   nothing is owed". Reporting any of those as NOT SUBMITTED is the
   worst thing this tab can do to an employee, and 41 of 44 late filings
   measured in the source arrive after the morning read.

What it does NOT change
-----------------------
No deadline, no cutoff, no schedule. `Timeliness` is relabelled from the
verdict `eod_previous_day.classify_timeliness` already produced against
the cutoff `collector.checkpoints` already approved. This module holds no
time value of its own, which is also what D7 requires of it.
"""

from __future__ import annotations

from . import eod_previous_day as epd
from . import three_source_report as tsr

# ---------------------------------------------------------------------------
# Display vocabulary. These are LABELS, not business values: every one of
# them is a rendering of a state some other module decided.
# ---------------------------------------------------------------------------

SUBMITTED = "SUBMITTED"
NOT_SUBMITTED = "NOT SUBMITTED"
NOT_VERIFIED = "NOT VERIFIED"
SUBMISSION_STATES = (SUBMITTED, NOT_SUBMITTED, NOT_VERIFIED)

ON_TIME = "ON TIME"
LATE = "LATE"
TIMELINESS = (ON_TIME, LATE, NOT_SUBMITTED, NOT_VERIFIED)

VERIFIED = "VERIFIED"
PARTIAL = "PARTIAL"
EVIDENCE_STATES = (VERIFIED, PARTIAL, NOT_VERIFIED)

REVIEW = "REVIEW"
#: Named so a reader can see they are unreachable on purpose. Nothing in
#: this module can return either; `validation_result` has no branch that
#: produces one. See refusal 1 in the module docstring.
PASS = "PASS"
FAIL = "FAIL"
VALIDATION_RESULTS = (PASS, FAIL, REVIEW, NOT_VERIFIED)

#: `eod_previous_day` verdict -> the label this tab shows.
_TIMELINESS_LABEL = {
    epd.ON_TIME: ON_TIME,
    epd.LATE: LATE,
    epd.NOT_SUBMITTED: NOT_SUBMITTED,
    epd.NOT_VERIFIABLE: NOT_VERIFIED,
}

# ---------------------------------------------------------------------------
# Source status vocabulary. The SOURCE's own words, lower-cased for
# comparison only - never rewritten on the tab.
# ---------------------------------------------------------------------------

#: A claim of completion. Shared with `eod_previous_day.DONE_CLAIMS` so
#: `Claimed Done` here can never disagree with the count that module
#: produced for the same cards.
DONE_STATUSES = epd.DONE_CLAIMS

IN_PROGRESS_STATUSES = frozenset({"in progress", "in-progress", "ongoing",
                                  "started", "wip"})

#: Status words that would mean the employee is blocked. None of them has
#: ever appeared in `daily_task.status`; the set exists so that the day
#: the dashboard offers the state, this column starts counting it instead
#: of needing a code change. Refusal 3.
BLOCKED_STATUSES = frozenset({"blocked", "on hold", "on-hold", "waiting",
                              "stuck", "impediment"})

#: Google refuses a cell over 50,000 characters, and one employee's day
#: can carry twenty work cards of free text, so a very long day is
#: truncated rather than failing the whole write.
#:
#: The marker used to read "see EOD Card Detail". That tab was deleted on
#: 2026-12-02 at the requester's instruction, so the pointer would now
#: send a reader to a tab that does not exist. It says where the text
#: really is instead: `ph_dashboard.public.daily_task`, which this cell
#: was summarised from and which still holds every word.
CELL_LIMIT = 45000
TRUNCATED = " ... [truncated - full text in ph_dashboard daily_task]"


def _status(card) -> str:
    return str(getattr(card, "status", "") or "").strip().lower()


def _capped(text: str, limit: int = CELL_LIMIT) -> str:
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit - len(TRUNCATED)] + TRUNCATED


def submitted_at_cell(value) -> str:
    """The submission time to the SECOND, in Asia/Colombo as read.

    `daily_task."submittedAt"` carries microseconds, so the raw value
    reads `2026-12-01 18:01:04.586085` - six digits of precision nobody
    asked for, in the one column a manager scans down to see who was
    late. Truncated, not rounded: a time is never moved closer to or
    past a cutoff by being displayed. The full stamp, to the microsecond,
    is in `daily_task.submittedAt`.
    """
    text = str(value or "").strip()
    return text.split(".")[0] if "." in text else text


def _distinct(cards, attr: str) -> list:
    """Every distinct non-empty value of `attr`, sorted.

    Sorted rather than first-seen: the cell is compared against the
    previous run's on every upsert, and an order that followed arrival
    would rewrite the row - and repaint the tab - for no change.
    """
    seen = {str(getattr(c, attr, "") or "").strip() for c in cards}
    return sorted(v for v in seen if v)


def listing_references(cards) -> list:
    """Every distinct listing / SKU / product id across the cards."""
    out: set = set()
    for c in cards:
        for i in (getattr(c, "product_ids", ()) or ()):
            value = str(i).strip()
            if value:
                out.add(value)
    return sorted(out)


def work_summary(cards) -> str:
    """What the employee said they did, numbered as they filed it.

    One line per card in `task_no` order, carrying the card's own status
    and hours so the line cannot be read as a verified completion.

    Since `EOD Card Detail` was deleted on 2026-12-02 this cell is the
    only per-card wording on the tab, which raises what it carries: it is
    summarised from `daily_task`, and that table remains the full record.
    """
    bits = []
    for n, c in enumerate(sorted(cards, key=lambda x: getattr(x, "task_no", 0)),
                          start=1):
        desc = str(getattr(c, "description", "") or "").strip()
        status = str(getattr(c, "status", "") or "").strip() or "no status"
        hours = getattr(c, "hours", 0) or 0
        bits.append(f"{n}. {desc} | {status} | {float(hours):g}h")
    return _capped(" || ".join(bits))


# ---------------------------------------------------------------------------
# The counts
# ---------------------------------------------------------------------------

def card_counts(cards) -> dict:
    """Every per-card number one employee row needs, from the cards alone.

    Counted here and nowhere else, so `Claimed Done + In Progress +
    Blocked + Other` always equals `EOD Work Card Count` and the KPI
    totals cannot drift from the rows they are summed from.
    """
    cards = list(cards or [])
    done = sum(1 for c in cards if _status(c) in DONE_STATUSES)
    in_progress = sum(1 for c in cards if _status(c) in IN_PROGRESS_STATUSES)
    blocked = sum(1 for c in cards if _status(c) in BLOCKED_STATUSES)
    with_proof = sum(
        1 for c in cards
        if str(getattr(c, "proof", "") or "").strip())
    return {
        "cards": len(cards),
        "claimed_done": done,
        "in_progress": in_progress,
        "blocked": blocked,
        #: A status the vocabulary above does not recognise. Reported in
        #: the reason rather than silently folded into one of the three.
        "other_status": len(cards) - done - in_progress - blocked,
        "hours": round(sum(float(getattr(c, "hours", 0) or 0)
                           for c in cards), 2),
        "proof_provided": with_proof,
        "missing_proof": len(cards) - with_proof,
        "proof_inspected": sum(
            1 for c in cards
            if str(getattr(c, "proof_inspected", "") or ""
                   ).strip().upper() in ("YES", "TRUE")),
    }


# ---------------------------------------------------------------------------
# The four verdict columns
# ---------------------------------------------------------------------------

def submission_status(*, cards: int, timeliness: str, source_ok: bool,
                      identity_resolved: bool) -> str:
    """SUBMITTED / NOT SUBMITTED / NOT VERIFIED.

    `source_ok` and `identity_resolved` are checked FIRST and always.
    An unreadable register and an unresolved person are both "we cannot
    tell", and neither is evidence that somebody failed to file.
    """
    if not source_ok or not identity_resolved:
        return NOT_VERIFIED
    if cards > 0:
        return SUBMITTED
    #: Nothing filed. Whether that is a finding is `classify_timeliness`'
    #: decision, and it says NOT_VERIFIABLE while the cutoff is still
    #: ahead - a day in progress is not a non-submission.
    return (NOT_SUBMITTED if timeliness == epd.NOT_SUBMITTED
            else NOT_VERIFIED)


def timeliness_label(verdict: str, *, identity_resolved: bool = True) -> str:
    """The `eod_previous_day` verdict, in this tab's words."""
    if not identity_resolved:
        return NOT_VERIFIED
    return _TIMELINESS_LABEL.get(verdict, NOT_VERIFIED)


def evidence_state(counts: dict, *, source_ok: bool,
                   identity_resolved: bool) -> str:
    """VERIFIED / PARTIAL / NOT VERIFIED - on proof CONTENTS, not links.

    `VERIFIED` needs every card to carry a proof AND every proof to be
    recorded as inspected. Nothing inspects one today, so this returns
    VERIFIED for no employee; the branch is real so that it starts
    answering the day an inspector is built. Refusal 2.
    """
    if not source_ok or not identity_resolved or not counts["cards"]:
        return NOT_VERIFIED
    if (counts["proof_inspected"] == counts["cards"]
            and counts["missing_proof"] == 0):
        return VERIFIED
    #: At least one link filed: evidence exists but has not been checked.
    if counts["proof_provided"] > 0:
        return PARTIAL
    return NOT_VERIFIED


def validation_result(*, source_ok: bool, identity_resolved: bool,
                      timeliness: str) -> str:
    """REVIEW or NOT VERIFIED. Never PASS, never FAIL. Refusal 1.

    `NOT VERIFIED` rather than FAIL whenever the obstacle is ours: a
    source that did not answer and an identity we cannot resolve are
    system states, and the brief is explicit that a system error must
    never be presented as an employee failure.
    """
    if not source_ok or not identity_resolved:
        return NOT_VERIFIED
    if timeliness == epd.NOT_VERIFIABLE:
        return NOT_VERIFIED
    return REVIEW


def validation_reason(outcome, counts: dict, *, source_ok: bool,
                      identity_resolved: bool, identity_detail: str = "",
                      source_name: str = "the PH Dashboard EOD register"
                      ) -> str:
    """The exact reason, naming what is missing and why.

    Built from the identity and source state FIRST, so a row a reader
    cannot act on says so before it says anything about the work.
    """
    bits = []
    if not identity_resolved:
        bits.append(
            "identity unresolved, so no employee-level conclusion is drawn"
            + (f" ({identity_detail})" if identity_detail else "")
            + "; no staff id is invented or borrowed")
    if not source_ok:
        bits.append(f"{source_name} did not answer, so absence cannot be "
                    f"distinguished from non-submission")
    if identity_resolved and source_ok:
        if counts["cards"]:
            bits.append(f"{counts['cards']} work card(s) aggregated into "
                        f"this row")
        if counts["other_status"]:
            bits.append(f"{counts['other_status']} card(s) carry a status "
                        f"this report does not recognise as done, in "
                        f"progress or blocked")
    reason = str(getattr(outcome, "reason", "") or "").strip()
    if reason:
        bits.append(reason)
    return _capped("; ".join(b for b in bits if b))


# ---------------------------------------------------------------------------
# The row
# ---------------------------------------------------------------------------

def employee_key(work_date: str, identity) -> str:
    """`<work date>:<canonical staff id>`, the idempotency key.

    One EOD assessment per employee per work date, so a second run of the
    same morning CORRECTS the row rather than adding a twin - which is
    the whole requirement. An unresolved person has no canonical staff
    id, so their key is `ALLOC-<allocation id>`: stable, unique, and
    plainly not a staff id. Inventing one to make the key tidy is the
    exact mistake that resolved one EOD to the wrong person.
    """
    if getattr(identity, "is_resolved", False):
        return f"{work_date}:{identity.staff_id}"
    return f"{work_date}:ALLOC-{getattr(identity, 'alloc_employee_id', None)}"


def task_reconciliation(counts: dict | None) -> str:
    """The `Assigned Task Reconciliation` cell: matched, or not matched.

    `counts` maps an `eod_task_validation` status to how many of this
    employee's assigned tasks hold it for this work date. The cell reads
    `MATCH 2 / NOT MATCH 13`, and the two numbers sum to the assigned
    tasks counted.

    Requested in this plain two-way form on 2026-12-03: "match aa match
    illayaa endu poda". The earlier cell printed MATCH, MISMATCH and
    REVIEW side by side, and that was not readable on a lead's tab.

    WHAT `NOT MATCH` DOES AND DOES NOT SAY. Only `MATCH` is a positive
    finding: the employee typed that task's BP Ref into their EOD.
    Everything else counts as NOT MATCH, INCLUDING `REVIEW`, which means
    only that the task could not be auto-verified - no item IDs in the
    assignment, so nothing to compare. So NOT MATCH means "not confirmed
    here", NEVER "did no work" and never "did it wrong". The per-task
    reason stays on `Three-Source Task Detail` column U, which keeps the
    full MATCH / MISMATCH / REVIEW / NOT SUBMITTED vocabulary - this
    column is the two-way summary of it, not a replacement for it.

    Nothing here becomes a ratio or a percentage, and no total is scored:
    2 of 15 says nothing about the quality of the other 13, and
    `Validation Result` remains the field that speaks to quality, on its
    own three inputs, which do not include this one.
    """
    from collector import eod_task_validation as etv

    if not counts:
        return epd.NOT_VERIFIABLE
    matched = counts.get(etv.MATCH, 0)
    return f"{etv.MATCH} {matched} / NOT MATCH {sum(counts.values()) - matched}"


def employee_summary_row(outcome, cards, identity, *,
                         employee_name: str, source_ok: bool = True,
                         detail_link: str = "",
                         identity_detail: str = "",
                         reconciliation_counts: dict | None = None) -> list:
    """One `EOD Summary` row: this employee, this work date, every card.

    `cards` is every `ph_daily_register.RegisterTask` the employee filed
    for the date - the aggregation the tab exists for. An employee who
    filed none still gets a row, because "this person filed nothing" is
    the finding a manager most needs, and dropping them would silently
    reduce the row count below the roster.
    """
    cards = list(cards or [])
    counts = card_counts(cards)
    resolved = bool(getattr(identity, "is_resolved", False))

    verdict = getattr(outcome, "timeliness", epd.NOT_VERIFIABLE)
    submission = submission_status(
        cards=counts["cards"], timeliness=verdict, source_ok=source_ok,
        identity_resolved=resolved)

    return [
        employee_key(outcome.work_date, identity),
        outcome.work_date,
        employee_name,
        tsr.staff_id_cell(identity),
        submission,
        submitted_at_cell(getattr(outcome, "submitted_at", "")),
        timeliness_label(verdict, identity_resolved=resolved),
        getattr(outcome, "assigned_actionable", 0),
        counts["cards"],
        counts["claimed_done"],
        counts["in_progress"],
        counts["blocked"],
        getattr(outcome, "excluded_not_employee_fault", 0),
        ", ".join(_distinct(cards, "category")),
        ", ".join(_distinct(cards, "account")),
        counts["hours"],
        _capped(", ".join(listing_references(cards))),
        work_summary(cards),
        counts["proof_provided"],
        counts["missing_proof"],
        evidence_state(counts, source_ok=source_ok,
                       identity_resolved=resolved),
        validation_result(source_ok=source_ok, identity_resolved=resolved,
                          timeliness=verdict),
        validation_reason(outcome, counts, source_ok=source_ok,
                          identity_resolved=resolved,
                          identity_detail=identity_detail),
        detail_link,
        task_reconciliation(reconciliation_counts),
    ]


# ---------------------------------------------------------------------------
# The dashboard counters
# ---------------------------------------------------------------------------

def kpi_row(summary_rows, *, work_date: str, team: str, cutoff_at: str,
            cutoff_authority: str, source_health: str,
            validated_at: str) -> list:
    """The §1 counters for one work date, summed FROM THE ROWS THEMSELVES.

    Deliberately not recomputed from the cards: a KPI derived from a
    second pass over the source can disagree with the table printed
    beside it, and then neither number can be trusted. Reading the rows
    makes `Total Reported Work Cards` the literal sum of the column above
    it, which is what reconciliation means and what TC11 checks.

    Addressed by HEADER NAME, never by position, so inserting a column
    cannot silently shift a counter onto the wrong one.
    """
    idx = {h: i for i, h in enumerate(tsr.EOD_SUMMARY_EMPLOYEE_HEADERS)}

    def cell(row, header):
        i = idx[header]
        return row[i] if i < len(row) else ""

    def count(header, value):
        return sum(1 for r in summary_rows
                   if str(cell(r, header)).strip() == value)

    def total(header):
        out = 0.0
        for r in summary_rows:
            try:
                out += float(str(cell(r, header)).strip() or 0)
            except ValueError:                      # a NOT VERIFIED cell
                continue
        return round(out, 2)

    rows = list(summary_rows or [])
    #: "Verified" is an IDENTITY statement: this person resolves to a
    #: canonical staff id. The unresolved are counted separately rather
    #: than dropped, so the two always add up to the rows on the tab.
    not_verified_identity = sum(
        1 for r in rows
        if str(cell(r, "Canonical Staff ID")).strip() in (tsr.NO_ID, tsr.NV))
    return [
        f"{work_date}:{team}",
        work_date, team,
        len(rows) - not_verified_identity,
        count("EOD Submission Status", SUBMITTED),
        count("EOD Submission Status", NOT_SUBMITTED),
        count("Timeliness", ON_TIME),
        count("Timeliness", LATE),
        int(total("EOD Work Card Count")),
        int(total("Claimed Done")),
        int(total("Proof Provided Count")),
        int(total("Missing Proof Count")),
        count("Validation Result", REVIEW),
        count("Validation Result", NOT_VERIFIED),
        total("Total Reported Hours"),
        cutoff_at, cutoff_authority, source_health, validated_at,
    ]
