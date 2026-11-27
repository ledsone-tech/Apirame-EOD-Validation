"""
The live Google Sheets reader and writer for the Central Task Queue.

No Google credential exists on this PC, so the real API call cannot be made
(`EOD_GSHEETS_CRED_FILE` is unset and there is no stored OAuth token). These
tests drive the same code against a fake gspread worksheet that behaves like
the real one: the same tab name, the same header row, the same column
titles, and `get_all_values` / `batch_update` with the same shapes.

What they prove is exactly what Phase 3 asks for and no more:

  * the reader finds PENDING_SYNC rows and leaves the rest alone;
  * it locates columns by their titles, so a banner row cannot shift them;
  * it folds the sheet's fields into what the Prime gate needs;
  * the writer targets the row holding a given TMP id, re-read at write
    time, and refuses when that id is missing or ambiguous;
  * it writes two cells and nothing else.

They do not prove live delivery. Nothing here touches Google.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import sync_queue_to_board as sync              # noqa: E402
from collector import task_identity as ti       # noqa: E402

R = sync.GoogleQueueReader

HEADERS = [R.COL_TASK_ID, R.COL_BP_REF, R.COL_ASSIGNEE, R.COL_PUBLISHER,
           R.COL_TITLE, R.COL_INSTRUCTIONS, R.COL_DELIVERABLE,
           R.COL_ACCEPTANCE, R.COL_PRIORITY, R.COL_OBJECTIVE,
           R.COL_OBJECTIVE_HOW, R.COL_VALUE, "Assignment Date",
           R.COL_DEADLINE, "Current Status", "Created At", R.COL_SYNC,
           "Required Fields", "Missing"]

HOW = "Correct titles raise conversion on traffic we already pay for"

LONG = ("Five SKUs in your portfolio have titles that do not match the "
        "current product data, so shoppers see the wrong wattage.")


def queue_row(temp_ref="TMP-18-0001", assignee="Jathisha",
              publisher="Utharsika", title="Check the flagged SKU titles",
              instructions=LONG, deliverable="A yes or no per SKU",
              acceptance="Every SKU has an outcome", priority="P2",
              objective="OBJ-2", objective_how=HOW, value="45",
              deadline="2026-11-17 17:00", sync=ti.PENDING_SYNC):
    return [temp_ref, "", assignee, publisher, title, instructions,
            deliverable, acceptance, priority, objective, objective_how,
            value, "2026-11-16", deadline,
            "ASSIGNED", "2026-11-16 08:30", sync, "OK", ""]


class FakeWorksheet:
    """Behaves like the real Central Task Queue tab."""

    def __init__(self, rows, *, banner_rows=3, headers=None):
        self.headers = list(headers or HEADERS)
        self.banner_rows = banner_rows
        self.rows = [list(r) for r in rows]
        self.updates: list[dict] = []

    def get_all_values(self):
        blank = [""] * len(self.headers)
        out = [list(blank) for _ in range(self.banner_rows)]
        out[0][0] = "Yarl PH - Team 18 | Tab 1 of 8"
        out.append(list(self.headers))
        out.extend(self.rows)
        return out

    def batch_update(self, updates):
        self.updates.extend(updates)
        return {"replies": [{} for _ in updates]}


def reader(ws, team="team18"):
    """A GoogleQueueReader with its construction gate bypassed.

    The gate is tested separately in test_sync_queue_to_board.py; here the
    subject is the read and write behaviour.

    `team` has to be stated, not defaulted onto the instance by the class:
    the rows this reader builds carry that team's `owner_bot` and
    `source_ref` prefix, and a class-level default is the shape of the
    defect that published a DM task as `TEAM18-QUEUE-TMP-DM-0001`. This
    fixture models the Team 18 workbook, so it says `team18` out loud.
    """
    r = object.__new__(sync.GoogleQueueReader)
    r.spreadsheet_id = "SHEET"
    r.cred_file = "cred.json"
    r.team_key = team
    r._ws = ws
    r._gc_client = None
    r._roster_cache = {85: "Arudchelvi", 122: "Abinayaa", 136: "Utharsika",
                       325: "Jathisha", 356: "SATHIYASIVAM YATHUSHAN"}
    return r


# ===========================================================================
# Finding pending work
# ===========================================================================

def test_it_finds_a_pending_sync_row():
    rows = reader(FakeWorksheet([queue_row()])).rows()
    assert len(rows) == 1
    assert rows[0]["temp_ref"] == "TMP-18-0001"
    assert rows[0]["sync_status"] == ti.PENDING_SYNC


def test_it_ignores_rows_that_are_already_synced():
    ws = FakeWorksheet([queue_row(temp_ref="TMP-18-0001", sync=ti.SYNCED),
                        queue_row(temp_ref="TMP-18-0002")])
    assert [r["temp_ref"] for r in reader(ws).rows()] == ["TMP-18-0002"]


@pytest.mark.parametrize("state", [ti.SYNCED, ti.SYNC_FAILED, ti.SUPERSEDED,
                                   ""])
def test_only_pending_sync_is_picked_up(state):
    ws = FakeWorksheet([queue_row(sync=state)])
    assert reader(ws).rows() == []


def test_an_empty_task_id_is_skipped():
    ws = FakeWorksheet([queue_row(temp_ref=""), queue_row()])
    assert len(reader(ws).rows()) == 1


def test_an_empty_queue_yields_nothing():
    assert reader(FakeWorksheet([])).rows() == []


# ===========================================================================
# Columns are found by title, not by position
# ===========================================================================

def test_an_extra_banner_row_does_not_shift_the_fields():
    ws = FakeWorksheet([queue_row()], banner_rows=6)
    row = reader(ws).rows()[0]
    assert row["temp_ref"] == "TMP-18-0001"
    assert row["text"] == "Check the flagged SKU titles"


def test_reordered_columns_are_still_read_correctly():
    swapped = HEADERS[:]
    i, j = swapped.index(R.COL_TITLE), swapped.index(R.COL_PRIORITY)
    swapped[i], swapped[j] = swapped[j], swapped[i]
    data = queue_row()
    data[i], data[j] = data[j], data[i]
    row = reader(FakeWorksheet([data], headers=swapped)).rows()[0]
    assert row["text"] == "Check the flagged SKU titles"
    assert row["sheet_priority"] == "P2"


def test_a_missing_task_id_header_stops_the_read():
    ws = FakeWorksheet([queue_row()],
                       headers=[h for h in HEADERS if h != R.COL_TASK_ID])
    with pytest.raises(sync.NotConfigured) as e:
        reader(ws).rows()
    assert "refusing to guess" in str(e.value)


def test_the_sheet_row_number_is_recorded_only_as_a_hint():
    row = reader(FakeWorksheet([queue_row()])).rows()[0]
    assert row["sheet_row"] == 5          # 3 banner + header + first data
    # and it is not what identity is keyed on
    assert row["temp_ref"] == "TMP-18-0001"


# ===========================================================================
# Folding the sheet's fields into what the gate needs
# ===========================================================================

def test_the_assignee_name_is_resolved_to_a_staff_id():
    row = reader(FakeWorksheet([queue_row(assignee="Jathisha")])).rows()[0]
    assert row["staff_id"] == 325


def test_an_unknown_assignee_gives_no_staff_id_rather_than_a_guess():
    row = reader(FakeWorksheet([queue_row(assignee="Nobody")])).rows()[0]
    assert row["staff_id"] is None
    assert row["assignee_name"] == "Nobody"


def test_deliverable_and_acceptance_are_folded_into_the_detail():
    """Q1 wants 80+ characters of reasoning; throwing them away would both
    lose the content and risk failing the gate."""
    row = reader(FakeWorksheet([queue_row()])).rows()[0]
    assert LONG in row["detail"]
    assert "Expected deliverable: A yes or no per SKU" in row["detail"]
    assert "Done when: Every SKU has an outcome" in row["detail"]
    assert len(row["detail"]) >= 80


def test_an_empty_deliverable_is_simply_left_out():
    row = reader(FakeWorksheet([queue_row(deliverable="",
                                          acceptance="")])).rows()[0]
    assert "Expected deliverable:" not in row["detail"]
    assert "Done when:" not in row["detail"]


@pytest.mark.parametrize("sheet_p,gate_p", [
    ("P0", "URGENT"), ("P1", "TASK"), ("P2", "TASK"), ("P3", "TASK")])
def test_the_sheet_ladder_is_folded_onto_the_production_vocabulary(sheet_p,
                                                                   gate_p):
    """P0-P3 does not exist in production; the gate knows URGENT/TASK."""
    row = reader(FakeWorksheet([queue_row(priority=sheet_p)])).rows()[0]
    assert row["priority"] == gate_p
    assert row["sheet_priority"] == sheet_p


def test_an_unrecognised_priority_falls_back_to_task_not_urgent():
    row = reader(FakeWorksheet([queue_row(priority="WHATEVER")])).rows()[0]
    assert row["priority"] == "TASK"


def test_the_source_ref_carries_the_temp_id_for_traceability():
    row = reader(FakeWorksheet([queue_row()])).rows()[0]
    assert row["source_ref"] == "TEAM18-QUEUE-TMP-18-0001"
    assert row["bot"] == "TEAM18_QUEUE"


def test_a_blank_deadline_becomes_none_not_an_empty_string():
    row = reader(FakeWorksheet([queue_row(deadline="")])).rows()[0]
    assert row["due_on"] is None


# ===========================================================================
# The Q2 value: a word the gate accepts must survive the read
# ===========================================================================

def test_a_numeric_value_is_still_a_number_and_is_not_echoed_into_detail():
    """The ordinary case must not change: a figure stays a figure."""
    row = reader(FakeWorksheet([queue_row(value="45")])).rows()[0]
    assert row["value_gbp_week"] == 45.0
    assert "Value per week:" not in row["detail"]


def test_not_measured_is_carried_into_the_detail_where_q2_can_see_it():
    """`NOT_MEASURED` in the Value cell must reach the gate.

    MD-067 Q2 accepts the word instead of a figure, and `queue_rules`
    blesses it, but `preflight` only searches `detail` and `text`, and
    `_number` must return None for a word rather than guess a zero. Left
    alone the token is discarded between our validator and the gate, the
    row reads a confident OK, and the task is accepted and held the same
    instant - the BP-294275 shape, on a different question number.
    """
    row = reader(FakeWorksheet([queue_row(value="NOT_MEASURED")])).rows()[0]
    assert row["value_gbp_week"] is None, "never a guessed zero"
    assert "Value per week: NOT_MEASURED" in row["detail"]


def test_the_carried_value_actually_satisfies_the_real_preflight():
    """The point of the carry-through, asserted against the gate itself."""
    from collector import task_delivery as td
    row = reader(FakeWorksheet([queue_row(value="NOT_MEASURED")])).rows()[0]
    draft = {k: row.get(k) for k in
             ("staff_id", "text", "detail", "priority", "due_on",
              "value_gbp_week", "objective", "objective_how", "bot",
              "source_ref")}
    pf = td.preflight(draft, roster={325: "Jathisha"})
    assert not [f for f in pf.blocking()
                if "no value" in str(f.as_dict().get("detail", ""))],         pf.message()


@pytest.mark.parametrize("text", ["NOT_MEASURED", "not measured",
                                  "saves 30 minutes", "2 hours"])
def test_every_escape_hatch_the_gate_accepts_is_carried(text):
    """The set carried is the gate's own VALUE_TEXT_RE, not a list here."""
    row = reader(FakeWorksheet([queue_row(value=text)])).rows()[0]
    assert f"Value per week: {text}" in row["detail"]


