"""
Reconcile the Central Task Queue against what actually happened.

This is the morning half of the pair. The 17:45 pass submits; this pass,
at 08:30 the next working day, answers four questions about the evening
before and reports them without changing anybody's work:

1. **Did every submission that happened get its BP Ref written back?**
   The write-back is two cells in a Google Sheet and it can fail on its
   own, after `fn_task_submit` has already created the task. A queue row
   can therefore read PENDING_SYNC while a real task exists for a real
   person. That is recoverable, and recovering it is what stops the next
   pass submitting the task a second time.

2. **Did the task reach the employee?** A saved task is not a delivered
   task: the Prime gate can hold it, and the feed can simply not have
   carried it yet.

3. **Which approved tasks are still waiting to be submitted?**

4. **Which rows need a human?** A queue row that has already produced two
   posts cannot be repaired by a program - it no longer names one task.

Everything here is a pure function over data someone else read. It opens
no connection, writes nothing, and never decides to submit: the caller
does that, through the same idempotency gate the evening pass uses.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import task_delivery as td
from . import task_identity as ti

# --- what one queue row turned out to be ----------------------------------
DELIVERED = "DELIVERED"                   # on the employee's own sheet
AWAITING_FEED = "AWAITING_FEED"           # saved and open, not yet carried
BP_REF_MISSING = "BP_REF_MISSING"         # submitted; the sheet does not know
HELD_BY_GATE = "HELD_BY_GATE"             # has a post id, will never arrive
WRONG_EMPLOYEE = "WRONG_EMPLOYEE"         # routed to somebody else
AWAITING_SUBMISSION = "AWAITING_SUBMISSION"
FEED_UNREADABLE = "FEED_UNREADABLE"       # source fault, not a delivery fault
NEEDS_HUMAN = "NEEDS_HUMAN"
NOT_ELIGIBLE = "NOT_ELIGIBLE"             # closed, cancelled or already done

#: The states that mean "a real task exists in person_board_post".
HAS_POST = (DELIVERED, AWAITING_FEED, BP_REF_MISSING, HELD_BY_GATE,
            WRONG_EMPLOYEE, FEED_UNREADABLE)

#: Queue statuses that take a row out of scope for submission entirely.
CLOSED_STATUSES = ("VERIFIED_COMPLETED", "CANCELLED", "SYSTEM_CLOSED")


@dataclass
class RowFinding:
    """One queue row, as the morning found it."""

    temp_ref: str
    staff_id: int | None
    state: str
    reason: str
    bp_ref: str | None = None
    sheet_bp_ref: str | None = None
    #: True when this pass can repair the row by itself, by writing the
    #: reference it found back into the queue. Nothing is submitted.
    recoverable_writeback: bool = False
    findings: list[dict] = field(default_factory=list)

    def as_row(self) -> dict:
        return {
            "Queue Task ID": self.temp_ref,
            "Staff ID": self.staff_id or "",
            "BP Ref": self.bp_ref or "",
            "On The Sheet": self.sheet_bp_ref or "",
            "State": self.state,
            "Recoverable": "yes" if self.recoverable_writeback else "",
            "Reason": self.reason[:200],
        }


@dataclass
class ReconcileReport:
    rows: list[RowFinding] = field(default_factory=list)
    feeds: list[dict] = field(default_factory=list)
    #: MIRRORED rows seen and deliberately not reconciled. They mirror a
    #: task that already exists with its own BP Ref, so there is nothing to
    #: reconcile - but they are counted rather than silently dropped, so a
    #: reader can tell "no mirrors on the tab" from "mirrors ignored".
    mirrors_skipped: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for r in self.rows:
            out[r.state] = out.get(r.state, 0) + 1
        return out

    def recoverable(self) -> list[RowFinding]:
        return [r for r in self.rows if r.recoverable_writeback]

    def awaiting_submission(self) -> list[RowFinding]:
        return [r for r in self.rows if r.state == AWAITING_SUBMISSION]

    def needs_human(self) -> list[RowFinding]:
        return [r for r in self.rows if r.state == NEEDS_HUMAN]

    def delivered(self) -> list[str]:
        return [r.bp_ref for r in self.rows
                if r.state == DELIVERED and r.bp_ref]

    @property
    def clean(self) -> bool:
        """Nothing for anyone to do."""
        return not (self.recoverable() or self.needs_human())


def source_ref_for(temp_ref: str, *, team: str | None = None) -> str:
    """The idempotency key a queue row's submission carries.

    One definition, used by the evening pass and the morning pass alike. If
    these two ever disagreed, the morning would not find last night's work
    and would submit it again.

    `team` selects the namespace (`collector.publish_profile`). Omitted,
    it is Team 18 - so this returns exactly what it always returned, and
    the prefix two teams must never share is decided in one place.

    A MIRRORED row is refused outright. `TEAM18-QUEUE-BOT-BP-312076` would
    look like a perfectly good idempotency token and match nothing in
    `person_board_post`, so `existing_submission` would report "never
    submitted" and a second task would be created for work the employee
    already has. Raising here is the last of three guards - `eligible_rows`
    rejects the identity and `queue_intake` classifies it IMPORTED - and
    the only one that still holds if somebody calls this directly.
    """
    if ti.is_imported_ref(temp_ref):
        raise ti.TaskRefError(
            f"{temp_ref} mirrors a task that already exists; it has no "
            f"queue idempotency key and must never be submitted from the "
            f"Central Task Queue")
    # `team` omitted is Team 18, and returns byte-for-byte what this
    # function returned before a second team existed. Every Team 18
    # call site is therefore untouched, and
    # test_publish_profile.py::test_team18_source_ref_is_unchanged
    # fails if that stops being true.
    from . import publish_profile as pp
    return pp.get_profile(team).source_ref_for(temp_ref)


def sibling_source_refs(source_ref: str) -> list[str]:
    """Every key the task behind `source_ref` could already be filed under.

    `source_ref` ITSELF first - the key this submission actually carries,
    never one rebuilt from the Task ID - then that same trailing id under
    every other configured namespace. This is not belt-and-braces; it is
    the only thing standing between a namespace correction and a duplicate
    task for a real person.

    `TMP-DM-0001` was submitted on 2026-11-27 as
    `TEAM18-QUEUE-TMP-DM-0001` (BP-589157) because the publisher stamped
    Team 18's prefix on a Digital Marketing row. Correct the prefix, look
    up only `DM-QUEUE-TMP-DM-0001`, find nothing, read `NOT_SUBMITTED` -
    and Dilaksi is handed the same task a second time. The fix causes the
    harm. So the lookup follows the id behind the prefix.

    A foreign-namespace hit is a REAL prior submission, not a coincidence:
    the trailing id is already unique across teams (`TMP-DM-` vs
    `TMP-18-`, `collector.task_id_namespace`), so
    `TEAM18-QUEUE-TMP-DM-0001` can only have been built from this row.

    Taking the id from the reference rather than from the sheet's Task ID
    cell matters: the two can differ, and the reference is the one the
    database was asked about.
    """
    from . import publish_profile as pp
    ref = (source_ref or "").strip()
    out = [ref] if ref else []
    own = pp.profile_for_source_ref(ref)
    task_id = ref[len(own.queue_ref_prefix):]
    if not task_id:
        return out
    for key in sorted(pp.load_profiles()):
        other = pp.get_profile(key).source_ref_for(task_id)
        if other not in out:
            out.append(other)
    return out


def reconcile_row(row: dict, *, posts: list[dict] | None,
                  sheet=None, lookup_failed: str | None = None,
                  missing_fields: list[str] | None = None) -> RowFinding:
    """Work out what became of one queue row.

    `row`     the queue row, with `temp_ref`, `staff_id`, `sync_status`,
              `bp_ref` (whatever the sheet holds now) and optionally
              `queue_status` (the sheet's own Current Status column).
    `posts`   every `person_board_post` row carrying this row's source_ref,
              as `task_delivery.FIND_BY_SOURCE_REF_SQL` returns them.
    `sheet`   the assignee's `mywork_sheet.MyWorkSheet`, or None if it was
              not read.
    `missing_fields`
              the required fields this row leaves empty, from
              `collector.queue_intake`. Given, a row with nothing
              submitted is reported as out of scope rather than
              "validated and still waiting", which would be a false
              claim about a row the gate would refuse.
    """
    temp_ref = str(row.get("temp_ref") or "").strip()
    staff_id = row.get("staff_id")
    sheet_ref = (str(row.get("bp_ref") or "").strip() or None)
    status = str(row.get("sync_status") or "").strip()
    queue_status = str(row.get("queue_status") or "").strip().upper()

    if not ti.is_temp_ref(temp_ref):
        return RowFinding(
            temp_ref or "(no id)", staff_id, NEEDS_HUMAN,
            "the row has no usable Task ID, so nothing can be matched to "
            "it. Issue one with automation/issue_task_ids.py.",
            findings=[{"code": "MISSING_TEMP_REF"}])

    dup = td.existing_submission(posts, source_ref=source_ref_for(temp_ref),
                                 lookup_failed=lookup_failed)

    if dup.state == td.ALREADY_DUPLICATED:
        return RowFinding(
            temp_ref, staff_id, NEEDS_HUMAN, dup.reason,
            sheet_bp_ref=sheet_ref,
            findings=[{"code": "ALREADY_DUPLICATED", "detail": dup.reason}])

    if dup.state == td.DUPLICATE_UNPROVEN:
        return RowFinding(
            temp_ref, staff_id, NEEDS_HUMAN, dup.reason,
            sheet_bp_ref=sheet_ref,
            findings=[{"code": "DUPLICATE_UNPROVEN", "detail": dup.reason}])

    if dup.state == td.NOT_SUBMITTED:
        if queue_status in CLOSED_STATUSES:
            return RowFinding(
                temp_ref, staff_id, NOT_ELIGIBLE,
                f"the queue row reads {queue_status}, so it is out of scope "
                f"for submission", sheet_bp_ref=sheet_ref)
        if status == ti.SYNC_FAILED:
            return RowFinding(
                temp_ref, staff_id, NEEDS_HUMAN,
                "the row is marked SYNC_FAILED and no post carries its "
                "source_ref, so the submission never landed. A human should "
                "decide whether to retry it.", sheet_bp_ref=sheet_ref,
                findings=[{"code": "SYNC_FAILED_NO_POST"}])
        if sheet_ref:
            return RowFinding(
                temp_ref, staff_id, NEEDS_HUMAN,
                f"the queue row claims {sheet_ref} but no post carries this "
                f"row's source_ref. The reference on the sheet cannot be "
                f"confirmed and must not be trusted.",
                sheet_bp_ref=sheet_ref,
                findings=[{"code": "UNCONFIRMED_BP_REF"}])
        if missing_fields:
            return RowFinding(
                temp_ref, staff_id, NOT_ELIGIBLE,
                f"not submitted, and not yet submittable: "
                f"{len(missing_fields)} required field(s) empty "
                f"({', '.join(missing_fields)}). The lead who entered the "
                f"row has to fill them in.", sheet_bp_ref=sheet_ref,
                findings=[{"code": "REQUIRED_FIELDS_MISSING",
                           "detail": ", ".join(missing_fields)}])
        return RowFinding(
            temp_ref, staff_id, AWAITING_SUBMISSION,
            "validated and still waiting: no task has been created for this "
            "row yet.", sheet_bp_ref=sheet_ref)

    # --- a post exists -----------------------------------------------------
    bp_ref = dup.bp_ref
    post = dup.row or {}
    check = td.verify_saved(post, intended_staff_id=int(staff_id or 0),
                            bp_ref=bp_ref)
    # The sheet does not know the reference the database can prove.
    missing_writeback = (sheet_ref != bp_ref) or status != ti.SYNCED

    if check.state == td.FAILED:
        codes = [f["code"] for f in check.findings]
        state = (WRONG_EMPLOYEE if "WRONG_EMPLOYEE_ROUTING" in codes
                 else HELD_BY_GATE if "HELD_BY_GATE" in codes
                 else NEEDS_HUMAN)
        return RowFinding(
            temp_ref, staff_id, state, check.reason, bp_ref=bp_ref,
            sheet_bp_ref=sheet_ref,
            # Worth writing back even so: the reference is the only way a
            # human can find the held or misrouted task afterwards.
            recoverable_writeback=missing_writeback,
            findings=list(check.findings))

    if sheet is None:
        return RowFinding(
            temp_ref, staff_id, AWAITING_FEED,
            f"{bp_ref} is saved, open and routed to the intended employee. "
            f"Delivery not checked: the employee's My Work sheet was not "
            f"read.", bp_ref=bp_ref, sheet_bp_ref=sheet_ref,
            recoverable_writeback=missing_writeback)

    seen = td.verify_sheet_visible(sheet, bp_ref=bp_ref,
                                   intended_staff_id=int(staff_id or 0))
    state = {
        td.SHEET_VISIBLE: DELIVERED,
        td.FEED_PUBLISHED: AWAITING_FEED,
        td.FAILED: NEEDS_HUMAN,
    }.get(seen.state, NEEDS_HUMAN)
    if any(f["code"] == "FEED_UNAVAILABLE" for f in seen.findings):
        state = FEED_UNREADABLE
    return RowFinding(
        temp_ref, staff_id, state, seen.reason, bp_ref=bp_ref,
        sheet_bp_ref=sheet_ref, recoverable_writeback=missing_writeback,
        findings=list(seen.findings))


def feed_summary(sheets: dict) -> list[dict]:
    """One line per employee: can their feed be read, and how much is on it.

    P4 asks the morning pass to check employee feed delivery. A feed that
    cannot be read is reported as a source fault; it is never counted as
    the employee having no work, and never as a failed delivery.
    """
    out = []
    for staff_id, sheet in sorted(sheets.items(), key=lambda kv: int(kv[0])):
        if sheet is None:
            out.append({"Staff ID": staff_id, "Employee": "",
                        "Feed": "NOT_READ", "Tasks On Sheet": "",
                        "Detail": "no My Work source configured or read"})
            continue
        usable = bool(getattr(sheet, "usable", False))
        out.append({
            "Staff ID": staff_id,
            "Employee": getattr(sheet, "employee", "") or "",
            "Feed": "OK" if usable else "SOURCE_UNAVAILABLE",
            "Tasks On Sheet": len(sheet.by_ref()) if usable else "",
            "Detail": "" if usable else str(getattr(sheet, "detail", "")),
        })
    return out


def reconcile(rows: list[dict], *, posts_by_source_ref: dict,
              sheets: dict | None = None,
              lookup_failed: str | None = None,
              incomplete: dict[str, list[str]] | None = None,
              team: str | None = None
              ) -> ReconcileReport:
    """Reconcile every queue row. Order of the rows carries no meaning.

    `incomplete` maps a Task ID to the required fields it is missing.

    `team` selects the namespace the keys in `posts_by_source_ref` are in.
    Omitted, it is Team 18, so every existing call site is unchanged.

    It has to be passed, and that is not symmetry for its own sake: the
    caller filled that dict with `source_ref_for(temp_ref, team=team)`
    while this function rebuilt the key with **no** team, i.e. always
    Team 18's. For Digital Marketing the two never matched, so every DM
    row came back `NEEDS_HUMAN` - "the queue row claims BP-589157 but no
    post carries this row's source_ref" - about a task that is in
    `person_board_post` and that the caller had already fetched.
    """
    sheets = sheets or {}
    incomplete = incomplete or {}
    findings = []
    mirrors = []
    for row in rows:
        temp_ref = str(row.get("temp_ref") or "").strip()
        # A MIRRORED row is not a reconciliation input. It is a read-only
        # view of a task that already exists in `person_board_post` with
        # its own BP Ref, so there is no submission to confirm, no BP Ref
        # to recover and no idempotency key to look up - which is exactly
        # why `source_ref_for` raises on it.
        #
        # It used to be handed to `source_ref_for` anyway, and the raise
        # took the whole pass down: every 08:30 reconciliation crashed from
        # 2026-11-20, when the mirror rows were introduced, until this was
        # fixed on 2026-11-25. The guard was right and the call site was
        # wrong. Skipping here keeps all three duplicate-prevention guards
        # intact - `source_ref_for` still raises if anybody asks it for a
        # mirror's key, `eligible_rows` still rejects the identity, and
        # `queue_intake` still classifies the row IMPORTED.
        if ti.is_imported_ref(temp_ref):
            mirrors.append(temp_ref)
            continue
        posts = posts_by_source_ref.get(source_ref_for(temp_ref, team=team))
        staff_id = row.get("staff_id")
        sheet = sheets.get(staff_id) if staff_id is not None else None
        findings.append(reconcile_row(row, posts=posts, sheet=sheet,
                                      lookup_failed=lookup_failed,
                                      missing_fields=incomplete.get(temp_ref)))
    findings.sort(key=lambda f: (f.temp_ref, f.staff_id or 0))
    return ReconcileReport(rows=findings, feeds=feed_summary(sheets),
                           mirrors_skipped=sorted(mirrors))
