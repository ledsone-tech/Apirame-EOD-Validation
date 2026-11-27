"""The Digital Marketing Central Task Queue tab.

Where a human - Muguntha, Sathees, or someone acting on MD's authority -
types a task for one of the sixteen. It is an **input** tab: the
checkpoints read it and never write a word of it, exactly as the Team 18
runner never touches its own queue tab.

The twelve required fields are not a new contract
-------------------------------------------------
They are imported from `collector.queue_validation.REQUIRED`, the same
twelve the Team 18 queue has used since 2026-11-16, so the two teams
cannot drift. Adding a thirteenth field here would change Team 18's
definition too, which is the point: one definition of "required field",
as CLAUDE.md puts it.

Why MD is not in the Publisher list
-----------------------------------
'MD' is not a person in any source. It is an **authority citation** -
MD-058, MD-064, MD-094, MDI-20261027-37 - carried on 996 posts and in
`confirmed_by` values like "MD (Mani)". There is no account to publish
from, and choosing the nearest Management staff row would be precisely
the name-matching this project refuses.

So MD's authority gets its own column. `Authority Ref` records *on whose
instruction* a task was raised, in the form the database already uses,
while `Publisher` records *who typed it* - a person who holds an account.
A task raised on MD's word is published by Muguntha or Sathees **with**
the MD reference beside it. That is both honest and more useful than a
Publisher cell reading "MD": it survives the question "who do I ask about
this?" six weeks later.

Design, and why it is shaped this way
-------------------------------------
The tab is in three bands, left to right, because the complaint about
the Team 18 queue was that a lead could not tell at a glance what was
hers to fill in:

* **YOU FILL IN** - the twelve required fields, plus `Assigned To` as a
  dropdown of the sixteen and `Authority Ref`. Nothing else is typed.
* **AUTOMATIC** - `Task ID`, `Required Fields`, `Missing`. Generated or
  computed; a human typing here is a human fighting the sheet.
* **SYSTEM** - `Sync Status`, `BP Ref`, `Current Status`, `Published At`,
  `Notes`. Written by the publisher when one is approved, and read-only
  to the lead until then.

Each band gets a colour and a group header on row 3, so the boundary is
visible rather than remembered.

Nothing here publishes
----------------------
This module describes the tab and validates its rows. No row of it
reaches `fn_task_submit`: `config/dm_pilot.json` approves no publisher,
so `collector.task_queue.resolve_publisher` authorises nobody for DM.
The duplicate guard `DM-QUEUE-<Task ID>` is defined now so that it cannot
be improvised later.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import queue_rules as qr
from . import queue_validation as qv

TAB_TITLE = "Central Task Queue"

def _dm_ref_prefix() -> str:
    from . import publish_profile as pp
    return pp.DM.queue_ref_prefix


#: Prefix for the idempotency key, the DM counterpart of
#: `TEAM18-QUEUE-<Task ID>`. Different prefix, so a DM task and a Team 18
#: task can never collide in `person_board_post.source_ref`.
#:
#: READ FROM THE PROFILE, not spelled again. As its own literal this was a
#: second opinion about a value `publish_profile.DM` already holds - the
#: same shape as the retired `DM-TSK-`, which disagreed with two other
#: declarations of the task-id prefix and so was never issued by anything.
#: The generated Apps Script takes its `sourceRefPrefix` from here.
QUEUE_REF_PREFIX = _dm_ref_prefix()

def task_id_prefix() -> str:
    """Task ids for this tab. `TMP-DM-0001`.

    A FUNCTION, not a constant, and that is the fix rather than the style.
    As the constant `DM-TSK-` it was one of three disagreeing opinions
    about the same value: `task_identity`'s pattern matched nothing of that
    shape, and the generated `dm_queue_validation.gs` carried Team 18's
    pattern verbatim, so DM's declared prefix was invalid to DM's own
    validator and no code path ever issued one. The value now lives in
    `config/dm_pilot.json` with its approval state, read by
    `collector.task_id_namespace`; `CONTRACT.md` §1.7 is the record.

    Distinct from Team 18's `TMP-18-nnnn` in the team token, which is the
    one segment that differs, so one pattern covers both and a mismatch is
    a `FOREIGN_TEAM_REF` finding rather than an unreadable cell.
    """
    from . import task_id_namespace as tin
    return tin.namespace("dm").prefix


def task_ids_are_manual() -> bool:
    """True while a human types every DM Task ID. `CONTRACT.md` §1.7."""
    from . import task_id_namespace as tin
    return not tin.namespace("dm").issues_automatically


#: The `Publisher` value a MIRRORED row carries.
#:
#: The Publisher column is a dropdown of people who hold an account and
#: could ever publish - two named people for Digital Marketing. A
#: mirrored row was writing the BOT'S NAME into it, which is not one of
#: the choices, so Google flagged every row red. `BOT` is added to the
#: choices instead of widening them to arbitrary text, because the point
#: of the dropdown is that a human publisher is a short closed list.
#:
#: The bot's real name is not lost: it goes in `Authority Ref`, which is
#: where the database already records what authorised a task.
MIRROR_PUBLISHER = "BOT"

#: What a mirrored row's `Task ID` starts with. Kept here beside
#: `MIRROR_PUBLISHER` so the formulas and the importer agree, and
#: equal to `task_identity.IMPORTED_PREFIX` by a test.
MIRROR_PREFIX = "BOT-"


def mirror_priority(due_on, work_date) -> str:
    """The banded `Priority` a mirrored row carries.

    The Priority column is a dropdown of eight values; a mirrored row was
    writing the post's raw priority (`TASK`, `URGENT`), which is the
    DATABASE's vocabulary and not one of them, so every row was flagged.

    Two bands only, and no invented threshold: due on the work date is
    URGENT, anything later is NEEDS TO BE DONE. A `DUE SOON` band would
    need a "how many days is soon" number that nobody has approved, and
    D7 forbids inventing one.
    """
    from . import queue_rules as _qr

    urgent, needed = _qr.PRIORITY_VALUES[0], _qr.PRIORITY_VALUES[2]
    if due_on is None:
        return needed
    return urgent if str(due_on)[:10] <= str(work_date)[:10] else needed


def source_ref_for(task_id: str) -> str:
    """`DM-QUEUE-DM-TSK-0001`, for building a SUBMISSION.

    Strict, unlike `publish_profile.PublishProfile.source_ref_for`,
    which has to stay tolerant because `queue_reconcile` calls it to
    classify rows that may legitimately have no Task ID yet. Here an
    empty key would be used as an idempotency token, and one that
    matches every row guards none.

    The prefix itself comes from the profile, so the two cannot drift.
    """
    cleaned = (task_id or "").strip()
    if not cleaned:
        raise ValueError(
            "refusing to build a source_ref from an empty Task ID; an "
            "empty idempotency key matches every row and guards none")
    from . import publish_profile as pp
    return pp.DM.source_ref_for(cleaned)


# ---------------------------------------------------------------------------
# The bands
# ---------------------------------------------------------------------------

BAND_INPUT = "YOU FILL IN"
BAND_AUTO = "AUTOMATIC"
BAND_SYSTEM = "SYSTEM"

#: Band -> the colour its group header carries. Chosen for contrast in
#: both the Sheets light theme and a printout, not for decoration.
BAND_COLOURS = {
    BAND_INPUT: {"red": 0.85, "green": 0.92, "blue": 0.83},    # soft green
    BAND_AUTO: {"red": 0.95, "green": 0.95, "blue": 0.95},     # grey
    BAND_SYSTEM: {"red": 0.87, "green": 0.90, "blue": 0.96},   # soft blue
}


@dataclass(frozen=True)
class QueueColumn:
    heading: str
    band: str
    #: The one-line hint that becomes the cell note on the header.
    help_text: str
    width: int = 160
    #: True for the twelve `queue_validation.REQUIRED` headings.
    required: bool = False
    #: Allowed values, where the column is a dropdown.
    choices: tuple[str, ...] = ()


#: The twelve required headings, in the order `queue_validation` lists
#: them. Imported, never retyped.
REQUIRED_HEADINGS: tuple[str, ...] = tuple(h for h, _ in qv.REQUIRED)

_HELP = {
    "Assigned To": "Which of the sixteen Digital Marketing employees does "
                   "this task belong to? Pick from the list.",
    "Publisher": "Who is typing this task in. Must be a person who holds "
                 "an account. If MD asked for it, put YOUR name here and "
                 "the MD reference in Authority Ref.",
    "Task Title": "One line. What the employee will see first.",
    "Instructions": "What to actually do, in enough detail that the "
                    "employee does not have to come back and ask.",
    "Deliverable": "The thing that exists afterwards. A link, a report, a "
                   "changed campaign - something you could point at.",
    "Acceptance Criteria": "How you will know it was done properly. This "
                           "is what the 15:00 check reads.",
    "Priority": "How urgent. Pick from the list.",
    "Objective": "OBJ-1, OBJ-2 or BOTH. Anything else is held at the "
                 "gate and the employee never sees the task.",
    "Objective How": "How this task serves that objective. One or two "
                     "sentences.",
    "Value £/week": "What it is worth per week if it works. A number, or "
                    "a short reason it cannot be valued.",
    "Assignment Date": "The date you are giving it out.",
    "Deadline": "When it must be finished by. Must be on or after the "
                "assignment date.",
}


#: The Team 18 queue's twenty columns, IN ITS ORDER, plus
#: `Authority Ref`. The order is copied rather than improved on: a lead
#: who has used the Utharsika queue must find `Task ID` and `BP Ref` in
#: the same place here, and `style_team18_workbook.py` keys every width
#: and colour on the heading text.
#:
#: Team 18 heads its reference column `BP Ref (Phase 2)`. DM keeps the
#: spelling so the styler's rule finds it, even though Phase 2 is a Team
#: 18 project milestone - a shared styler is worth more than a tidier
#: caption.
COLUMNS: tuple[QueueColumn, ...] = (
    # BAND_INPUT, not BAND_AUTO, and the band had to move with the
    # decision rather than after it. Team 18 generates this column and
    # the help text said so; Digital Marketing types it by hand
    # (`CONTRACT.md` 1.7), so a grey AUTOMATIC band telling the lead not
    # to type in the one cell she must type in would be the sheet lying
    # about itself.
    QueueColumn("Task ID", BAND_INPUT,
                "Type the next unused {prefix}NNNN, for example "
                "{prefix}0004. Never reuse one and never renumber an "
                "existing row: this id is the thread tying the row to the "
                "employee's board, and a published task keeps it for "
                "good. BOT- rows are mirrors of tasks that already exist "
                "- leave those alone.",
                115),
    QueueColumn("BP Ref (Phase 2)", BAND_SYSTEM,
                "System. The BP-<n> the task became on the employee's "
                "board. This is the proof it was delivered.", 110),

    QueueColumn("Assigned To", BAND_INPUT, _HELP["Assigned To"], 150, True),
    QueueColumn("Publisher", BAND_INPUT, _HELP["Publisher"], 130, True),
    QueueColumn("Task Title", BAND_INPUT, _HELP["Task Title"], 330, True),
    QueueColumn("Instructions", BAND_INPUT, _HELP["Instructions"], 400, True),
    QueueColumn("Deliverable", BAND_INPUT, _HELP["Deliverable"], 320, True),
    QueueColumn("Acceptance Criteria", BAND_INPUT,
                _HELP["Acceptance Criteria"], 320, True),
    QueueColumn("Priority", BAND_INPUT, _HELP["Priority"], 160, True,
                qr.PRIORITY_VALUES),
    QueueColumn("Assignment Date", BAND_INPUT, _HELP["Assignment Date"],
                125, True),
    QueueColumn("Deadline", BAND_INPUT, _HELP["Deadline"], 115, True),

    QueueColumn("Current Status", BAND_SYSTEM,
                "System. What the employee's board says about it now.",
                130),
    QueueColumn("Created At", BAND_SYSTEM,
                "System. When it actually reached the database - not "
                "when the row was typed.", 160),
    QueueColumn("Sync Status", BAND_SYSTEM,
                "System. Blank until a publisher is approved. Never type "
                "in here: a hand-typed SYNCED hides a task that was "
                "never sent.", 130),

    QueueColumn("Required Fields", BAND_AUTO,
                "Automatic. Reads OK when all twelve required fields are "
                "filled in, and counts them when they are not.", 130),
    QueueColumn("Missing", BAND_AUTO,
                "Automatic. Names the empty required fields, so you do "
                "not have to hunt for them.", 300),

    QueueColumn("Objective", BAND_INPUT, _HELP["Objective"], 110, True,
                qr.VALID_OBJECTIVES),
    QueueColumn("Objective How", BAND_INPUT, _HELP["Objective How"], 300,
                True),
    QueueColumn("Value £/week", BAND_INPUT, _HELP["Value £/week"],
                120, True),

    QueueColumn("Task Source", BAND_SYSTEM,
                "System. Which path the task came through.", 150),

    # APPENDED, not inserted. Columns 1-20 above are byte-for-byte the
    # Team 18 queue, in its order, so a lead who knows that tab finds
    # every column where she expects it. MD's authority is DM's only
    # addition and it sits at the right-hand end for that reason - not
    # because it belongs there, but because moving a Team 18 column to
    # make room would be the bigger cost.
    QueueColumn("Authority Ref", BAND_INPUT,
                "On whose instruction, if it was not your own. MD "
                "references look like MD-064 or MDI-20261027-37. Leave "
                "blank if the task is yours. MD has no account to "
                "publish from, so MD is never the Publisher.", 150),
)

HEADINGS: tuple[str, ...] = tuple(c.heading for c in COLUMNS)

#: The columns an Apps Script menu or a repair tool may ever colour or
#: annotate. Everything else - the generated id, the system band - is out
#: of reach, the same guard `qvAssertWritable_` gives Team 18.
WRITABLE_BY_VALIDATOR: tuple[str, ...] = REQUIRED_HEADINGS


def column(heading: str) -> QueueColumn:
    for col in COLUMNS:
        if col.heading == heading:
            return col
    raise KeyError(
        f"{heading!r} is not a Central Task Queue column; "
        f"configured: {', '.join(HEADINGS)}")


def help_text_for(heading: str) -> str:
    """The header note for a column, with the Task ID namespace filled in.

    `{prefix}` is resolved here and not written into `COLUMNS`, for the
    D7 reason the 2026-11-25 breach taught: `run_dm_eod_validation.py`
    published the deadline as the literal `15:00 (VERIFIED, MD-064)`, so
    moving the approved time in `config/dm_pilot.json` would have left the
    report printing the old one. A worked example of a Task ID in a cell
    note is the same shape of literal - it is on screen, a lead reads it
    as instruction, and it must move when the approved namespace moves.

    `COLUMNS` stays import-time data because resolving the prefix reads a
    file and can refuse; a module that could not be imported while a
    namespace was unapproved would take the whole DM workbook with it.
    """
    text = column(heading).help_text
    if "{prefix}" not in text:
        return text
    return text.replace("{prefix}", task_id_prefix())


def index_of(heading: str) -> int:
    """0-based column index, for building ranges."""
    return HEADINGS.index(column(heading).heading)


def band_spans() -> list[tuple[str, int, int]]:
    """`(band, first_index, last_index)` for the band strip.

    Built from `COLUMNS` rather than written down. The Team 18 column
    ORDER interleaves the bands - `Task ID` is generated, the next is
    system-written, then eight a human types - so this returns several
    runs per band rather than three tidy blocks. That is the honest
    picture: colouring `Task ID` as if a lead should fill it in would be
    the lie, not the extra band.
    """
    spans: list[tuple[str, int, int]] = []
    for i, col in enumerate(COLUMNS):
        if spans and spans[-1][0] == col.band:
            band, start, _ = spans.pop()
            spans.append((band, start, i))
        else:
            spans.append((col.band, i, i))
    return spans


def assert_contract() -> None:
    """The twelve required headings are present, spelled identically.

    Called by the tests and by the builder. A queue tab whose `Objective`
    is headed `Objectives` validates nothing and reads `OK` while it does
    it - which is how BP-294275 was lost on the Team 18 tab.
    """
    missing = [h for h in REQUIRED_HEADINGS if h not in HEADINGS]
    if missing:
        raise ValueError(
            f"the Central Task Queue is missing required columns "
            f"{missing}; collector.queue_validation.REQUIRED is the one "
            f"definition and this tab must carry all of it")
    flagged = {c.heading for c in COLUMNS if c.required}
    if flagged != set(REQUIRED_HEADINGS):
        raise ValueError(
            f"the `required` flags disagree with "
            f"queue_validation.REQUIRED: only in flags "
            f"{sorted(flagged - set(REQUIRED_HEADINGS))}, only in REQUIRED "
            f"{sorted(set(REQUIRED_HEADINGS) - flagged)}")


def _required_cells(row: int) -> list[str]:
    """The twelve required cells of a data row, in REQUIRED's order."""
    return [f"{_col_letter(index_of(h) + 1)}{row}" for h in REQUIRED_HEADINGS]