def test_a_word_the_gate_does_not_accept_is_not_smuggled_into_detail():
    """A junk value must stay a missing value, not become prose."""
    row = reader(FakeWorksheet([queue_row(value="TBD")])).rows()[0]
    assert row["value_gbp_week"] is None
    assert "Value per week:" not in row["detail"]


def test_a_blank_value_adds_nothing():
    row = reader(FakeWorksheet([queue_row(value="")])).rows()[0]
    assert row["value_gbp_week"] is None
    assert "Value per week:" not in row["detail"]


def test_a_pounds_formatted_figure_is_still_read_as_a_number():
    row = reader(FakeWorksheet([queue_row(value="£1,250")])).rows()[0]
    assert row["value_gbp_week"] == 1250.0
    assert "Value per week:" not in row["detail"]


# ===========================================================================
# Writing back: the TMP id is the target, re-read at write time
# ===========================================================================

def test_it_writes_the_bp_reference_and_status_into_the_matching_row():
    ws = FakeWorksheet([queue_row(temp_ref="TMP-18-0001"),
                        queue_row(temp_ref="TMP-18-0002")])
    row_no = reader(ws).write_back("TMP-18-0002", bp_ref="BP-17001",
                                   sync_status=ti.SYNCED)
    assert row_no == 6
    ranges = {u["range"]: u["values"][0][0] for u in ws.updates}
    assert ranges == {"B6": "BP-17001", "Q6": ti.SYNCED}


