"""The five three-source reporting tabs: what they hold, and their rows.

These tabs were prepared by hand in the staging workbook, so this module
declares what the writer EXPECTS and the writer checks that against what
is actually there. It never adapts to a mismatch: a tab whose columns
have moved would be written correctly cell by cell and wrongly row by
row, and that is the failure mode worth refusing outright.

The five
--------
1. `Three-Source 09-00 QA`         one row per employee, three indicators
2. `Three-Source 15-00 QA`         the 23 approved columns, then 14 more
3. `Three-Source Task Detail`      one row per canonical task
4. `PH Daily Register Validation`  one row per register row
5. `Three-Source Escalations`      one row per escalation, tinted by source

Why the 15:00 tab is 23 + 14 and not 37 rearranged
--------------------------------------------------
The 23 are a published contract: a lead reads them, and `15-00 EOD
Validation` on the production workbook has carried them in that order
since 2026-11-16. Inserting a source column among them would shift every
one after it, so the fourteen are APPENDED and the first 23 stay
byte-for-byte what they were.

Schema version
--------------
`SCHEMA_VERSION` is written into cell `A1` of every tab and checked
before any write. A tab built for an older version is refused rather
than written into - the alternative is a half-migrated tab that looks
populated and reconciles to nothing.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import escalation_source as es
from . import evidence as ev
from . import ph_daily_register as phdr
from . import source_reconcile as sr

#: Bumped whenever a column is added, removed or moved. Written to A1.
SCHEMA_VERSION = "3src-v1"

#: Row layout. The staging tabs were prepared with a header row and no
#: banner, so the header is row 1 and data starts at row 2. The writer
#: VERIFIES this rather than assuming it.
R_HEADER = 1
R_DATA = 2


@dataclass(frozen=True)
class TabSpec:
    title: str
    headers: tuple
    #: Column whose value identifies a row across reruns. A write
    #: upserts on it instead of clearing the tab.
    key_column: str
    purpose: str
    #: True when the tab keeps every work date.
    append_only: bool = False
    #: True when rows carry a source colour.
    source_coloured: bool = False
    #: Key suffix marking a PLACEHOLDER row - one that stands for "this
    #: person has nothing yet" and must disappear the moment they do. The
    #: key is `<prefix>:<suffix>`, so any row sharing the prefix with a
    #: different tail supersedes it. None means the tab has no such row.
    placeholder_key_suffix: str | None = None
    #: True when whole rows are tinted by WORK DATE, so each date reads as
    #: one block. For a tab that keeps every work date, the lead's question
    #: is "where does yesterday end and the day before begin" - and on a
    #: 27-column tab a date column alone does not answer it.
    date_banded: bool = False
    #: Column to order the tab by, NEWEST FIRST. None keeps the order rows
    #: were added in.
    #:
    #: An `append_only` tab grows a row per employee per day, so after a
    #: fortnight the lead opens it on a date two weeks old and has to
    #: scroll to find yesterday - the one day the tab exists to report.
    #: Ordering is a property of the TAB, not of a write, so a rerun that
    #: adds nothing still leaves the tab in the right order.
    newest_first_column: str | None = None

    @property
    def key_index(self) -> int:
        return self.headers.index(self.key_column)

    @property
    def newest_first_index(self) -> int | None:
        if self.newest_first_column is None:
            return None
        return self.headers.index(self.newest_first_column)


# ---------------------------------------------------------------------------
# 1. Three-Source 09-00 QA
# ---------------------------------------------------------------------------

QA_0900_HEADERS = (
    "Snapshot Key", "Work Date", "Snapshot At", "Cutoff At",
    "Employee", "Staff ID", "PH Employee ID", "Staff User ID",
    "Identity State",
    # the three indicators the brief names
    "My Work - Assigned by 09:00", "My Work Count", "My Work Detail",
    "Central Queue - Published by 09:00", "Central Queue Count",
    "Central Queue Detail",
    "PH Register - Registered by 09:00", "PH Register Count",
    "PH Register Detail",
    # expectation, which stays NOT_VERIFIABLE without an approved source
    "Expected By 09:00", "Missing At 09:00",
    # health, per source, isolated
    "My Work Health", "Central Queue Health", "PH Register Health",
    "Assignment QA Result", "Snapshot Basis",
)

QA_0900 = TabSpec(
    title="Three-Source 09-00 QA",
    headers=QA_0900_HEADERS,
    key_column="Snapshot Key",
    purpose=("One row per employee per work date: what each of the three "
             "sources could evidence at the morning cutoff."),
    append_only=True,
)


# ---------------------------------------------------------------------------
# 2. Three-Source 15-00 QA — the 23 approved, then 14
# ---------------------------------------------------------------------------

#: The approved 23, in the order the production tab carries them.
EOD_APPROVED_23 = (
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
)

#: The 14 appended. Source-specific, so no existing aggregate changes
#: meaning.
EOD_EXTRA_14 = (
    "EOD Key",
    "My Work Assigned", "My Work Delivered", "My Work Updated by 15:00",
    "Queue Published", "Queue Draft Only", "Queue Delivery Failed",
    "PH Register Submitted", "PH Register Submitted At",
    "PH Register Tasks", "PH Register Hours", "PH Register Product IDs",
    "PH Register Proof URLs", "PH Register Late",
)

QA_1500_HEADERS = EOD_APPROVED_23 + EOD_EXTRA_14

QA_1500 = TabSpec(
    title="Three-Source 15-00 QA",
    headers=QA_1500_HEADERS,
    key_column="EOD Key",
    purpose=("The approved 23 EOD columns unchanged, then 14 "
             "source-specific fields appended."),
    append_only=True,
)


# ---------------------------------------------------------------------------
# 3. Three-Source Task Detail
# ---------------------------------------------------------------------------

DETAIL_HEADERS = (
    "Task Key", "Work Date", "Employee", "Staff ID",
    "Source", "Source Type",
    "BP Ref", "Queue Task ID", "PH Register Row ID",
    "Task Description", "Assigned/Registered At", "Priority", "Deadline",
    "Task Status", "Proof State", "Verification Outcome",
    "Reconciliation", "Related Keys", "Source Health", "Note",
    #: Added 2026-12-03. The ONE new column: does the employee's own EOD
    #: submission line up with what was assigned? Values come from
    #: `collector.eod_task_validation` and are one of its five approved
    #: statuses. Appended at the right-hand end so every existing column
    #: keeps its position - this tab is `append_only`, and a lead's saved
    #: filters and the archive both key off column order.
    "Assigned Task vs EOD Validation",
)

DETAIL = TabSpec(
    title="Three-Source Task Detail",
    headers=DETAIL_HEADERS,
    key_column="Task Key",
    purpose=("One row per canonical task. A queue task already delivered "
             "to My Work appears ONCE with both source flags; "
             "self-reported register work stays separately identifiable."),
    append_only=True,
    source_coloured=True,
)


# ---------------------------------------------------------------------------
# 4. PH Daily Register Validation
# ---------------------------------------------------------------------------

REGISTER_HEADERS = (
    "Register Key", "Work Date", "Employee", "Staff ID",
    "PH Employee ID", "Register Row ID", "Task No",
    "Category", "Account", "Platform", "Seller Account", "Marketplace",
    "Task Description", "Outcome", "Status Claim", "Priority",
    "Reported Hours", "Product ID Count",
    "Proof State", "Proof Inspected", "Review Stored",
    "Submitted At", "Late vs 15:00", "Updated At", "Self Entered",
    "Assessment", "Reason",
)

REGISTER = TabSpec(
    title="PH Daily Register Validation",
    headers=REGISTER_HEADERS,
    key_column="Register Key",
    purpose=("One row per Daily Task Register record. Self-reported "
             "work: no BP reference is fabricated and no proof content "
             "is inspected."),
    append_only=True,
)


# ---------------------------------------------------------------------------
# 5. Three-Source Escalations
# ---------------------------------------------------------------------------

ESCALATIONS = TabSpec(
    title="Three-Source Escalations",
    headers=es.HEADERS,
    key_column="Escalation ID",
    purpose=("One row per escalation, keyed on facts so a rerun updates "
             "in place. The full row is tinted by its source."),
    append_only=True,
    source_coloured=True,
)


# ---------------------------------------------------------------------------
# 6. EOD Summary - one row per employee per work date
# ---------------------------------------------------------------------------

EOD_SUMMARY_HEADERS = (
    "Summary Key",
    "Work Date", "Employee", "Staff ID",
    # what was owed, and what came back
    "Assigned Actionable", "Delivered", "EOD Activities",
    "EOD Submitted", "Submitted At", "EOD Cutoff At", "Timeliness",
    # Does the reported work answer the assigned task? Decided on
    # LISTING IDS, which both sides genuinely carry - `daily_task.ids`
    # and the queue row's Instructions - not on BP references, which no
    # employee types, and not on prose. `Match Result` names the task and
    # what is missing from it; `EOD Reported Work` stays last as the raw
    # text behind that verdict.
    "Assigned Tasks", "EOD Listings Reported", "Assigned vs Reported",
    "Match State", "Match Result", "EOD Reported Work",
    "Claimed Done", "Verified Done", "Pending / Blocked", "Missing Proof",
    "Excluded Not Employee Fault",
    # provenance
    "Source Health", "Validated At", "Snapshot Basis", "Result", "Reason",
)

#: Row tints for a `date_banded` tab, one per WORK DATE, cycled in the
#: order the dates appear (newest first).
#:
#: Four tints, not two: with two, a lead who scrolls past a block
#: boundary cannot tell whether the colour changed once or three times.
#: Adjacent blocks always differ, which is the property that matters; a
#: fifth date reuses the first tint.
#:
#: These are Google's "light 2" tones. The first attempt used the "light
#: 3" tones (#E8F0FE and friends) and the lead's answer was that they were
#: far too faint to separate a block at a glance - which is the whole
#: purpose, so faint is the same as not done. They are still mid-light on
#: purpose: black text has to stay readable, and the red/amber cell
#: highlights that `style_three_source_columns` applies have to stay
#: legible ON TOP of the band. A saturated fill would hide the one thing
#: the tab exists to draw the eye to, so this is the ceiling, not a step
#: on the way to brighter.
DATE_BAND_COLOURS = (
    "#C9DAF8",   # blue
    "#FCE8B2",   # amber
    "#B7E1CD",   # green
    "#D9D2E9",   # purple
)

#: Shown in Proof Link when the employee filed no link. Decision 3.
NO_PROOF = "NO PROOF"

#: Phase 4 submission semantics. Three states, never two: `activities == 0`
#: alone cannot tell "filed nothing" from "the register did not answer",
#: and `EodOutcome.submitted` returns "NO" for both.
SUBMITTED = "SUBMITTED"
NOT_SUBMITTED = "NOT SUBMITTED"
SUBMISSION_UNKNOWN = "UNKNOWN - SOURCE UNAVAILABLE"

#: The TAB's layout as of 2026-12-01: one row per PH Dashboard work card.
#: `EOD_SUMMARY_HEADERS` above is NOT retired - it stays the per-employee
#: shape that `eod_summary_row` builds and that `write_eod_to_1500_tab`
#: consumes to fill the 15-00 tab. Two shapes, two consumers, one source.
EOD_SUMMARY_CARD_HEADERS = (
    #: Leading key, required by `ThreeSourceWriter` to upsert rather than
    #: duplicate on a rerun, and it is also the Phase 3 audit link: the
    #: register's OWN row id, not an id this code invents.
    "Card Key",
    "Work Date", "Employee", "Staff ID",
    "EOD Submitted", "Submitted At", "Timeliness", "EOD Work Count",
    "Work Category", "Account", "Work Details", "IDs Worked On", "Hours",
    "Work Status", "Priority", "Proof Link",
    "EOD Status", "Validated At", "Validation Notes",
)

#: The per-work-card layout is NOT retired: it moves, whole, to its own
#: tab. `EOD Summary` becomes employee-wise and `EOD Card Detail` carries
#: exactly the nineteen columns the lead has been reading, so the
#: aggregation loses nothing and the detail stays one tab away.
EOD_CARD_DETAIL = TabSpec(
    title="EOD Card Detail",
    headers=EOD_SUMMARY_CARD_HEADERS,
    key_column="Card Key",
    purpose=("One row per PH Dashboard work card - the per-card record "
             "`EOD Summary` carried until 2026-12-02, unchanged, so "
             "aggregating to one row per employee loses no information."),
    append_only=True,
    newest_first_column="Work Date",
    placeholder_key_suffix="NONE",
    date_banded=True,
)


#: The TAB's layout as of 2026-12-02: ONE ROW PER EMPLOYEE per work date,
#: whatever number of work cards that employee filed. The 23 columns the
#: requester asked for, behind the key the upsert needs.
#:
#: `Employee Key` is `<work date>:<canonical staff id>` - the idempotent
#: upsert key the brief names - so a second run of the same morning
#: corrects the employee's row instead of adding a twin, and a late
#: filing updates that one row rather than appending a second.
#:
#: `Validation Result` carries REVIEW / NOT VERIFIED only. PASS and FAIL
#: are in `eod_employee_summary.VALIDATION_RESULTS` and unreachable: no
#: scoring policy is approved, and the brief forbids introducing one.
EOD_SUMMARY_EMPLOYEE_HEADERS = (
    "Employee Key",
    "Work Date", "Employee Name", "Canonical Staff ID",
    "EOD Submission Status", "Submitted At (Asia/Colombo)", "Timeliness",
    "Assigned Task Count", "EOD Work Card Count",
    "Claimed Done", "In Progress", "Blocked", "System Closed / Excluded",
    "Work Categories", "Accounts / Marketplaces", "Total Reported Hours",
    "Task IDs / SKU / Listing References", "Work Summary",
    "Proof Provided Count", "Missing Proof Count", "Evidence Verification",
    "Validation Result", "Exact Validation Reason", "Details Link",
    #: Added 2026-12-03. A COUNT of this employee's `Assigned Task vs EOD
    #: Validation` verdicts for this work date, aggregated from the
    #: column that already exists on `Three-Source Task Detail`. It
    #: invents nothing, and it is NOT a score: "MATCH 2 of 14" is not
    #: 14% of anything, so it must never be summed, ranked or coloured as
    #: a pass mark. It deliberately does NOT feed `Validation Result`,
    #: which stays REVIEW or NOT VERIFIED on its own three inputs - so
    #: the quality and deadline decisions stay separate from the
    #: assigned-task reconciliation. Appended at the right-hand end so
    #: the twenty-four existing columns keep their positions.
    "Assigned Task Reconciliation",
)

EOD_SUMMARY = TabSpec(
    title="EOD Summary",
    headers=EOD_SUMMARY_EMPLOYEE_HEADERS,
    key_column="Employee Key",
    purpose=("Exactly ONE row per verified team member per work date, "
             "with every EOD work card that person filed aggregated into "
             "it. `Validation Result` is REVIEW or NOT VERIFIED only: no "
             "score, no PASS, no FAIL, because no scoring policy is "
             "approved. Per-card records live on `EOD Card Detail`."),
    append_only=True,
    # Yesterday at the top. This tab reports the PREVIOUS working day, so
    # the row the lead opens it for is always the newest one; appended in
    # arrival order it sat below every older day instead.
    newest_first_column="Work Date",
    #: No placeholder suffix. On the card tab a `:NONE` row stood for "no
    #: cards yet" and had to vanish when real cards arrived under their
    #: own keys. Here the employee's key is the SAME whether they filed
    #: nothing or twenty, so the upsert simply updates it - there is no
    #: superseded row to clean up, and declaring a suffix would make
    #: `drop_superseded_placeholders` hunt for one that cannot exist.
    date_banded=True,
)


#: The dashboard counters from §1 of the brief, one row per work date.
#:
#: A separate tab rather than a banner above the table: the writer's
#: contract is header row 1, data row 2 (`R_HEADER` / `R_DATA`), and
#: every tab it owns shares it. A KPI row per date also keeps the
#: history - the day a lead asks "how many were late last Tuesday" the
#: answer is on the tab rather than recomputed from a changed source.
EOD_KPI_HEADERS = (
    "KPI Key",
    "Work Date", "Team", "Total Verified Employees",
    "EOD Submitted", "EOD Not Submitted",
    "On-Time Submissions", "Late Submissions",
    "Total Reported Work Cards", "Claimed Completed Tasks",
    "Tasks With Proof", "Missing Proof",
    "Employees Requiring Review", "Employees Not Verified",
    "Total Reported Hours", "EOD Cutoff At", "Cutoff Authority",
    "Source Health", "Validated At",
)

EOD_KPI = TabSpec(
    title="EOD Dashboard KPIs",
    headers=EOD_KPI_HEADERS,
    key_column="KPI Key",
    purpose=("The §1 dashboard counters, one row per work date, every "
             "one summed from the `EOD Summary` rows of that date - "
             "never hard-coded and never computed from a second source."),
    append_only=True,
    newest_first_column="Work Date",
    date_banded=True,
)


def drop_superseded_placeholders(rows: list, spec: TabSpec) -> list:
    """Remove a `:NONE` row once that person and date have a real card.

    An employee with no work cards gets one placeholder row, because
    "filed nothing" is a finding. When they then file - and 41 of the 44
    late filings in the source arrive after the morning read - the cards
    come in under their own keys, so the upsert cannot match the
    placeholder and it SURVIVES. The tab then shows the same person on
    the same date as both NOT SUBMITTED with 0 cards and SUBMITTED with
    five, which is worse than either answer alone.

    Seen live on 2026-12-01: `2026-11-30:96:NONE` validated 11:35:48 sat
    above `2026-11-30:96:5144` validated 11:47:28, and the same for staff
    216 and allocation 169.

    Matched on the key PREFIX, so no date or staff id is parsed out of a
    row and nothing depends on column order.
    """
    suffix = spec.placeholder_key_suffix
    if not suffix:
        return rows
    tail = ":" + suffix
    idx = spec.key_index
    real = set()
    for r in rows:
        if idx >= len(r):
            continue
        key = str(r[idx])
        if key and not key.endswith(tail):
            real.add(key.rsplit(":", 1)[0])
    return [r for r in rows
            if not (idx < len(r)
                    and str(r[idx]).endswith(tail)
                    and str(r[idx])[:-len(tail)] in real)]


def eod_summary_key(work_date: str, staff_id) -> str:
    """`<work date>:<staff id>` - the idempotency key for a rerun.

    Deliberately NOT carrying the checkpoint: there is one EOD assessment
    per employee per work date, and a second run of the same morning must
    correct that row rather than add a twin. `Three-Source 09-00 QA` keys
    on the checkpoint instead, because a 09:00 and a 17:45 reading of the
    same date are two different readings - conflating those two needs is
    what let a 17:45 run overwrite a 09:00 snapshot on 2026-11-25.
    """
    return f"{work_date}:{staff_id}"


def eod_summary_row(outcome, *, validated_at: str, basis: str) -> list:
    """One `EOD Summary` row from an `eod_previous_day.EodOutcome`."""
    return [
        eod_summary_key(outcome.work_date, outcome.staff_id),
        outcome.work_date, outcome.employee, outcome.staff_id,
        outcome.assigned_actionable, outcome.delivered, outcome.activities,
        outcome.submitted, outcome.submitted_at, outcome.cutoff_at,
        outcome.timeliness,
        outcome.assigned_tasks_cell, outcome.eod_listings_cell,
        outcome.assigned_vs_reported,
        outcome.match_state, outcome.match_result,
        outcome.reported_work_cell,
        outcome.claimed_done, outcome.verified_done,
        outcome.pending_blocked, outcome.missing_proof,
        outcome.excluded_not_employee_fault,
        outcome.source_health, validated_at, basis,
        outcome.result, outcome.reason,
    ]


#: `EOD_CARD_DETAIL` is deliberately NOT here as of 2026-12-02.
#:
#: The requester asked for the `EOD Card Detail` tab to be removed from
#: every team's workbook and for per-card rows to stop being maintained,
#: having been told what that costs: the per-card record is gone, and
#: `EOD Summary` keeps only the aggregated counts. Taking the spec out of
#: this tuple is the whole switch - `build_blocks` supplies no card rows
#: and `ThreeSourceWriter` is never asked for that tab, so nothing
#: recreates it after the deletion.
#:
#: The TabSpec and `eod_card_rows` above are kept, unused by any run, so
#: the retired shape stays documented and a historical export can still be
#: parsed. They are not a live tab and must not be put back in `TABS`
#: without the requester asking for the cards back.
TABS: tuple = (QA_0900, QA_1500, DETAIL, REGISTER, ESCALATIONS, EOD_SUMMARY,
               EOD_KPI)
TAB_TITLES: tuple = tuple(t.title for t in TABS)

#: Retired tabs: defined, never written, and deleted from the live
#: workbooks. Named so a test can assert they stay out of `TABS`.
RETIRED_TABS: tuple = (EOD_CARD_DETAIL,)


def spec(title: str) -> TabSpec:
    for tab in TABS:
        if tab.title == title:
            return tab
    raise KeyError(
        f"{title!r} is not a three-source reporting tab; "
        f"configured: {', '.join(TAB_TITLES)}")


# ---------------------------------------------------------------------------
# Row builders. Every one returns a list the width of its headers.
# ---------------------------------------------------------------------------

NV = "NOT_VERIFIABLE"

#: Shown in the `Staff ID` column when the person has NO authoritative
#: staff_id anywhere - not merely one the bridge cannot resolve yet.
#:
#: The two are different and the distinction is the point. Thuwaraga, Paul
#: Roshan and Mathumathy all HAVE a staff_id (135, 134, 364); the bridge
#: just cannot reach it until the approved corrections are applied, so
#: they read `NOT_VERIFIABLE` - a gap that will close. Neethira Bens has
#: no `v_staff_directory` row at all, so there is nothing to resolve TO,
#: and `NO ID` says that rather than implying a pending fix.
#:
#: Requester's decision, 2026-11-30: display `NO ID`, keep the internal
#: identity unresolved, and never invent or borrow an id. So this is a
#: DISPLAY value only - `identity.staff_id` stays None, the row is still
#: keyed on the allocation id, and nothing counts the person as
#: identity-verified.
NO_ID = "NO ID"

#: Allocation ids the requester has confirmed have no authoritative staff
#: id. Populated per run from the team's own registry
#: (`unresolved_members[].display_staff_id == "NO ID"`), never inferred -
#: a renderer that guessed which absence is permanent would be asserting
#: something no source says.
NO_ID_ALLOCS: set[int] = set()


def set_no_id_allocations(alloc_ids) -> None:
    """Declare which allocation ids render `NO ID` instead of NOT_VERIFIABLE."""
    global NO_ID_ALLOCS
    NO_ID_ALLOCS = {int(a) for a in (alloc_ids or ())}


def staff_id_cell(identity):
    """What the `Staff ID` column shows for one person.

    Resolved -> the staff_id. Confirmed to have none -> `NO ID`.
    Anything else -> NOT_VERIFIABLE, because the id exists and the gap is
    in our mapping, not in the person.
    """
    if identity.is_resolved:
        return identity.staff_id
    if identity.alloc_employee_id in NO_ID_ALLOCS:
        return NO_ID
    return NV


def qa_0900_row(*, work_date: str, snapshot_at: str, cutoff_at: str,
                employee: str, identity, my_work, queue, register,
                expected, missing, health: dict,
                basis: str, checkpoint: str = "0900") -> list:
    """One employee's morning row.

    `basis` says how the reading was obtained. A run taken at the cutoff
    says so; a run taken later says `RETROSPECTIVE`, because presenting
    a midday query as a 09:00 observation is the one thing the brief
    forbids outright and the tab has a column for it.
    """
    result = "READ"
    if health.get(sr.MY_WORK) != "OK":
        result = f"NOT_VERIFIABLE_{health.get(sr.MY_WORK)}"
    elif not identity.is_resolved:
        result = f"NOT_VERIFIABLE_{identity.state}"

    row = [
        # The checkpoint belongs in the key. This tab merges on
        # `Snapshot Key`, so a key that hardcoded `0900` made the 09:00 and
        # 17:45 readings of the same employee on the same day collide - the
        # later run silently replaced the earlier snapshot, which is exactly
        # the "do not overwrite the 09:00 snapshot with 17:45 data" rule and
        # the "avoid duplicate snapshots" requirement, both broken by one
        # literal. Found 2026-11-25 reading back the first live 17:45 write.
        f"{work_date}:{checkpoint}:"
        f"{identity.staff_id or identity.alloc_employee_id}",
        work_date, snapshot_at, cutoff_at, employee,
        staff_id_cell(identity),
        identity.alloc_employee_id if identity.alloc_employee_id is not None
        else NV,
        identity.staff_user_id if identity.staff_user_id is not None else NV,
        identity.state,
        my_work.value, my_work.count, my_work.detail,
        queue.value, queue.count, queue.detail,
        register.value, register.count, register.detail,
        expected, missing,
        health.get(sr.MY_WORK, NV),
        health.get(sr.CENTRAL_TASK_QUEUE, NV),
        health.get(sr.PH_DAILY_REGISTER, NV),
        result, basis,
    ]
    assert len(row) == len(QA_0900_HEADERS), (len(row),
                                              len(QA_0900_HEADERS))
    return row


def qa_1500_row(*, approved_23: list, work_date: str, staff_id,
                tasks: list, register, my_work_updated: int) -> list:
    """The 23 approved values, then the 14 appended.

    `approved_23` is produced by the existing engine and passed through
    untouched. This function appends; it never recomputes one of them.
    """
    if len(approved_23) != len(EOD_APPROVED_23):
        raise ValueError(
            f"the approved EOD block must be exactly "
            f"{len(EOD_APPROVED_23)} values, got {len(approved_23)}. "
            f"The 23 are a published contract and are not rebuilt here.")

    assigned = [t for t in tasks if t.counts_as_assigned]
    delivered = [t for t in assigned if sr.MY_WORK in t.sources]
    published = [t for t in tasks
                 if sr.CENTRAL_TASK_QUEUE in t.sources and t.bp_ref]
    drafts = [t for t in tasks
              if t.reconciliation == sr.QUEUE_DRAFT_ONLY]
    failed = [t for t in tasks
              if t.reconciliation == sr.QUEUE_BP_NOT_ON_BOARD]

    reg_ok = register is not None and register.health == phdr.HEALTH_OK
    first = register.first_submitted if reg_ok else None

    row = list(approved_23) + [
        f"{work_date}:1500:{staff_id}",
        len(assigned), len(delivered), my_work_updated,
        len(published), len(drafts), len(failed),
        (("YES" if register.tasks else "NO") if reg_ok else NV),
        (str(first) if first else ("" if reg_ok else NV)),
        (register.task_count if reg_ok else NV),
        (register.hours if reg_ok else NV),
        (register.product_ids if reg_ok else NV),
        (register.with_proof_url if reg_ok else NV),
        (register.late_tasks if reg_ok else NV),
    ]
    assert len(row) == len(QA_1500_HEADERS), (len(row),
                                              len(QA_1500_HEADERS))
    return row


def detail_row(*, task, work_date: str, employee: str,
               source_health: str = "OK",
               eod_validation: str = NV) -> list:
    """One canonical task.

    `eod_validation` is the one new column, added 2026-12-03. It defaults
    to NOT_VERIFIABLE rather than to an empty string or an optimistic
    value: a caller that has not run the comparison has not learned that
    the employee failed to submit, and the two must not look alike.
    """
    a = task.assessment
    row = [
        f"{work_date}:{task.key}", work_date, employee,
        task.staff_id if task.staff_id is not None else NV,
        task.source_label, task.source_type,
        task.bp_ref or "",
        task.queue_task_id or "",
        task.register_row_id if task.register_row_id is not None else "",
        task.description, task.assigned_at, task.priority, task.deadline,
        task.status,
        a.proof if a else NV,
        a.state if a else NV,
        task.reconciliation,
        ", ".join(task.related_keys),
        source_health, task.note,
        eod_validation,
    ]
    assert len(row) == len(DETAIL_HEADERS), (len(row), len(DETAIL_HEADERS))
    return row


def register_row(*, task, work_date: str, employee: str,
                 identity, late_label: str) -> list:
    """One register record, with claim and proof kept apart."""
    a = task.assessment
    row = [
        f"{work_date}:PHDR-{task.register_row_id}", work_date, employee,
        staff_id_cell(identity),
        task.alloc_employee_id, task.register_row_id, task.task_no,
        task.category, task.account, task.platform, task.seller_account,
        task.marketplace,
        task.description, task.outcome, task.status, task.priority,
        task.hours, task.product_id_count,
        a.proof if a else NV,
        # Nothing in this project opens a proof link.
        "NO" if a else NV,
        task.review if (task.review or "").strip() else NV,
        str(task.submitted_at or ""), late_label,
        str(task.updated_at or ""),
        ("YES" if task.self_entered else
         ("NO" if task.self_entered is False else NV)),
        a.state if a else NV,
        a.reason if a else NV,
    ]
    assert len(row) == len(REGISTER_HEADERS), (len(row),
                                               len(REGISTER_HEADERS))
    return row


def escalation_rows(history) -> list:
    rows = history.all_rows()
    for row in rows:
        if len(row) != len(es.HEADERS):
            raise ValueError(
                f"escalation row is {len(row)} wide, expected "
                f"{len(es.HEADERS)}: {row[:3]}")
    return rows


# ---------------------------------------------------------------------------
# Basis: how a reading was obtained
# ---------------------------------------------------------------------------

AT_CUTOFF = "AT_CUTOFF"
RETROSPECTIVE = "RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT"


def snapshot_basis(run_at, cutoff_at, *, tolerance_minutes: int = 5) -> str:
    """Was this reading taken at the cutoff, or later?

    A run that starts within a few minutes of the cutoff is the
    checkpoint. Anything later is a retrospective verification and says
    so in its own column - because a midday query presented as a 09:00
    observation would absorb every task created after 09:00 and nobody
    reading the tab could tell.
    """
    if run_at is None or cutoff_at is None:
        return RETROSPECTIVE
    delta = (run_at - cutoff_at).total_seconds() / 60.0
    return AT_CUTOFF if -1 <= delta <= tolerance_minutes else RETROSPECTIVE


# ---------------------------------------------------------------------------
# 6b. EOD Summary, per-work-card layout (approved 2026-12-01)
#
# The 27-column version carried reconciliation counts a supervisor did not
# ask for and flattened every work card into one "EOD Reported Work" cell,
# so the thing the tab exists to show - what the employee actually typed
# into the PH Dashboard - could not be read card by card.
#
# This layout is ONE ROW PER WORK CARD, straight off
# `ph_dashboard.public.daily_task` via `collector.ph_daily_register`.
#
# Three decisions from the requester, 2026-12-01:
#   1. No "Work Result" column. `daily_task.outcome` is not a result - its
#      top values are "Platform: Amazon" (2623), "Platform: eBay" (977) -
#      so a Result heading over it would mislead. There is no result field
#      in the source, so the column is absent rather than empty.
#   2. `Work Status` carries the source's own word (only "Done" and
#      "In Progress" exist in 4,839 rows). BLOCKED is NOT synthesised from
#      a non-empty `blocker`; that text is shown in `Validation Notes`.
#   3. An empty `proof` reads `NO PROOF`, not blank, so "no link" cannot be
#      mistaken for "not yet looked at".
# ---------------------------------------------------------------------------

def submission_state(*, activities: int, source_ok: bool) -> str:
    """Phase 4 A: did the employee file, as far as we can actually tell?

    `source_ok` first, always. The register not answering is not evidence
    of non-submission, and reporting one as the other is the single worst
    thing this tab can do to an employee.
    """
    if not source_ok:
        return SUBMISSION_UNKNOWN
    return SUBMITTED if activities > 0 else NOT_SUBMITTED


def eod_card_key(work_date: str, staff_id, register_row_id=None) -> str:
    """`<work date>:<staff id>:<register row id>`, or `:NONE` for the
    single row that stands for an employee who filed nothing.

    Keyed on the register's row id so a reread upserts the same card, and
    so every displayed row can be traced to its source record. An employee
    with no cards still gets exactly one stable key, which is what stops a
    rerun appending a second "nothing filed" row for them.
    """
    tail = "NONE" if register_row_id in (None, "") else str(register_row_id)
    return f"{work_date}:{staff_id}:{tail}"


def _ids_cell(card) -> str:
    ids = list(getattr(card, "product_ids", ()) or ())
    return ", ".join(str(i) for i in ids)


def _notes_cell(card) -> str:
    """Blocker text and any reviewer comment, labelled. Decision 2: the
    blocker is shown, never folded into Work Status."""
    bits = []
    blocker = str(getattr(card, "blocker", "") or "").strip()
    if blocker:
        bits.append(f"BLOCKER: {blocker}")
    comment = str(getattr(card, "review_comment", "") or "").strip()
    if comment:
        bits.append(f"REVIEW COMMENT: {comment}")
    return " | ".join(bits)


def eod_card_rows(outcome, cards, *, validated_at: str,
                  source_ok: bool = True) -> list:
    """Every row this employee contributes to the card-level EOD Summary.

    One row per work card, in the register's own `task_no` order so the
    tab reads in the order the employee entered them. An employee with no
    cards gets ONE row carrying their submission state and nothing
    invented in the card columns - they are not dropped, because "this
    person filed nothing" is the finding a supervisor most needs to see.

    Nothing here judges the work. `EOD Status` is the existing
    REVIEW/BLOCKED outcome, never PASS: no scoring policy is approved.
    """
    cards = sorted(cards or [], key=lambda c: getattr(c, "task_no", 0))
    state = submission_state(activities=len(cards), source_ok=source_ok)
    count = len(cards)
    common_head = [outcome.work_date, outcome.employee, outcome.staff_id,
                   state, outcome.submitted_at, outcome.timeliness, count]
    common_tail = [outcome.result, validated_at]

    if not cards:
        #: Eight blanks: the eight card columns, Work Category..Proof Link.
        #: Blank rather than NO_PROOF - there is no card, so there is no
        #: proof to be missing.
        return [[eod_card_key(outcome.work_date, outcome.staff_id)]
                + common_head
                + [""] * 8
                + common_tail + [outcome.reason]]

    rows = []
    for c in cards:
        proof = str(getattr(c, "proof", "") or "").strip()
        rows.append(
            [eod_card_key(outcome.work_date, outcome.staff_id,
                          getattr(c, "register_row_id", None))]
            + common_head
            + [getattr(c, "category", ""), getattr(c, "account", ""),
               getattr(c, "description", ""), _ids_cell(c),
               getattr(c, "hours", 0), getattr(c, "status", ""),
               getattr(c, "priority", ""), proof or NO_PROOF]
            + common_tail + [_notes_cell(c)])
    return rows
