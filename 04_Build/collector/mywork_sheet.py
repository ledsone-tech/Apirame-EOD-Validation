"""
Read a Team 18 employee's My Work Google Sheet, as it actually is.

Verified against all five live sheets on 2026-11-16 at 09:22 Asia/Colombo.
The historical note said column A is the status, C the BP reference, J the
note and K the proof link. That is correct, and this module still checks it
on every read rather than trusting it, because a feed that shifts its
columns must stop the pipeline rather than silently mis-attribute work.

The real layout (header on row 4, data below):

    A  MY UPDATE          what the employee types: DONE / 50% / STARTED /
                          BLOCKED / OK / VALIDATED / CHALLENGE
    B  Updated            *** the feed refresh time, NOT a per-task event ***
    C  Ref                BP-<n>, the stable identity
    D  Colour             priority band, e.g. "LIGHT RED ... URGENT"
    E  No
    F  What to do         task description
    G  Details & data     link to the task
    H  When               due information: "OVERDUE (02 Nov)", "TODAY",
                          "THIS WEEK - Wed 18 Nov", "THIS MONTH"
    I  Status             system-computed state, not the employee's claim
    J  MY NOTE            the employee's note
    K  PROOF LINK         the employee's evidence
    L  TEAM LEADER        leader comment
    M  SUB-TEAM LEADER    leader comment
    N  MANAGEMENT         leader comment
    O  WAS THIS TASK RIGHT?
    P  BLOCKED BY

Two findings that decide how the 09:00 check must behave
--------------------------------------------------------

**There is no per-task update timestamp.** Column B holds one value for the
whole sheet - "09:22 · 16 Nov" on every row - because it is when IMPORTDATA
last refreshed, not when a person typed something. Nothing in the sheet
records when a particular status was entered. So the 09:00 check can never
honestly say an update happened *before* the cutoff; it reports
`AS_OF_TIME_NOT_VERIFIABLE` instead of inventing a time.

**Column I is the system's status, not the employee's.** "in progress",
"YOUR TURN", "OVERDUE", "please read" are computed by the feed. Only column
A carries the employee's own words. Reading I as a claim would credit people
with updates they never made.

Nothing here writes. The employee's sheet is never modified.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field

from . import task_identity as ti

# --- what the employee may type in column A -------------------------------
A_DONE = "DONE"
A_PARTIAL = "PARTIAL"
A_STARTED = "STARTED"
A_BLOCKED = "BLOCKED"
A_VALIDATED = "VALIDATED"
A_CHALLENGE = "CHALLENGE"
A_NONE = "NO_UPDATE"
A_UNREADABLE = "UNREADABLE"

#: Column A is free text. These are the documented words, matched loosely
#: because people type around them ("done.", "50 %", "started today").
_A_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    (A_DONE, re.compile(r"\bdone\b|\bcompleted?\b|\bfinish(ed)?\b", re.I)),
    (A_PARTIAL, re.compile(r"\b\d{1,2}\s*%|\bpartial\b|\bhalf\b", re.I)),
    (A_BLOCKED, re.compile(r"\bblocked?\b|\bstuck\b|\bwaiting\b", re.I)),
    (A_STARTED, re.compile(r"\bstarted\b|\bin\s*progress\b|\bworking\b",
                           re.I)),
    (A_VALIDATED, re.compile(r"\bvalidated?\b|\bok\b|\bapproved?\b", re.I)),
    (A_CHALLENGE, re.compile(r"\bchallenge\b|\breject(ed)?\b|\bnot\s*mine\b",
                             re.I)),
)

# --- what column D actually holds -----------------------------------------
# Verified against all 137 real rows on 2026-11-16. Column D is not a
# priority column: it carries the *kind* of row, and only some kinds have a
# priority band. Treating "NOTICE" as a task with a missing priority marked
# 39 real rows as unstructured, which would have been a false finding
# against four real people.
KIND_TASK = "TASK"
KIND_NOTICE = "NOTICE"
KIND_COMPLETED = "COMPLETED"
KIND_ESCALATED = "ESCALATED"
KIND_UNKNOWN = "UNKNOWN"

#: Exact bands seen in the live feed, most urgent first. The P-code is a
#: convenience mapping onto the feed's own ladder (LIGHT RED > AMBER >
#: YELLOW); it is NOT the unapproved P0-P3 taxonomy and nothing downstream
#: may treat it as approved.
_KINDS: tuple[tuple[str, str | None, re.Pattern], ...] = (
    (KIND_COMPLETED, None, re.compile(r"BLUE|COMPLETED", re.I)),
    (KIND_NOTICE, None, re.compile(r"NOTICE", re.I)),
    (KIND_ESCALATED, None, re.compile(r"ESCALATED", re.I)),
    (KIND_TASK, "P0", re.compile(r"LIGHT RED|AFTER RED", re.I)),
    (KIND_TASK, "P1", re.compile(r"AMBER|DUE SOON", re.I)),
    (KIND_TASK, "P2", re.compile(r"YELLOW|NEEDS TO BE DONE", re.I)),
    (KIND_TASK, "P3", re.compile(r"GREEN|LOW|LATER", re.I)),
)

_OVERDUE = re.compile(r"OVERDUE\s*\(([^)]*)\)", re.I)
_TODAY = re.compile(r"\bTODAY\b", re.I)
_THIS_WEEK = re.compile(r"THIS WEEK", re.I)
_THIS_MONTH = re.compile(r"THIS MONTH", re.I)

#: Markers that identify the header row wherever it sits.
_HDR_UPDATE = re.compile(r"MY UPDATE", re.I)
_HDR_REF = re.compile(r"^\s*REF\s*$", re.I)

#: Column A is the employee's own column and is NOT part of the feed: the
#: IMPORTDATA formula sits in B4, so the CSV supplies B onwards and the
#: "MY UPDATE" caption in A4 is typed by hand. On Prasath's sheet (staff
#: 216) it was never typed, so the header row carried Ref but no update
#: marker, `_find_header` returned None, and every read of that sheet came
#: back EMPTY: "no task table found in 34 rows". The live server-side
#: reader calls this same shape `UPDATE@A(NOHEAD)` and reads it, so it is a
#: headerless column, not a changed layout. These are the feed's own
#: captions; enough of them in one row identifies the table without the
#: caption in A.
_HDR_FEED_TITLES = ("updated", "colour", "what to do", "when", "status")
_HDR_FEED_MIN = 3

#: A feed that has not rendered yet writes this into the sheet.
_LOADING = re.compile(r"^\s*(loading|#n/?a|#ref|#error|updating)",
                      re.I)

#: The column titles we rely on, and how to recognise them.
_EXPECTED = {
    "a_update": re.compile(r"MY UPDATE", re.I),
    "b_refreshed": re.compile(r"^\s*Updated\s*$", re.I),
    "c_ref": _HDR_REF,
    "d_colour": re.compile(r"^\s*Colour\s*$", re.I),
    # Headed "No", but it actually carries where the row came from:
    # "from the PH bot", "from Grok", "your team's tasks to check".
    "e_source": re.compile(r"^\s*No\s*$", re.I),
    "f_what": re.compile(r"What to do", re.I),
    "h_when": re.compile(r"^\s*When\s*$", re.I),
    "i_status": re.compile(r"^\s*Status\s*$", re.I),
    # Team 18's sheets head this column "MY NOTE". Three of the sixteen
    # Digital Marketing sheets head the SAME column, in the SAME position,
    # simply "Note" (one of them lower-cased). Before the alternative was
    # added, those three returned LAYOUT_CHANGED, which would have
    # reported three employees as unreadable every single day over a
    # header caption. The alternative is anchored so that it matches a
    # column whose whole heading is the word Note, and nothing else: a
    # heading like "Lead note" or "Notes & actions" still does not match,
    # because guessing which column is which is the thing this map exists
    # to refuse. Verified on all 16 DM sheets 2026-11-23.
    "j_note": re.compile(r"MY NOTE|^\s*Note\s*$", re.I),
    "k_proof": re.compile(r"PROOF", re.I),
}

READ_OK = "OK"
READ_LOADING = "LOADING"
READ_EMPTY = "EMPTY"
READ_LAYOUT_CHANGED = "LAYOUT_CHANGED"


class LayoutError(ValueError):
    """The sheet is not shaped the way this reader requires."""


@dataclass
class MyWorkTask:
    """One BP task row from an employee's sheet."""

    bp_ref: str
    staff_id: int
    employee: str
    source_sheet_id: str
    row_number: int                   # for a human to find it; never an id
    employee_update_raw: str = ""
    employee_update: str = A_NONE
    description: str = ""
    row_kind: str = KIND_UNKNOWN
    source_label: str = ""
    priority_code: str | None = None
    priority_raw: str = ""
    when_raw: str = ""
    due_label: str | None = None
    overdue: bool = False
    system_status: str = ""
    note: str = ""
    proof_link: str = ""
    detail_link: str = ""
    update_at: str | None = None      # always None: see the module docstring
    update_time_verifiable: bool = False

    @property
    def has_employee_update(self) -> bool:
        return self.employee_update != A_NONE

    @property
    def has_proof(self) -> bool:
        return bool(self.proof_link.strip())

    @property
    def is_team_oversight(self) -> bool:
        """Is this a lead's row about somebody else's task?

        A sub-team lead's feed carries their members' tasks so they can
        approve them; column E says "your team's tasks to check". The task
        belongs to the member in the database - verified on 2026-11-16, each
        BP id has exactly one `person_board_post.staff_id`. Counting these
        as the lead's own work inflates their load and double-counts the
        task at team level.
        """
        return "team" in (self.source_label or "").lower()

    @property
    def is_actionable(self) -> bool:
        """Is this a row the person is expected to act on themselves?

        A notice is to be read, a completed row is finished, and a team
        oversight row belongs to somebody else. Counting any of them as an
        assignment inflates the person's workload and then marks them
        unstructured for lacking a priority they were never given.
        """
        return (self.row_kind in (KIND_TASK, KIND_ESCALATED)
                and not self.is_team_oversight)

    @property
    def is_structured(self) -> bool:
        """Does an actionable row carry enough to be worked from?

        The My Work feed has no deliverable or acceptance-criteria field, so
        structure here means: a readable reference, a description, some due
        information, and - for an ordinary task - a priority band. An
        escalated row is not required to carry a band, because the feed
        does not give it one.
        """
        if not self.is_actionable:
            return True
        ok = bool(self.bp_ref and self.description.strip() and self.due_label)
        if self.row_kind == KIND_TASK:
            ok = ok and bool(self.priority_code)
        return ok

    def missing_fields(self) -> list[str]:
        if not self.is_actionable:
            return []
        out = []
        if not self.description.strip():
            out.append("description")
        if self.row_kind == KIND_TASK and not self.priority_code:
            out.append("priority")
        if not self.due_label:
            out.append("due date")
        return out

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class MyWorkSheet:
    """One employee's sheet, as read at one moment."""

    staff_id: int
    employee: str
    source_sheet_id: str
    read_state: str
    detail: str
    feed_refreshed_raw: str = ""
    header_row: int | None = None
    tasks: list[MyWorkTask] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return self.read_state == READ_OK

    def blocks_green(self) -> bool:
        return not self.usable

    def by_ref(self) -> dict[str, MyWorkTask]:
        return {t.bp_ref: t for t in self.tasks}

    def duplicates(self) -> list[str]:
        seen: dict[str, int] = {}
        for t in self.tasks:
            seen[t.bp_ref] = seen.get(t.bp_ref, 0) + 1
        return sorted(r for r, n in seen.items() if n > 1)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def classify_update(raw: str) -> str:
    """Read column A as the employee's own claim."""
    text = (raw or "").strip()
    if not text:
        return A_NONE
    for code, pattern in _A_PATTERNS:
        if pattern.search(text):
            return code
    return A_UNREADABLE