def test_it_writes_exactly_two_cells_and_nothing_else():
    ws = FakeWorksheet([queue_row()])
    reader(ws).write_back("TMP-18-0001", bp_ref="BP-1",
                          sync_status=ti.SYNCED)
    assert len(ws.updates) == 2


def test_it_finds_the_row_again_even_if_the_sheet_was_reordered():
    """Somebody may sort the tab between the read and the write."""
    ws = FakeWorksheet([queue_row(temp_ref="TMP-18-0001"),
                        queue_row(temp_ref="TMP-18-0002")])
    r = reader(ws)
    first = r.rows()[0]["sheet_row"]          # TMP-18-0001 at row 5
    ws.rows.reverse()                         # now at row 6
    row_no = r.write_back("TMP-18-0001", bp_ref="BP-9",
                          sync_status=ti.SYNCED)
    assert first == 5 and row_no == 6
    assert ws.updates[0]["range"] == "B6"


def test_a_missing_temp_id_writes_nothing():
    ws = FakeWorksheet([queue_row()])
    with pytest.raises(KeyError) as e:
        reader(ws).write_back("TMP-18-9999", bp_ref="BP-1",
                              sync_status=ti.SYNCED)
    assert "no longer on the queue" in str(e.value)
    assert ws.updates == []


def test_an_ambiguous_temp_id_writes_nothing():
    ws = FakeWorksheet([queue_row(temp_ref="TMP-18-0001"),
                        queue_row(temp_ref="TMP-18-0001")])
    with pytest.raises(KeyError) as e:
        reader(ws).write_back("TMP-18-0001", bp_ref="BP-1",
                              sync_status=ti.SYNCED)
    assert "ambiguous" in str(e.value)
    assert ws.updates == []