def required_fields_formula(row: int) -> str:
    """The `Required Fields` cell, in the Team 18 shape exactly.

        =IF(COUNTA(<the twelve>)=0,"",IF(<Missing>="","OK","INCOMPLETE"))

    **An untouched row reads BLANK, not "12 missing".** That was the
    first version here and it was wrong in a way worth naming: two
    hundred empty rows each announcing twelve missing fields reads as a
    sheet full of errors, so the one row a lead is actually filling in
    is lost among them, and the word "missing" stops meaning anything.
    A row nobody has typed in is not incomplete; it is empty.

    Built from `queue_validation.REQUIRED` so it checks ALL twelve. The
    Team 18 tab's hand-written formula checked nine of twelve for weeks
    because three columns were appended and it was never widened: row 6
    reported three missing fields when six were empty, and row 5 read
    `OK` with `Value £/week` blank.
    """
    cells = ",".join(_required_cells(row))
    missing = f"{_col_letter(index_of('Missing') + 1)}{row}"
    task_id = f"{_col_letter(index_of('Task ID') + 1)}{row}"
    # A MIRRORED row reads `MIRROR`, never `INCOMPLETE`.
    #
    # The twelve required fields are what a LEAD must type before a task
    # can be published. A mirror of a task that already exists has no
    # Deliverable, Acceptance Criteria or Objective because nobody typed
    # one - the bot that created it did not work that way - and it is
    # never going to be published from this queue, so there is nothing to
    # complete. Calling it INCOMPLETE put a red cell on every mirrored
    # row and told the lead to fix something that is not broken: nine of
    # nine rows on 2026-11-26.
    return (f'=IF(COUNTA({cells})=0,"",'
            f'IF(LEFT({task_id},4)="{MIRROR_PREFIX}","MIRROR",'
            f'IF({missing}="","OK","INCOMPLETE")))')


