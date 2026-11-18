"""What makes a Central Task Queue row complete - one definition. P2.

The queue tab carries two formula columns, `Required Fields` (OK /
INCOMPLETE) and `Missing` (the list). They existed before the three
Prime-gate columns did: `automation/add_gate_columns.py` appended
`Objective`, `Objective How` and `Value GBP/week` to the right-hand end of
the header row, and nothing went back to widen the formulas. So the live
tab read `INCOMPLETE: title, deliverable, acceptance criteria` for a row
that was in fact missing six required fields, and row 5 read a confident
`OK` with `Value GBP/week` empty - a task the Prime gate would hold.

A formula that checks nine of twelve fields is worse than no formula: it
answers the question it was asked with the wrong question's answer.

So the list of required fields lives here, once, and three callers read it:

* `automation/build_team18_workbook.py` builds the formulas from it, so a
  newly built workbook is right;
* `automation/repair_required_fields_formula.py` rewrites the formulas on a
  live tab from it, whatever order that tab's columns are in;
* `collector.queue_intake` checks the same fields in Python, so the
  scheduled passes never have to trust a cell formula they did not write.

Nothing here reads a sheet, a database or a credential, and nothing here
decides what a field's *value* should be. Presence is all it judges: an
objective, an acceptance threshold or a value per week is a management
input, and inventing one would be worse than reporting it missing.
"""

from __future__ import annotations

OK = "OK"
INCOMPLETE = "INCOMPLETE"

#: (sheet header, the word used in the `Missing` list). Order is the order
#: the `Missing` cell lists them in.
REQUIRED: tuple[tuple[str, str], ...] = (
    ("Assigned To", "assignee"),
    ("Publisher", "publisher"),
    ("Task Title", "title"),
    ("Instructions", "instructions"),
    ("Deliverable", "deliverable"),
    ("Acceptance Criteria", "acceptance criteria"),
    ("Priority", "priority"),
    ("Objective", "objective (OBJ-1/OBJ-2/BOTH)"),
    ("Objective How", "objective how"),
    ("Value £/week", "value £/week"),
    ("Assignment Date", "assigned date"),
    ("Deadline", "deadline"),
)

#: The three the live Prime gate demands (MD-094 Q19, MD-067 Q2), and the
#: three the formula used to miss. Named so a caller can say *why* a row is
#: held without re-deriving the reason.
GATE_FIELDS = ("Objective", "Objective How", "Value £/week")

#: Headers the formulas are written into.
RESULT_COLUMN = "Required Fields"
MISSING_COLUMN = "Missing"

#: The one cross-field check: a deadline cannot precede the assignment.
DEADLINE_BEFORE_ASSIGNMENT = "deadline before assignment"

REQUIRED_HEADERS = tuple(h for h, _ in REQUIRED)


class HeaderMissing(KeyError):
    """A required column is not on the tab, so no formula can be written."""


def column_letter(index_1_based: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA."""
    if index_1_based < 1:
        raise ValueError(f"column index {index_1_based} is not 1-based")
    out = ""
    n = index_1_based
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def letters(headers: list[str]) -> dict[str, str]:
    """Header -> its column letter on *this* tab.

    Derived from the header row that was read, never from a remembered
    layout: the gate columns were appended to the end of one tab and sit in
    the middle of the builder's, and a formula aimed at the wrong letter is
    how this defect happened in the first place.
    """
    seen = [str(h).strip() for h in headers]
    return {h: column_letter(i) for i, h in enumerate(seen, start=1) if h}


def _require(headers: list[str], *extra: str) -> dict[str, str]:
    col = letters(headers)
    absent = [h for h in (*REQUIRED_HEADERS, *extra) if h not in col]
    if absent:
        raise HeaderMissing(
            f"the Central Task Queue tab has no column(s) {absent}; refusing "
            f"to write a validation formula that cannot check them")
    return col


def missing_formula(headers: list[str], row: int) -> str:
    """The `Missing` cell: every absent required field, comma separated."""
    col = _require(headers)
    anyfill = "COUNTA(" + ",".join(
        f"{col[h]}{row}" for h in REQUIRED_HEADERS) + ")"
    parts = ",".join(
        f'IF({col[h]}{row}="","{label}","")' for h, label in REQUIRED)
    deadline_bad = (f'IF(AND({col["Deadline"]}{row}<>"",'
                    f'{col["Assignment Date"]}{row}<>"",'
                    f'{col["Deadline"]}{row}<{col["Assignment Date"]}{row}),'
                    f'"{DEADLINE_BEFORE_ASSIGNMENT}","")')
    return (f'=IF({anyfill}=0,"",'
            f'TEXTJOIN(", ",TRUE,{parts},{deadline_bad}))')


def result_formula(headers: list[str], row: int) -> str:
    """The `Required Fields` cell: blank, OK or INCOMPLETE."""
    col = _require(headers, MISSING_COLUMN)
    anyfill = "COUNTA(" + ",".join(
        f"{col[h]}{row}" for h in REQUIRED_HEADERS) + ")"
    return (f'=IF({anyfill}=0,"",'
            f'IF({col[MISSING_COLUMN]}{row}="","{OK}","{INCOMPLETE}"))')


# ---------------------------------------------------------------------------
# The same judgement in Python, for the scheduled passes
# ---------------------------------------------------------------------------

def missing_fields(row: dict) -> list[str]:
    """Which required fields this row leaves empty, by sheet header.

    `row` maps header -> cell value. A header absent from the dict counts
    as empty: a column that is not on the tab cannot have been filled in.
    """
    out = [h for h in REQUIRED_HEADERS
           if not str(row.get(h, "") or "").strip()]
    return out


def missing_labels(row: dict) -> list[str]:
    """`missing_fields`, in the words the `Missing` cell uses."""
    absent = set(missing_fields(row))
    return [label for h, label in REQUIRED if h in absent]


def is_complete(row: dict) -> bool:
    return not missing_fields(row)


def has_content(row: dict) -> bool:
    """True if any required field is filled: a real row, not a blank one."""
    return any(str(row.get(h, "") or "").strip() for h in REQUIRED_HEADERS)


def verdict(row: dict) -> str:
    """"", OK or INCOMPLETE - what the formula should read for this row."""
    if not has_content(row):
        return ""
    return OK if is_complete(row) else INCOMPLETE
