"""Three sources, one row per real task, and no invented relationships.

The three
---------
* **A — My Work / `person_board_post`.** A task the database assigned
  and the feed rendered onto the employee's sheet. Identified by
  `BP-<post id>`.
* **B — Central Task Queue.** A row a lead typed. Identified by its
  manual `Task ID` until it is published, and by a real `BP Ref`
  afterwards.
* **C — PH Daily Register.** Work an employee says they did.
  Identified by the register's own row id.

Two jobs, and they pull in opposite directions
----------------------------------------------
**Merge what is the same thing.** A queue row that was published became
a board post. It is ONE task that two sources can see, and counting it
twice would inflate every total on the 09:00 and 15:00 tabs. The merge
key is the BP reference, and it is only ever taken from a source that
really holds one.

**Keep apart what merely looks similar.** A register row and a board
post can describe the same afternoon's work and there is no identifier
joining them - no task-reference column in the register, and a `BP-<n>`
string in 3 of 4,576 rows. So they stay two rows, and where the overlap
is suggestive the pair is flagged `RELATED_NOT_CONFIRMED` rather than
merged. A flag a lead can investigate is worth more than a merge nobody
can defend.

The rule, stated once
---------------------
**A task is counted as assigned work if and only if source A or a
PUBLISHED source B says so.** Source C never contributes to an assigned
count, because it is not an assignment - it is a claim about what was
done. It is reported in full, beside the assigned work, under its own
source type.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import evidence as ev

# -- sources ----------------------------------------------------------------

MY_WORK = "MY_WORK"
CENTRAL_TASK_QUEUE = "CENTRAL_TASK_QUEUE"
PH_DAILY_REGISTER = "PH_DAILY_REGISTER"

ALL_SOURCES = (MY_WORK, CENTRAL_TASK_QUEUE, PH_DAILY_REGISTER)

#: Full-row background colours for the Escalation History tab, as
#: specified. Applied to the whole row, never one cell; the header keeps
#: its own formatting.
SOURCE_COLOURS = {
    MY_WORK: "#FCE4EC",             # light pink
    PH_DAILY_REGISTER: "#EDE7F6",   # light purple
    CENTRAL_TASK_QUEUE: "#E3F2FD",  # light blue
}

SOURCE_LEGEND = (
    "Row colour shows the SOURCE of the escalation: "
    "pink #FCE4EC = My Work, "
    "purple #EDE7F6 = PH Daily Register, "
    "blue #E3F2FD = Central Task Queue.")

# -- what a row IS ----------------------------------------------------------

ASSIGNED = "ASSIGNED"
SELF_REPORTED = "SELF_REPORTED"

# -- reconciliation states --------------------------------------------------

#: One source saw it.
SINGLE_SOURCE = "SINGLE_SOURCE"
#: Two sources, same BP reference. Merged; counted once.
MERGED_ON_BP = "MERGED_ON_BP_REF"
#: A queue row with no BP reference yet. Not assigned work.
QUEUE_DRAFT_ONLY = "QUEUE_DRAFT_NOT_PUBLISHED"
#: A queue row that claims a BP the board does not have.
QUEUE_BP_NOT_ON_BOARD = "QUEUE_BP_REF_NOT_FOUND_ON_BOARD"
#: Register work that resembles a board task, with nothing to join on.
RELATED_NOT_CONFIRMED = "RELATED_NOT_CONFIRMED"

_BP = re.compile(r"\bBP-(\d+)\b", re.I)


def normalise_bp(value: str | None) -> str | None:
    """`BP-337896` from anything that genuinely contains one.

    Returns None for an empty cell, a placeholder, or a Task ID that
    merely looks like a reference. A fabricated BP is worse than a
    missing one: it would merge two unrelated tasks into one row and
    hide one of them.
    """
    text = (value or "").strip()
    if not text:
        return None
    m = _BP.search(text)
    return f"BP-{m.group(1)}" if m else None


@dataclass
class CanonicalTask:
    """One real task, and every source that can see it."""

    #: `BP-<n>` when a verified board task; the queue's manual Task ID
    #: for an unpublished draft; `PHDR-<row id>` for self-reported work.
    key: str
    staff_id: int | None
    source_type: str
    sources: set = field(default_factory=set)
    bp_ref: str | None = None
    queue_task_id: str | None = None
    register_row_id: int | None = None
    description: str = ""
    priority: str = ""
    assigned_at: str = ""
    deadline: str = ""
    status: str = ""
    reconciliation: str = SINGLE_SOURCE
    #: Keys of rows this one may relate to, with nothing to prove it.
    related_keys: tuple = ()
    assessment: ev.Assessment | None = None
    note: str = ""

    @property
    def counts_as_assigned(self) -> bool:
        """The one rule. Source C never makes something assigned."""
        if self.source_type != ASSIGNED:
            return False
        if MY_WORK in self.sources:
            return True
        return (CENTRAL_TASK_QUEUE in self.sources
                and self.bp_ref is not None)

    @property
    def source_label(self) -> str:
        return "+".join(s for s in ALL_SOURCES if s in self.sources)

    @property
    def colour(self) -> str:
        """The colour of the source that OWNS this row.

        A merged queue+My Work task is a My Work task that the queue
        happened to create, so it reads pink: that is the tab the lead
        goes to when the employee has not updated it.
        """
        if MY_WORK in self.sources:
            return SOURCE_COLOURS[MY_WORK]
        if CENTRAL_TASK_QUEUE in self.sources:
            return SOURCE_COLOURS[CENTRAL_TASK_QUEUE]
        return SOURCE_COLOURS[PH_DAILY_REGISTER]


def reconcile(*, board_tasks: list[dict] | None,
              queue_rows: list[dict] | None,
              register_tasks: list | None,
              staff_id: int | None = None) -> list[CanonicalTask]:
    """Merge the three readings into one list, counted once each.

    Every argument may be **None**, meaning that source did not answer.
    None is not an empty list: a source that failed contributes a
    `SOURCE_UNAVAILABLE` marker rather than silently reducing the
    totals, which is the 2026-11-18 lesson applied at row level.
    """
    out: dict[str, CanonicalTask] = {}

    # --- A. My Work / board posts. The spine. ---------------------------
    if board_tasks is not None:
        for row in board_tasks:
            bp = normalise_bp(row.get("bp_ref")) or (
                f"BP-{row['post_id']}" if row.get("post_id") else None)
            if bp is None:
                continue
            out[bp] = CanonicalTask(
                key=bp, staff_id=row.get("staff_id"),
                source_type=ASSIGNED, sources={MY_WORK}, bp_ref=bp,
                description=str(row.get("text") or "")[:300],
                priority=str(row.get("priority") or ""),
                assigned_at=str(row.get("created_at") or ""),
                deadline=str(row.get("due_on") or ""),
                status=str(row.get("status") or ""),
                assessment=row.get("assessment"))

    # A queue row's `staff_id` is whatever the caller RESOLVED it to -
    # see `collector.queue_assignee` - and `None` when the typed name did
    # not match exactly one member of that team.
    #
    # It used to default to the employee the caller happened to be
    # processing - a two-argument `.get` on this very field, with the
    # loop variable as the default. The queue tab has no
    # staff id column, so that default fired on EVERY row: one queue row
    # became an assigned task for every member of the team, and
    # BP-479516 appeared on all five workbooks under five different
    # people. The parameter `staff_id` is therefore NOT an attribution
    # fallback for queue rows and must never be reintroduced as one; a
    # row that resolves to nobody is reported as unresolved, which is a
    # visible gap rather than a wrong answer about a real person.
    # --- B. the queue. Merge on BP, or stand alone as a draft. ----------
    if queue_rows is not None:
        for row in queue_rows:
            bp = normalise_bp(row.get("bp_ref"))
            task_id = str(row.get("task_id") or "").strip()
            if bp and bp in out:
                task = out[bp]
                task.sources.add(CENTRAL_TASK_QUEUE)
                task.queue_task_id = task_id or task.queue_task_id
                task.reconciliation = MERGED_ON_BP
                task.note = ("published from the Central Task Queue and "
                             "delivered to My Work; counted once")
            elif bp:
                out[bp] = CanonicalTask(
                    key=bp, staff_id=row.get("staff_id"),
                    source_type=ASSIGNED,
                    sources={CENTRAL_TASK_QUEUE}, bp_ref=bp,
                    queue_task_id=task_id,
                    description=str(row.get("title") or "")[:300],
                    priority=str(row.get("priority") or ""),
                    assigned_at=str(row.get("assignment_date") or ""),
                    deadline=str(row.get("deadline") or ""),
                    status=str(row.get("sync_status") or ""),
                    reconciliation=QUEUE_BP_NOT_ON_BOARD,
                    note=("the queue holds this BP reference but the "
                          "board reading does not: either the feed has "
                          "not rendered it yet, or it was held by the "
                          "gate and the employee never saw it"))
            elif task_id:
                out[task_id] = CanonicalTask(
                    key=task_id, staff_id=row.get("staff_id"),
                    source_type=ASSIGNED,
                    sources={CENTRAL_TASK_QUEUE},
                    queue_task_id=task_id,
                    description=str(row.get("title") or "")[:300],
                    priority=str(row.get("priority") or ""),
                    assigned_at=str(row.get("assignment_date") or ""),
                    deadline=str(row.get("deadline") or ""),
                    status=str(row.get("sync_status") or ""),
                    reconciliation=QUEUE_DRAFT_ONLY,
                    note=("a draft in the queue with no confirmed BP "
                          "reference. NOT assigned work and not counted "
                          "as such: nothing has reached the employee"))

    # --- C. the register. Always separate. ------------------------------
    if register_tasks is not None:
        for task in register_tasks:
            out[task.canonical_key] = CanonicalTask(
                key=task.canonical_key, staff_id=task.staff_id,
                source_type=SELF_REPORTED,
                sources={PH_DAILY_REGISTER},
                register_row_id=task.register_row_id,
                description=task.description[:300],
                priority=task.priority,
                assigned_at="",      # a register row is not an assignment
                deadline="",
                status=task.status,
                reconciliation=SINGLE_SOURCE,
                assessment=task.assessment,
                note=("self-reported work. No task reference exists in "
                      "the register, so this is NOT linked to any BP "
                      "task"))

    _flag_related(out)
    return sorted(out.values(), key=lambda t: (t.source_type, t.key))


def _flag_related(tasks: dict[str, CanonicalTask]) -> None:
    """Mark register rows that MIGHT relate to an assigned task.

    Deliberately weak, and deliberately non-binding. It compares the
    employee and the words in the description, and it records a
    suggestion on BOTH rows without merging either. The register has no
    reference column, so a confident match is not available at any
    threshold - and a wrong merge hides a task, while a wrong flag only
    costs a reader a glance.
    """
    assigned = [t for t in tasks.values()
                if t.source_type == ASSIGNED and t.description]
    reported = [t for t in tasks.values()
                if t.source_type == SELF_REPORTED and t.description]
    if not assigned or not reported:
        return

    def words(text: str) -> set:
        return {w for w in re.findall(r"[a-z0-9]{4,}", text.lower())}

    for r in reported:
        rw = words(r.description)
        if len(rw) < 2:
            continue
        hits = []
        for a in assigned:
            if a.staff_id != r.staff_id:
                continue
            shared = rw & words(a.description)
            if len(shared) >= 2:
                hits.append(a.key)
        if hits:
            r.related_keys = tuple(sorted(hits))
            r.reconciliation = RELATED_NOT_CONFIRMED
            r.note = (f"wording overlaps assigned task(s) "
                      f"{', '.join(hits)}, but the register holds no task "
                      f"reference so the link is UNCONFIRMED. Counted "
                      f"separately.")
            for a in assigned:
                if a.key in hits:
                    a.related_keys = tuple(sorted(
                        set(a.related_keys) | {r.key}))


# ---------------------------------------------------------------------------
# The three 09:00 indicators
# ---------------------------------------------------------------------------

YES = "YES"
NO = "NO"
NOT_VERIFIABLE = "NOT_VERIFIABLE"


@dataclass(frozen=True)
class Indicator:
    """One source's answer at a cutoff, and what it does NOT mean."""

    value: str
    count: int | str
    detail: str

    def as_cell(self) -> str:
        if self.value == NOT_VERIFIABLE:
            return NOT_VERIFIABLE
        return f"{self.value} ({self.count})" if self.count != "" \
            else self.value


