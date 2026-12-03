"""
F-12: keep the BP task reference as the identity of a task, end to end.

The existing snapshot query groups tasks by the fields the rules engine reads
and keeps only a count per group (`mcp_snapshot_queries.sql`, query 2). The
`post_id` is aggregated away, so by the time a row reaches a sheet the only
thing tying a status, a note and a proof link to a task is **the position of
the row**. Insert a row, let IMPORTDATA refresh in a different order, or let
one task drop out of scope, and column A, J and K silently describe a
different task.

This module is the other half: a task-grain record that carries
`BP-<post_id>` from collection, through the snapshot file, through
aggregation, into the report. Row order becomes a presentation detail that
can change freely without changing meaning.

It also provides the integrity checks the requirements ask for:

* duplicate BP references in one collection,
* tasks with no usable BP reference,
* a task id that is well formed but belongs to another team's queue,
* employee updates whose `item_id` points at a task that is not theirs, or at
  no task in scope at all,
* a reordering guard: the same tasks in a different order must produce the
  same per-task result.

Nothing here writes to a source system.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

#: `person_board_event.item_id` is literally 'BP-' || post_id. Case is
#: normalised; surrounding whitespace is tolerated because the value reaches
#: us through a spreadsheet cell in some paths.
_BP = re.compile(r"^\s*BP-(\d+)\s*$", re.IGNORECASE)

#: A task created in the Google Sheet before PostgreSQL has seen it. Phase 1
#: has no database, so a BP reference cannot exist yet - only PostgreSQL can
#: mint one. A temporary id is issued instead: team-scoped, zero-padded,
#: never reused, and never derived from a row number.
#:
#: The team segment is a **token**, not a number. Team 18 is a PH allocation
#: team and its token is `18`; Digital Marketing is a DEPARTMENT, has no row
#: in `ph_dashboard.ph_allocation_team` and therefore no team number, so its
#: token is the letters `DM` (`CONTRACT.md` §1.7). A numeric-only pattern
#: forced the DM queue either to invent team 18 or to invent a second
#: spelling of a task id, and it did both.
#: The team segment's own alternation, named once. Everything below is
#: built from it, so there is exactly one spelling of "what a team token
#: looks like" - a second spelling is how three files came to disagree
#: about `DM-TSK-` without anything failing.
_TOKEN_BODY = r"[0-9]+|[A-Za-z][A-Za-z0-9]*"

_TMP = re.compile(r"^\s*TMP-(" + _TOKEN_BODY + r")-(\d{4,})\s*$",
                  re.IGNORECASE)

#: A team token on its own.
_TEAM_TOKEN = re.compile(r"^(" + _TOKEN_BODY + r")$")

#: The same id shape with no anchors and no capture groups, for embedding
#: in a composite key: `publish_requests` builds a Request ID around it.
TEMP_REF_BODY = r"TMP-(?:" + _TOKEN_BODY + r")-\d{4,}"

DUPLICATE_BP_REF = "DUPLICATE_BP_REF"
MISSING_BP_REF = "MISSING_BP_REF"
ORPHAN_UPDATE = "ORPHAN_UPDATE"
FOREIGN_UPDATE = "FOREIGN_UPDATE"

#: A well-formed temporary id belonging to a DIFFERENT team than the tab it
#: was found on. Reported, never used and never overwritten: each tab is its
#: own sequence, so `TMP-18-0004` on the DM queue names a Team 18 task and
#: would quietly borrow its identity.
FOREIGN_TEAM_REF = "FOREIGN_TEAM_REF"

#: Sync lifecycle of a sheet-created task.
PENDING_SYNC = "PENDING_SYNC"
SYNCED = "SYNCED"
SYNC_FAILED = "SYNC_FAILED"
SUPERSEDED = "SUPERSEDED"
SYNC_STATES = (PENDING_SYNC, SYNCED, SYNC_FAILED, SUPERSEDED)


class TaskRefError(ValueError):
    """A BP reference that cannot be trusted as an identity."""


def format_ref(post_id: int) -> str:
    """The canonical reference for a post id."""
    if not isinstance(post_id, int) or isinstance(post_id, bool):
        raise TaskRefError(f"post id must be an int, got {post_id!r}")
    if post_id <= 0:
        raise TaskRefError(f"post id must be positive, got {post_id}")
    return f"BP-{post_id}"


def parse_ref(ref: str | None) -> int:
    """The post id inside a BP reference.

    Raises rather than returning a sentinel: a task whose identity cannot be
    read must stop the pipeline for that task, not travel on as id 0.
    """
    if ref is None:
        raise TaskRefError("no BP reference")
    m = _BP.match(str(ref))
    if not m:
        raise TaskRefError(f"not a BP reference: {ref!r}")
    return int(m.group(1))


def is_ref(ref: str | None) -> bool:
    return ref is not None and bool(_BP.match(str(ref)))


# ---------------------------------------------------------------------------
# Temporary (Phase 1, sheet-issued) identities
# ---------------------------------------------------------------------------

def team_token(team: int | str) -> str:
    """The canonical team token of either kind of team identity.

    An `int` is a PH allocation team number - what Team 18 has used since
    the first temporary id, so `team_token(18) == '18'` and nothing about
    `TMP-18-0001` changes. A `str` is a team key, for a roster that has no
    team number to use.

    Upper-cased, because the value usually arrives from a spreadsheet cell
    and `TMP-dm-0001` and `TMP-DM-0001` must be one id rather than two. The
    BP path has tolerated case and whitespace since the first version for
    exactly that reason; what is never done is rewriting the cell to
    canonicalise it.
    """
    if isinstance(team, bool):
        raise TaskRefError(f"not a team identity: {team!r}")
    if isinstance(team, int):
        if team <= 0:
            raise TaskRefError(f"team id must be positive, got {team}")
        return str(team)
    token = str(team or "").strip().upper()
    if not _TEAM_TOKEN.match(token):
        raise TaskRefError(
            f"a team token is digits, or letters and digits starting with a "
            f"letter; got {team!r}")
    return token


def format_temp_ref(team: int | str, seq: int) -> str:
    """The canonical temporary id, e.g. TMP-18-0001 or TMP-DM-0001."""
    token = team_token(team)
    if not isinstance(seq, int) or isinstance(seq, bool) or seq <= 0:
        raise TaskRefError(f"sequence must be a positive int, got {seq!r}")
    return f"TMP-{token}-{seq:04d}"


def parse_temp_ref(ref: str | None) -> tuple[str, int]:
    """(team token, sequence) from a temporary id.

    The token is a **string** - `'18'` for Team 18, `'DM'` for Digital
    Marketing - because a department has no team number to return as an
    int. Every caller of this function is in this module, so widening it
    costs nothing elsewhere.
    """
    if ref is None:
        raise TaskRefError("no temporary reference")
    m = _TMP.match(str(ref))
    if not m:
        raise TaskRefError(f"not a temporary reference: {ref!r}")
    return m.group(1).upper(), int(m.group(2))


def is_temp_ref(ref: str | None) -> bool:
    return ref is not None and bool(_TMP.match(str(ref)))


#: The Task ID prefix that marks a MIRRORED row on the Central Task Queue.
#:
#: A bot-assigned task already exists in `person_board_post` with its own
#: BP Ref. Its queue row is a view of it, so the lead sees the whole day in
#: one place - never an instruction to publish.
#:
#: It lives here, in the identity module, because `queue_reconcile` must be
#: able to refuse it and is imported *by* `queue_intake`; defining it there
#: would be a circular import.
IMPORTED_PREFIX = "BOT-"


def is_imported_ref(ref: str | None) -> bool:
    """A Task ID that mirrors an already-existing task."""
    return ref is not None and \
        str(ref).strip().upper().startswith(IMPORTED_PREFIX)


def is_any_ref(ref: str | None) -> bool:
    """A usable task identity of either kind."""
    return is_ref(ref) or is_temp_ref(ref)


def next_temp_ref(team: int | str, existing: list[str] | set[str]) -> str:
    """The next unused temporary id for a team.

    Derived from the highest sequence already issued, never from how many
    rows there are - deleting a row must not let the next task reuse a
    retired id.

    Only this team's own ids raise the sequence. Another team's id on the
    tab is a `FOREIGN_TEAM_REF` finding, not a sequence to count past.
    """
    high = 0
    want = team_token(team)
    for ref in existing or ():
        try:
            token, seq = parse_temp_ref(ref)
        except TaskRefError:
            continue
        if token == want:
            high = max(high, seq)
    return format_temp_ref(want, high + 1)


#: Why a row was, or was not, given an id.
ID_KEPT = "ID_KEPT"
ID_ISSUED = "ID_ISSUED"
ID_SKIPPED_EMPTY = "ID_SKIPPED_EMPTY"
ID_REFUSED_AMBIGUOUS = "ID_REFUSED_AMBIGUOUS"

#: A content row with no Task ID on a tab whose team types its own ids.
#: Reported so the row is visibly owed an id, and **no cell is written**:
#: that is the whole difference between `issue=True` and `issue=False`, and
#: it is a decision recorded in `CONTRACT.md` §1.7 rather than a mode a
#: caller may pick to suit itself.
ID_MANUAL_REQUIRED = "ID_MANUAL_REQUIRED"


@dataclass(frozen=True)
class IdDecision:
    """What should happen to one queue row's Task ID column.

    `row_hint` is where the row was seen (a sheet row number). It is a hint
    for the writer and for a human reading the log - never the identity.
    """

    row_hint: int
    temp_ref: str | None
    outcome: str
    detail: str

    @property
    def writes(self) -> bool:
        return self.outcome == ID_ISSUED

    def as_dict(self) -> dict:
        return {"row_hint": self.row_hint, "temp_ref": self.temp_ref,
                "outcome": self.outcome, "detail": self.detail}


def plan_id_issue(rows: list[dict], *, team: int | str,
                  content_fields: tuple[str, ...] = (
                      "assignee", "text", "detail", "title"),
                  issue: bool = True,
                  allocator: "Callable[[], str] | None" = None) \
        -> tuple[list[IdDecision], list[IntegrityFinding]]:
    """Decide the Task ID of every queue row, without writing anything.

    P1: an id already issued must survive editing, sorting and retrying.

    The rules this enforces:

    1. **A row that already carries a usable id keeps it.** Nothing is
       rewritten, whatever order the rows arrive in, so sorting the tab or
       re-running this plan changes no existing id. That is what makes an
       id permanent. This holds for an id a human typed exactly as it holds
       for one this planner issued: the planner has no way to tell them
       apart and must not acquire one.
    2. **A row with content and no id is issued the next unused id**, taken
       from the highest sequence already present on the tab - never from
       how many rows there are. A deleted row therefore retires its id
       instead of letting the next task reuse it.
    3. **A blank row is left alone**, and a tab carrying the same id twice
       is refused outright: issuing into an ambiguous tab could attach a
       second task to a reference that already means another one.
    4. **An id belonging to another team is reported, not used.** It does
       not keep its row out of trouble and it does not raise this tab's
       sequence; see `FOREIGN_TEAM_REF`.

    `issue=False` turns off rule 2 only: the tab is read and judged exactly
    as before, a content row with no id comes back `ID_MANUAL_REQUIRED`,
    and **no decision has `writes` set**, so a caller cannot write a cell
    even by ignoring the outcome. Digital Marketing runs this way by the
    decision recorded in `CONTRACT.md` §1.7; Team 18 does not.

    `team` is an int team number (Team 18) or a team key (`'dm'`).

    `rows` carries, per row, `row_hint` (the sheet row number), `temp_ref`
    (whatever is in the Task ID cell now) and the content fields.
    """
    findings: list[IntegrityFinding] = []
    want = team_token(team)

    present = [str(r.get("temp_ref") or "").strip() for r in rows]

    # Another team's well-formed id. Checked before anything counts a
    # reference as usable, so it can neither raise this tab's sequence nor
    # be read as "this row already has an id and needs no attention".
    foreign: set[int] = set()
    for i, (r, raw) in enumerate(zip(rows, present)):
        if not raw or not is_temp_ref(raw):
            continue
        token = parse_temp_ref(raw)[0]
        if token == want:
            continue
        foreign.add(i)
        findings.append(IntegrityFinding(
            code=FOREIGN_TEAM_REF, bp_ref=normalise_ref(raw),
            staff_id=r.get("staff_id"),
            detail=f"row {r.get('row_hint')} has {raw!r} in the Task ID "
                   f"column, which belongs to team {token} and not to "
                   f"{want}; the two queues are separate sequences, so it "
                   f"names another team's task and is left exactly as it "
                   f"is"))

    usable = [p for i, p in enumerate(present)
              if is_any_ref(p) and i not in foreign]
    seen: dict[str, int] = {}
    for p in usable:
        key = normalise_ref(p)
        seen[key] = seen.get(key, 0) + 1
    duplicates = {ref for ref, n in seen.items() if n > 1}
    for ref in sorted(duplicates):
        findings.append(IntegrityFinding(
            code=DUPLICATE_BP_REF, bp_ref=ref, staff_id=None,
            detail=f"{seen[ref]} rows on the queue tab carry {ref}; no id "
                   f"is issued while a reference is ambiguous"))

    # Unreadable, non-empty Task ID cells: reported, never overwritten. A
    # human typed something there and it is not this tool's to discard.
    # `TMP-DM-1`, `TMP-DM-00A1` and `DM-TSK-0001` all land here - a nearly
    # right id is the dangerous kind, because it reads as an id to a human
    # scanning the column while matching nothing in code.
    for r, raw in zip(rows, present):
        if raw and not is_any_ref(raw):
            findings.append(IntegrityFinding(
                code=MISSING_BP_REF, bp_ref=None, staff_id=r.get("staff_id"),
                detail=f"row {r.get('row_hint')} has {raw!r} in the Task ID "
                       f"column, which is neither a BP nor a TMP reference; "
                       f"it is left exactly as it is"))

    issued = set(usable)
    decisions: list[IdDecision] = []
    for r, raw in zip(rows, present):
        hint = int(r.get("row_hint") or 0)
        if raw:
            decisions.append(IdDecision(
                hint, raw, ID_KEPT,
                "the row already has a Task ID; it is never rewritten"))
            continue
        has_content = any(str(r.get(f) or "").strip() for f in content_fields)
        if not has_content:
            decisions.append(IdDecision(
                hint, None, ID_SKIPPED_EMPTY,
                "the row is empty, so there is nothing to identify"))
            continue
        if not issue:
            decisions.append(IdDecision(
                hint, None, ID_MANUAL_REQUIRED,
                f"this queue's Task IDs are typed by a human; the row is "
                f"owed a TMP-{want}-NNNN id and no cell is written"))
            continue
        if duplicates:
            decisions.append(IdDecision(
                hint, None, ID_REFUSED_AMBIGUOUS,
                "the tab carries a duplicate Task ID; fix that first"))
            continue
        if allocator is None:
            ref = next_temp_ref(want, issued)
            why = (f"issued {ref}: the next sequence after the highest "
                   f"already on the tab")
        else:
            ref = allocator()
            if not is_temp_ref(ref) or parse_temp_ref(ref)[0] != want:
                # An allocator that returned another team's id, or
                # something that is not an id at all, must not reach a
                # cell. Raising loses the number, which is correct: a
                # reserved id that is never written is a gap, and a gap
                # is safe where a wrong id is not.
                raise TaskRefError(
                    f"the allocator returned {ref!r}, which is not a "
                    f"TMP-{want}-NNNN reference for this team; no cell is "
                    f"written")
            if normalise_ref(ref) in issued:
                raise TaskRefError(
                    f"the allocator returned {ref!r}, which is already on "
                    f"this tab. The sequence mark is behind the sheet - "
                    f"re-seed it before issuing anything")
            why = (f"issued {ref}: allocated from this team's high-water "
                   f"sequence store, which no deleted row can lower")
        issued.add(normalise_ref(ref))
        decisions.append(IdDecision(hint, ref, ID_ISSUED, why))
    return decisions, findings


def normalise_ref(ref: str | None) -> str:
    """Upper-cased canonical form of either reference kind."""
    if is_ref(ref):
        return f"BP-{parse_ref(ref)}"
    if is_temp_ref(ref):
        token, seq = parse_temp_ref(ref)
        return format_temp_ref(token, seq)
    raise TaskRefError(f"not a task reference: {ref!r}")


@dataclass(frozen=True)
class TaskRecord:
    """One task in scope, at task grain, with its identity intact.

    This is the unit everything downstream of collection works with. The
    fields mirror what `mcp_snapshot_queries.sql` already reads, plus the
    `post_id` the grouped query threw away, plus the extension fields of the
    Route A design (which are None until the extension table exists).
    """

    post_id: int
    staff_id: int
    bp_ref: str = ""

    # --- from person_board_post, as the grouped query already reads them ---
    close_note: str = ""
    has_link: bool = False
    withdrawn: bool = False
    lead_rejected: bool = False
    lead_approved: bool = False
    closed: bool = False
    closed_today: bool = False
    lead_mirror: bool = False
    assigned_today: bool = False
    created_by: str = ""

    # --- the employee's own latest update at or before the cutoff ---
    has_own_event: bool = False
    progress: str = ""
    has_proof: bool = False
    proof: str = ""
    note: str = ""
    event_at: str | None = None

    # --- Route A extension fields; None until the extension table is live ---
    title: str | None = None
    deliverable: str | None = None
    acceptance_criteria: str | None = None
    priority_code: str | None = None
    priority_rank: int | None = None
    due_at: str | None = None
    assigned_at: str | None = None
    created_by_staff_id: int | None = None
    version: int = 1

    issues: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.bp_ref:
            object.__setattr__(self, "bp_ref", format_ref(self.post_id))
        elif parse_ref(self.bp_ref) != self.post_id:
            raise TaskRefError(
                f"bp_ref {self.bp_ref!r} does not match post_id "
                f"{self.post_id}")

    @property
    def key(self) -> str:
        """The stable identity. Never a row number."""
        return self.bp_ref

    def with_issue(self, code: str) -> "TaskRecord":
        if code in self.issues:
            return self
        return replace(self, issues=tuple(self.issues) + (code,))

    def as_dict(self) -> dict:
        d = {
            "post_id": self.post_id, "staff_id": self.staff_id,
            "bp_ref": self.bp_ref, "close_note": self.close_note,
            "has_link": self.has_link, "withdrawn": self.withdrawn,
            "lead_rejected": self.lead_rejected,
            "lead_approved": self.lead_approved, "closed": self.closed,
            "closed_today": self.closed_today, "lead_mirror": self.lead_mirror,
            "assigned_today": self.assigned_today,
            "created_by": self.created_by, "has_own_event": self.has_own_event,
            "progress": self.progress, "has_proof": self.has_proof,
            "proof": self.proof, "note": self.note, "event_at": self.event_at,
            "title": self.title, "deliverable": self.deliverable,
            "acceptance_criteria": self.acceptance_criteria,
            "priority_code": self.priority_code,
            "priority_rank": self.priority_rank, "due_at": self.due_at,
            "assigned_at": self.assigned_at,
            "created_by_staff_id": self.created_by_staff_id,
            "version": self.version,
        }
        if self.issues:
            d["issues"] = list(self.issues)
        return d

    @staticmethod
    def from_dict(d: dict) -> "TaskRecord":
        known = {
            "post_id", "staff_id", "bp_ref", "close_note", "has_link",
            "withdrawn", "lead_rejected", "lead_approved", "closed",
            "closed_today", "lead_mirror", "assigned_today", "created_by",
            "has_own_event", "progress", "has_proof", "proof", "note",
            "event_at", "title", "deliverable", "acceptance_criteria",
            "priority_code", "priority_rank", "due_at", "assigned_at",
            "created_by_staff_id", "version",
        }
        kwargs = {k: v for k, v in d.items() if k in known}
        kwargs["post_id"] = int(kwargs["post_id"])
        kwargs["staff_id"] = int(kwargs["staff_id"])
        rec = TaskRecord(**kwargs)
        if d.get("issues"):
            rec = replace(rec, issues=tuple(d["issues"]))
        return rec


@dataclass
class IntegrityFinding:
    """One identity problem, reported rather than silently repaired."""

    code: str
    bp_ref: str | None
    staff_id: int | None
    detail: str

    def as_dict(self) -> dict:
        return {"code": self.code, "bp_ref": self.bp_ref,
                "staff_id": self.staff_id, "detail": self.detail}


def check_duplicates(tasks: list[TaskRecord]) -> list[IntegrityFinding]:
    """Every BP reference that appears more than once."""
    seen: dict[str, int] = {}
    for t in tasks:
        seen[t.bp_ref] = seen.get(t.bp_ref, 0) + 1
    return [
        IntegrityFinding(
            code=DUPLICATE_BP_REF, bp_ref=ref, staff_id=None,
            detail=f"{n} rows carry {ref}; a reference must identify exactly "
                   f"one task")
        for ref, n in sorted(seen.items()) if n > 1
    ]


def check_missing_refs(raw_rows: list[dict]) -> list[IntegrityFinding]:
    """Rows that reached us without a usable post id."""
    out = []
    for i, row in enumerate(raw_rows):
        pid = row.get("post_id")
        try:
            format_ref(int(pid))
        except (TypeError, ValueError, TaskRefError):
            out.append(IntegrityFinding(
                code=MISSING_BP_REF, bp_ref=None,
                staff_id=row.get("staff_id"),
                detail=f"row {i} has no usable post_id ({pid!r}); it cannot "
                       f"be identified and is excluded"))
    return out


def check_update_alignment(tasks: list[TaskRecord],
                           updates: list[dict]) -> list[IntegrityFinding]:
    """Employee updates that do not line up with a task in scope.

    `updates` carries at least `item_id` and `staff_id`, as
    `person_board_event` stores them.

    ORPHAN_UPDATE   the item_id names no task in scope.
    FOREIGN_UPDATE  the item_id names a task in scope that belongs to a
                    different person. This is the one that row-position
                    anchoring hides completely.
    """
    by_ref = {t.bp_ref: t for t in tasks}
    out = []
    for u in updates:
        raw = u.get("item_id")
        if not is_any_ref(raw):
            out.append(IntegrityFinding(
                code=ORPHAN_UPDATE, bp_ref=None, staff_id=u.get("staff_id"),
                detail=f"update carries item_id {raw!r}, which is neither a "
                       f"BP nor a temporary task reference"))
            continue
        ref = normalise_ref(raw)
        task = by_ref.get(ref)
        if task is None:
            out.append(IntegrityFinding(
                code=ORPHAN_UPDATE, bp_ref=ref, staff_id=u.get("staff_id"),
                detail=f"update references {ref}, which is not a task in "
                       f"scope"))
            continue
        if u.get("staff_id") is not None and int(u["staff_id"]) != task.staff_id:
            out.append(IntegrityFinding(
                code=FOREIGN_UPDATE, bp_ref=ref, staff_id=int(u["staff_id"]),
                detail=f"update by staff {u['staff_id']} is attached to "
                       f"{ref}, which belongs to staff {task.staff_id}"))
    return out


def index_by_ref(tasks: list[TaskRecord]) -> dict[str, TaskRecord]:
    """Tasks keyed by identity, so lookup never depends on order.

    Refuses to build an index over duplicate references rather than letting
    one task quietly overwrite another.
    """
    dupes = check_duplicates(tasks)
    if dupes:
        raise TaskRefError(
            "cannot index tasks: " + "; ".join(d.detail for d in dupes))
    return {t.bp_ref: t for t in tasks}


def stable_order(tasks: list[TaskRecord]) -> list[TaskRecord]:
    """A deterministic presentation order that carries no meaning.

    Sorting by (staff_id, post_id) means two collections holding the same
    tasks render identically whatever order they arrived in - the property
    the reordering regression test checks.
    """
    return sorted(tasks, key=lambda t: (t.staff_id, t.post_id))


def integrity_report(tasks: list[TaskRecord], updates: list[dict] | None = None,
                     raw_rows: list[dict] | None = None) -> list[dict]:
    """Every identity finding, as plain dicts for the report tabs."""
    findings: list[IntegrityFinding] = []
    findings += check_duplicates(tasks)
    if raw_rows is not None:
        findings += check_missing_refs(raw_rows)
    if updates is not None:
        findings += check_update_alignment(tasks, updates)
    return [f.as_dict() for f in findings]
