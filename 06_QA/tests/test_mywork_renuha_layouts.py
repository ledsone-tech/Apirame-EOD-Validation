"""The two My Work layouts the reader could not read until 2026-12-03.

Measured that day on Renuha Team's four live sheets (PH team 20). Before
this, `mywork_sheet` knew only the original v2 shape, so:

  * staff 114 (Renuha)            -> LAYOUT_CHANGED, 0 rows
  * staff 36, 144, 324 (v3)       -> EMPTY, 0 rows

All four sheets were in fact full and current - 34, 3, 6 and 8 BP rows,
every open task present - so team 20's My Work evidence could only ever
read NOT VERIFIED, for a caption rather than for anything the people did.

Captions below are copied from the live header rows. No sheet id, feed key
or real URL appears here: links use the reserved `.invalid` TLD.
"""

import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import mywork_sheet as mw                 # noqa: E402

PROOF = "https://proof.example.invalid/evidence/1"
DETAIL = "https://detail.example.invalid/task/1"

#: staff 114. v2 through column I; J is "Your evidence / reply" and there
#: is NO separate proof column.
H_EVIDENCE = ["✏️ MY UPDATE", "Updated", "Ref", "Colour", "No",
              "What to do", "\U0001f517 Details & data", "When", "Status",
              "Your evidence / reply"]

#: staff 36, 144, 324. The employee's column is "MY ANSWER", Ref is in B,
#: and there is no Updated and no Status column at all.
H_V3 = ["✏️ MY ANSWER", "Ref", "Colour", "What to do", "Why",
        "Due", "From", "\U0001f517 Details", "Reply to you",
        "✏️ MY FEEDBACK (reason, question, proof link)",
        "TEAM LEADER"]

#: The original layout, unchanged, so the tests below prove the new ones
#: were added WITHOUT moving v2.
H_V2 = ["MY UPDATE", "Updated", "Ref", "Colour", "No", "What to do",
        "\U0001f517 Details & data", "When", "Status", "MY NOTE",
        "PROOF LINK"]


def csv_of(*rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["My Work - somebody. Live page:"])
    w.writerow(["Column A = your update"])
    w.writerow([""])
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def read(*rows, staff_id=114):
    return mw.parse_csv(csv_of(*rows), staff_id=staff_id,
                        employee="Somebody", source_sheet_id="SHEET_X")


# --- staff 114, the evidence layout ---------------------------------------

def evidence_row(update="DONE", evidence=PROOF):
    return [update, "09:58 · 03 Dec", "BP-711046",
            "AMBER \U0001f7e0 THIS WEEK", "from the PH bot",
            "Publish ready content", DETAIL, "TODAY", "in progress",
            evidence]


def test_renuhas_sheet_is_read_instead_of_refused():
    s = read(H_EVIDENCE, evidence_row())
    assert s.read_state == mw.READ_OK, s.detail
    assert s.layout == "v2-evidence"
    assert len(s.tasks) == 1
    assert s.tasks[0].bp_ref == "BP-711046"
    assert s.tasks[0].employee_update == mw.A_DONE


def test_the_evidence_column_supplies_the_proof_and_says_so():
    t = read(H_EVIDENCE, evidence_row()).tasks[0]
    assert t.proof_link == PROOF
    assert t.has_proof
    assert t.proof_from_note is True


def test_words_in_the_evidence_column_are_a_note_not_a_proof():
    t = read(H_EVIDENCE, evidence_row(evidence="done, will send later")
             ).tasks[0]
    assert t.note == "done, will send later"
    assert t.proof_link == ""
    assert not t.has_proof
    #: ...but the row records that this layout cannot tell the two apart,
    #: so a consumer must not report it the way it reports a v2 blank.
    assert t.proof_from_note is True


def test_the_evidence_layout_still_has_its_refresh_stamp():
    s = read(H_EVIDENCE, evidence_row())
    assert s.refresh_stamp_available is True
    assert s.feed_refreshed_raw == "09:58 · 03 Dec"
    assert s.proof_column_separate is False


