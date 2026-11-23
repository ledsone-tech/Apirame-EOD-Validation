"""The note column is headed three different ways across sixteen sheets.

Column J holds the employee's note on every My Work sheet in the company,
in the same position, built by the same feed. Twelve of the sixteen
Digital Marketing sheets head it with the pencil glyph and the words MY
NOTE, exactly as Team 18's do. Three head it simply `Note`, one of those
lower-cased.

Before the pattern was widened those three returned `LAYOUT_CHANGED`,
which is the reader's way of saying "I will not guess which column is
which" - correct in principle, and in practice it would have reported
three employees as unreadable every working day over a caption.

Widening a pattern is also how a reader starts guessing, so the two halves
of that are both tested here: the headings that really appear are
accepted, and headings that merely contain the word are still refused.
"""

from __future__ import annotations

import io
import csv

import pytest

from collector import mywork_sheet as mw

#: Columns A..P as the feed builds them, with the note and proof headings
#: left to the test. Row 4 is the header on every sheet seen so far.
PREAMBLE = [
    ["", "My Work - Someone.", "", "", "", "", "", "", "", "", "", "",
     "", "", "", ""],
    ["", "Column A = your update", "", "", "", "", "", "", "", "", "", "",
     "", "", "", ""],
    ["", "https://example.invalid/page", "", "", "", "", "", "", "", "",
     "", "", "", "", "", ""],
]


def _sheet_csv(note_heading: str, proof_heading: str) -> str:
    header = ["MY UPDATE", "Updated", "Ref", "Colour", "No", "What to do",
              "Details & data", "When", "Status", note_heading,
              proof_heading, "TEAM LEADER", "SUB-TEAM LEADER",
              "MANAGEMENT", "WAS THIS TASK RIGHT?", "BLOCKED BY"]
    task = ["DONE", "08:22 - 23 Nov", "BP-345295", "Red", "from the bot",
            "Pause the no-stock ads", "https://example.invalid/t", "TODAY",
            "Open", "finished the 25 items", "https://example.invalid/p",
            "", "", "", "", ""]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for row in [*PREAMBLE, header, task]:
        w.writerow(row)
    return buf.getvalue()


def _parse(note_heading, proof_heading="PROOF LINK"):
    return mw.parse_csv(_sheet_csv(note_heading, proof_heading),
                        staff_id=24, employee="Someone",
                        source_sheet_id="SHEET")


# ---------------------------------------------------------------------------
# The headings that really appear
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("note_heading, proof_heading", [
    # Team 18 and twelve of the sixteen DM sheets, glyphs included.
    ("✏️ MY UPDATE — MY NOTE", "\U0001f517 PROOF LINK"),
    ("MY NOTE", "PROOF LINK"),
    # The three DM sheets that differ. Verified 2026-11-23.
    ("Note", "Proof link"),
    ("note", "proof link"),
    ("Note", "Proof"),
])
def test_every_observed_heading_pair_reads(note_heading, proof_heading):
    sheet = _parse(note_heading, proof_heading)
    assert sheet.read_state == mw.READ_OK, sheet.detail
    assert len(sheet.tasks) == 1
    assert sheet.tasks[0].bp_ref == "BP-345295"


def test_the_note_and_the_proof_land_in_the_right_fields():
    """A widened pattern that matched the wrong column would still parse."""
    sheet = _parse("Note", "Proof")
    task = sheet.tasks[0]
    assert task.note == "finished the 25 items"
    assert task.proof_link == "https://example.invalid/p"


# ---------------------------------------------------------------------------
# ... and the ones that must still be refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("note_heading", [
    "Lead note",          # somebody else's note
    "Notes & actions",    # a different column that happens to say note
    "Note to management",
])
def test_a_heading_that_merely_contains_the_word_is_still_refused(
        note_heading):
    """The map exists to refuse guesses, and it still does."""
    sheet = _parse(note_heading)
    assert sheet.read_state == mw.READ_LAYOUT_CHANGED
    assert "j_note" in sheet.detail


def test_a_missing_note_column_is_refused_not_defaulted():
    sheet = _parse("", "PROOF LINK")
    assert sheet.read_state == mw.READ_LAYOUT_CHANGED


def test_a_sheet_still_rendering_is_a_source_fault_not_an_empty_person():
    """Two of the sixteen DM sheets were mid-refresh when probed: row 4
    read `Loading...` and column C was blank, so no header could be
    found. That must stay LOADING - held - and never read as a person
    with no work."""
    rows = [*PREAMBLE,
            ["MY UPDATE", "Loading...", "", "", "", "", "", "", "",
             "MY NOTE", "PROOF LINK", "", "", "", "", ""]]
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    for row in rows:
        w.writerow(row)
    sheet = mw.parse_csv(buf.getvalue(), staff_id=361, employee="Someone",
                         source_sheet_id="SHEET")
    assert sheet.read_state == mw.READ_LOADING
    assert list(sheet.tasks) == []