def test_a_failed_sync_is_written_back_too_so_the_reference_is_not_lost():
    ws = FakeWorksheet([queue_row()])
    reader(ws).write_back("TMP-18-0001", bp_ref="BP-17002",
                          sync_status=ti.SYNC_FAILED)
    vals = [u["values"][0][0] for u in ws.updates]
    assert "BP-17002" in vals and ti.SYNC_FAILED in vals


def test_the_a1_helper_is_right():
    assert sync.gspread_a1(5, 1) == "A5"
    assert sync.gspread_a1(6, 2) == "B6"
    assert sync.gspread_a1(5, 17) == "Q5"
    assert sync.gspread_a1(1, 27) == "AA1"


# ===========================================================================
# End to end against the fake sheet and a fake gate
# ===========================================================================

def test_the_reader_feeds_the_sync_and_the_queue_is_written_back():
    """The whole chain, with the real reader and a fake gate."""
    from collector import dev_fixture as fx
    from collector import task_delivery as td
    from collector import task_queue as tq
    from datetime import datetime
    from zoneinfo import ZoneInfo

    ws = FakeWorksheet([queue_row()])
    r = reader(ws)
    cfg = fx.approved_config(tq.load_pilot_config())
    board = sync.FakeBoard()
    sheets = sync.FakeSheets(board=board)

    rows = r.rows()
    assert len(rows) == 1
    # Nothing is injected: the sheet now carries Objective, Objective How
    # and Value, so the row clears Q19 and Q2 on its own.
    assert rows[0]["objective"] == "OBJ-2"
    assert rows[0]["value_gbp_week"] == 45.0

    results = sync.sync_all(rows, cfg=cfg, board=board, queue=r,
                            sheets=sheets, dry_run=False,
                            now=datetime(2026, 11, 16, 11, 0,
                                         tzinfo=ZoneInfo("Asia/Colombo")))
    assert results[0].state == td.SHEET_VISIBLE
    assert results[0].bp_ref.startswith("BP-")
    written = {u["range"]: u["values"][0][0] for u in ws.updates}
    assert written["Q5"] == ti.SYNCED
    assert written["B5"] == results[0].bp_ref


def test_without_an_objective_the_row_is_held_before_submission():
    """An empty Objective cell must stop the row before it is submitted."""
    from collector import dev_fixture as fx
    from collector import task_delivery as td
    from collector import task_queue as tq
    from datetime import datetime
    from zoneinfo import ZoneInfo

    ws = FakeWorksheet([queue_row(objective="", objective_how="")])
    r = reader(ws)
    board = sync.FakeBoard()
    results = sync.sync_all(
        r.rows(), cfg=fx.approved_config(tq.load_pilot_config()),
        board=board, queue=r, sheets=None, dry_run=False,
        now=datetime(2026, 11, 16, 11, 0, tzinfo=ZoneInfo("Asia/Colombo")))
    assert results[0].state == td.CREATED
    assert "Q19" in results[0].reason
    assert board.submitted == []
    assert ws.updates == []