# --- staff 36 / 144 / 324, the v3 one-screen layout -----------------------

def v3_row(update="STARTED", feedback=PROOF, ref="BP-710446"):
    return [update, ref, "AMBER \U0001f7e0 THIS WEEK",
            "1 listing has stock but shows out of stock",
            "Saves the PH the manual check", "⚠️ OVERDUE (25 Nov)",
            "from Grok", DETAIL, "Reopened - sorry", feedback, ""]


def test_a_v3_sheet_is_read_instead_of_reported_empty():
    s = read(H_V3, v3_row(), staff_id=324)
    assert s.read_state == mw.READ_OK, s.detail
    assert s.layout == "v3"
    assert [t.bp_ref for t in s.tasks] == ["BP-710446"]


def test_v3_reads_ref_from_column_b_not_c():
    t = read(H_V3, v3_row()).tasks[0]
    assert t.bp_ref == "BP-710446"
    assert t.employee_update == mw.A_STARTED
    assert t.description.startswith("1 listing has stock")


def test_v3_maps_due_and_from_to_the_fields_v2_calls_when_and_source():
    t = read(H_V3, v3_row()).tasks[0]
    assert t.overdue is True
    assert t.due_label == "OVERDUE (25 Nov)"
    assert t.source_label == "from Grok"
    assert t.detail_link == DETAIL


def test_v3_has_no_refresh_stamp_and_that_is_not_a_stale_feed():
    s = read(H_V3, v3_row())
    assert s.refresh_stamp_available is False
    assert s.feed_refreshed_raw == ""
    note = mw.feed_refresh_note(s)
    assert "no 'Updated' column" in note
    assert "not a stale feed" in note


def test_v3_warns_that_note_and_proof_share_one_column():
    s = read(H_V3, v3_row())
    assert s.proof_column_separate is False
    assert any("no separate proof column" in w for w in s.warnings)


def test_the_v3_message_row_is_not_a_task():
    s = read(H_V3, ["", "BP-MSG", "✉️ MESSAGE", "Write any message",
                    "", "", "", "", "", "", ""], v3_row())
    assert [t.bp_ref for t in s.tasks] == ["BP-710446"]


# --- v2 is untouched ------------------------------------------------------

def test_the_original_v2_layout_still_reads_as_v2():
    row = ["DONE", "09:22 · 16 Nov", "BP-252968", "GREEN \U0001f7e2 LATER",
           "from the PH bot", "PH check 10", DETAIL, "THIS MONTH", "ok",
           "my note", PROOF]
    s = read(H_V2, row, staff_id=136)
    assert s.read_state == mw.READ_OK
    assert s.layout == "v2"
    assert s.refresh_stamp_available is True
    assert s.proof_column_separate is True
    t = s.tasks[0]
    assert t.note == "my note" and t.proof_link == PROOF
    assert t.proof_from_note is False
    #: g_detail was read but never defined, so this was "" on every sheet
    #: of every team until 2026-12-03.
    assert t.detail_link == DETAIL


def test_a_v2_sheet_missing_its_proof_column_is_still_diagnosed_as_v2():
    """The fewest-missing rule sent this to the wrong layout.

    A v2 sheet whose PROOF column was deleted lacks one requirement under
    v2 (`k_proof`) and one under v2-evidence (`j_note`). Picking by fewest
    missing therefore called it a v2-evidence sheet and told the reader to
    look for a column that layout names differently. Picking by most
    captions FOUND puts it back on v2.
    """
    s = read(H_V2[:10], ["DONE", "x", "BP-1", "", "", "", "", "", "", "n"],
             staff_id=136)
    assert s.read_state == mw.READ_LAYOUT_CHANGED
    assert s.layout == "v2"
    assert "k_proof" in s.detail


def test_an_unknown_layout_is_still_refused_rather_than_guessed():
    s = read(["Ref", "Something", "Else", "Entirely"],
             ["BP-1", "a", "b", "c"])
    assert s.read_state in (mw.READ_LAYOUT_CHANGED, mw.READ_EMPTY)
    assert not s.usable