def classify_kind(colour: str) -> tuple[str, str | None, str]:
    """(row kind, priority code or None, raw text) from column D."""
    raw = (colour or "").strip()
    if not raw:
        return KIND_UNKNOWN, None, ""
    for kind, code, pattern in _KINDS:
        if pattern.search(raw):
            return kind, code, raw
    return KIND_UNKNOWN, None, raw


def classify_due(when: str) -> tuple[str | None, bool]:
    """(label, overdue) from column H."""
    raw = (when or "").strip()
    if not raw:
        return None, False
    m = _OVERDUE.search(raw)
    if m:
        return f"OVERDUE ({m.group(1).strip()})", True
    if _TODAY.search(raw):
        return "TODAY", False
    if _THIS_WEEK.search(raw):
        return raw.replace("THIS WEEK", "THIS WEEK").strip(), False
    if _THIS_MONTH.search(raw):
        return "THIS MONTH", False
    return raw, False


def _find_header(rows: list[list[str]]) -> int | None:
    """Locate the header row by its markers, not by a fixed position."""
    for i, row in enumerate(rows[:20]):
        has_update = any(_HDR_UPDATE.search(c or "") for c in row)
        has_ref = any(_HDR_REF.match((c or "").strip()) for c in row)
        if not has_ref:
            continue
        if has_update:
            return i
        feed_hits = sum(1 for c in row
                        if (c or "").strip().lower() in _HDR_FEED_TITLES)
        if feed_hits >= _HDR_FEED_MIN:
            return i                    # NOHEAD: A4 caption never typed
    return None