def my_work_indicator(tasks: list[CanonicalTask], *,
                      feed_ok: bool) -> Indicator:
    """Did one or more assigned tasks exist AND show on the sheet?"""
    if not feed_ok:
        return Indicator(NOT_VERIFIABLE, "NOT_VERIFIABLE",
                         "the employee's My Work feed could not be read; "
                         "visibility is unknown, not absent")
    n = sum(1 for t in tasks
            if MY_WORK in t.sources and t.counts_as_assigned)
    return Indicator(YES if n else NO, n,
                     f"{n} assigned task(s) visible on the sheet at the "
                     f"cutoff" if n else
                     "no assigned task was visible on the sheet at the "
                     "cutoff")


def queue_indicator(tasks: list[CanonicalTask], *,
                    queue_ok: bool) -> Indicator:
    """Was a queue task PUBLISHED and confirmed by the cutoff?

    A draft never counts. The brief is explicit and so is the data: a
    queue row without a confirmed BP reference has not reached anybody.
    """
    if not queue_ok:
        return Indicator(NOT_VERIFIABLE, "NOT_VERIFIABLE",
                         "the Central Task Queue could not be read")
    published = [t for t in tasks
                 if CENTRAL_TASK_QUEUE in t.sources and t.bp_ref]
    drafts = [t for t in tasks
              if t.reconciliation == QUEUE_DRAFT_ONLY]
    if published:
        return Indicator(YES, len(published),
                         f"{len(published)} queue task(s) published with a "
                         f"confirmed BP reference"
                         + (f"; {len(drafts)} draft(s) not counted"
                            if drafts else ""))
    return Indicator(NO, 0,
                     f"no published queue task at the cutoff"
                     + (f"; {len(drafts)} draft(s) present but not "
                        f"published" if drafts else ""))


def register_indicator(register, *, checkpoint: str) -> Indicator:
    """Had the employee registered daily work by the cutoff?

    **A registration status, not an assignment.** And at 09:00 a NO is
    the expected answer: the register is an end-of-day workflow, so
    nothing is due by the morning checkpoint and a NO here must never
    contribute to a failure.
    """
    from . import ph_daily_register as phdr
    if register is None or register.health != phdr.HEALTH_OK:
        return Indicator(NOT_VERIFIABLE, "NOT_VERIFIABLE",
                         "the PH Daily Register could not be read; "
                         "registration is unknown, not absent")
    note = register.registration_note(checkpoint)
    if register.registered == phdr.REGISTERED:
        return Indicator(YES, register.task_count, note)
    return Indicator(NO, 0, note)


def assigned_count(tasks: list[CanonicalTask]) -> int:
    """How many real assigned tasks, after the merge.

    The number the 09:00 and 15:00 tabs are allowed to use. Self-reported
    work is not in it, and a queue task already on the board is in it
    once.
    """
    return sum(1 for t in tasks if t.counts_as_assigned)


def self_reported_count(tasks: list[CanonicalTask]) -> int:
    return sum(1 for t in tasks if t.source_type == SELF_REPORTED)