def missing_fields_formula(row: int) -> str:
    """The `Missing` cell: the empty required fields, named.

    Same shape as Team 18's, including the lower-case labels - which
    are `queue_validation.REQUIRED`'s own second element, not captions
    retyped here - and the one cross-field rule it carries, a deadline
    that falls before its assignment date.
    """
    cells = ",".join(_required_cells(row))
    parts = []
    for heading, label in qv.REQUIRED:
        cell = f"{_col_letter(index_of(heading) + 1)}{row}"
        parts.append(f'IF({cell}="","{label}","")')

    assigned = f"{_col_letter(index_of('Assignment Date') + 1)}{row}"
    deadline = f"{_col_letter(index_of('Deadline') + 1)}{row}"
    parts.append(f'IF(AND({deadline}<>"",{assigned}<>"",'
                 f'{deadline}<{assigned}),"deadline before assignment","")')

    joined = ",".join(parts)
    task_id = f"{_col_letter(index_of('Task ID') + 1)}{row}"
    # Blank on a mirrored row, for the reason in `required_fields_formula`:
    # nothing is missing from a view of a task that already exists, and
    # listing five fields a bot was never going to fill tells the lead to
    # repair something that is not broken.
    return (f'=IF(COUNTA({cells})=0,"",'
            f'IF(LEFT({task_id},4)="{MIRROR_PREFIX}","",'
            f'TEXTJOIN(", ",TRUE,{joined})))')


def _col_letter(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out