def _column_map(header: list[str]) -> dict[str, int]:
    """Where each required column actually is."""
    out: dict[str, int] = {}
    for key, pattern in _EXPECTED.items():
        for j, cell in enumerate(header):
            if pattern.search((cell or "").strip()):
                out[key] = j
                break
    return out


def _cell(row: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(row):
        return ""
    return (row[idx] or "").strip()


def parse_csv(text: str, *, staff_id: int, employee: str,
              source_sheet_id: str) -> MyWorkSheet:
    """Parse one My Work CSV export.

    Returns a sheet whose `read_state` says whether anything may be
    concluded from it. A feed still loading, an empty export, or a layout
    that no longer matches all produce an unusable sheet - never an empty
    task list that would read as "this person has no work".
    """
    rows = list(csv.reader(io.StringIO(text)))
    base = dict(staff_id=staff_id, employee=employee,
                source_sheet_id=source_sheet_id)

    if not rows:
        return MyWorkSheet(read_state=READ_EMPTY,
                           detail="the export was empty", **base)

    flat = " ".join(c for r in rows[:8] for c in (r or []))
    header_i = _find_header(rows)

    if header_i is None:
        if _LOADING.search(flat.strip()) or "Loading..." in flat:
            return MyWorkSheet(
                read_state=READ_LOADING,
                detail="the feed is still rendering: the sheet shows "
                       "'Loading...' and no task table. This is a source "
                       "fault, not a finding about the employee.",
                **base)
        return MyWorkSheet(
            read_state=READ_EMPTY,
            detail=f"no task table found in {len(rows)} rows; the feed may "
                   f"be empty or still loading",
            **base)

    header = rows[header_i]
    cols = _column_map(header)
    nohead_update = False
    if "a_update" not in cols:
        # NOHEAD, as above: the employee's column is the one immediately
        # left of the feed's first column. Inferred only when the feed's
        # own anchor is present, so a genuinely different layout still
        # returns LAYOUT_CHANGED rather than a guessed column.
        anchor = cols.get("b_refreshed", cols.get("c_ref"))
        if anchor is not None and anchor >= 1:
            cols["a_update"] = anchor - 1
            nohead_update = True
    missing = [k for k in ("a_update", "c_ref", "j_note", "k_proof")
               if k not in cols]
    if missing:
        return MyWorkSheet(
            read_state=READ_LAYOUT_CHANGED, header_row=header_i,
            detail=f"the sheet no longer has these columns: "
                   f"{', '.join(missing)}. Refusing to read it rather than "
                   f"guess which column is which.",
            **base)

    warnings: list[str] = []
    if nohead_update:
        warnings.append(
            f"column {chr(65 + cols['a_update'])} carries the employee "
            f"update but has no caption of its own (NOHEAD); it was taken "
            f"from the feed's first column, not guessed")
    # The documented positions. A move is not fatal - the map above found
    # the real ones - but it must be recorded, because the historical note
    # and any other consumer still assume A/C/J/K.
    for key, expect, label in (("a_update", 0, "A"), ("c_ref", 2, "C"),
                               ("j_note", 9, "J"), ("k_proof", 10, "K")):
        if cols[key] != expect:
            warnings.append(
                f"column {label} has moved to position {cols[key]}")

    refreshed = ""
    tasks: list[MyWorkTask] = []
    for n, row in enumerate(rows[header_i + 1:], start=header_i + 2):
        ref_raw = _cell(row, cols.get("c_ref"))
        if not ref_raw or ref_raw.upper() == "BP-MSG":
            continue
        if not ti.is_ref(ref_raw):
            warnings.append(f"row {n}: reference {ref_raw!r} is not a BP id")
            continue
        refreshed = refreshed or _cell(row, cols.get("b_refreshed"))
        raw_a = _cell(row, cols.get("a_update"))
        colour = _cell(row, cols.get("d_colour"))
        kind, code, colour_raw = classify_kind(colour)
        when = _cell(row, cols.get("h_when"))
        due, overdue = classify_due(when)
        tasks.append(MyWorkTask(
            bp_ref=ti.normalise_ref(ref_raw), staff_id=staff_id,
            employee=employee, source_sheet_id=source_sheet_id,
            row_number=n,
            employee_update_raw=raw_a, employee_update=classify_update(raw_a),
            description=_cell(row, cols.get("f_what")),
            row_kind=kind, source_label=_cell(row, cols.get("e_source")),
            priority_code=code, priority_raw=colour_raw,
            when_raw=when, due_label=due, overdue=overdue,
            system_status=_cell(row, cols.get("i_status")),
            note=_cell(row, cols.get("j_note")),
            proof_link=_cell(row, cols.get("k_proof")),
            detail_link=_cell(row, cols.get("g_detail")),
            update_at=None, update_time_verifiable=False))

    if not tasks:
        return MyWorkSheet(
            read_state=READ_EMPTY, header_row=header_i,
            detail="the task table is present but holds no BP rows",
            warnings=warnings, **base)

    return MyWorkSheet(
        read_state=READ_OK, header_row=header_i,
        detail=f"{len(tasks)} task rows read",
        feed_refreshed_raw=refreshed, tasks=tasks, warnings=warnings, **base)


def feed_refresh_note(sheet: MyWorkSheet) -> str:
    """Explain what column B is, wherever it is shown."""
    if not sheet.feed_refreshed_raw:
        return "the feed records no refresh time"
    return (f"feed last refreshed {sheet.feed_refreshed_raw}; this is when "
            f"the list reloaded, not when anyone updated a task")
