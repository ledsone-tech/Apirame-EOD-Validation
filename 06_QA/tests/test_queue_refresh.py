"""The refresh retires stale system rows and never a typed one.

Built from the live 2026-11-24 reading: 20 columns, 16 system rows all
dated 2026-11-19, 7 rows a lead typed. The asymmetry under test: a
system row can be rebuilt from `person_board_post` at any time, and a
typed row cannot be rebuilt from anything, so every uncertain case must
fall towards keeping.
"""

from __future__ import annotations

import pytest

from collector import queue_refresh as qr

HEADER = [
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher",
    "Task Title", "Instructions", "Deliverable", "Acceptance Criteria",
    "Priority", "Assignment Date", "Deadline", "Current Status",
    "Created At", "Sync Status", "Required Fields", "Missing",
    "Objective", "Objective How", "Value £/week", "Task Source"]

TODAY = "2026-11-24"
STALE = "2026-11-19"


def row(**kw):
    out = [""] * len(HEADER)
    for k, v in kw.items():
        out[HEADER.index(k)] = v
    return out


def system(task="BOT-BP-312076", date=STALE, **kw):
    return row(**{"Task ID": task, "Publisher": "SYSTEM",
                  "Task Source": "BOT_ASSIGNED",
                  "Assignment Date": date, **kw})


def manual(task="TMP-18-0001", date=STALE, **kw):
    return row(**{"Task ID": task, "Publisher": "Utharsika",
                  "Task Source": "MANUAL_QUEUE",
                  "Assignment Date": date, **kw})


def classify(values, today=TODAY):
    return qr.classify(HEADER, values, today=today)[0]


# =========================================================================
# What must never happen
# =========================================================================

def test_a_manual_row_is_kept_however_old():
    for date in ("2026-11-16", "2026-11-18", STALE, "2020-01-01", ""):
        assert classify(manual(date=date)) == qr.KEEP_MANUAL


def test_a_manual_row_is_kept_even_with_a_bot_looking_task_id():
    """A lead typing BOT- into the Task ID must not delete their row."""
    v = manual(task="BOT-BP-999999")
    assert classify(v) == qr.KEEP_MANUAL


def test_a_row_with_no_recognisable_source_is_kept():
    """TMP-18-0006 and -0007 on the live tab carry a blank Task Source."""
    v = row(**{"Task ID": "TMP-18-0006", "Assignment Date": STALE})
    assert classify(v) == qr.KEEP_UNRECOGNISED


def test_a_blank_row_is_kept():
    assert classify([""] * len(HEADER)) == qr.KEEP_UNRECOGNISED


def test_one_system_mark_is_not_enough_to_retire():
    """Two of three must agree, so a single edited cell cannot make a
    typed row look like the system's."""
    only_prefix = row(**{"Task ID": "BOT-BP-1", "Assignment Date": STALE})
    assert classify(only_prefix) == qr.KEEP_UNRECOGNISED

    only_publisher = row(**{"Task ID": "TMP-9", "Publisher": "SYSTEM",
                            "Assignment Date": STALE})
    assert classify(only_publisher) == qr.KEEP_UNRECOGNISED


def test_two_marks_are_enough_even_if_the_third_was_blanked():
    v = row(**{"Task ID": "BOT-BP-1", "Publisher": "SYSTEM",
               "Assignment Date": STALE})          # Task Source blank
    assert classify(v) == qr.RETIRE_SYSTEM_STALE


def test_a_system_row_with_no_date_is_kept():
    """'Not today' cannot be established without a date."""
    v = system(date="")
    assert classify(v) == qr.KEEP_UNRECOGNISED


def test_no_disposition_retires_an_uncertain_row():
    """The structural property, not one example."""
    import itertools
    retired = []
    for tid, pub, src, date in itertools.product(
            ("", "TMP-1", "BOT-BP-1"), ("", "Utharsika", "SYSTEM"),
            ("", "MANUAL_QUEUE", "BOT_ASSIGNED"), ("", STALE, TODAY)):
        v = row(**{"Task ID": tid, "Publisher": pub, "Task Source": src,
                   "Assignment Date": date})
        if qr.classify(HEADER, v, today=TODAY)[0] == \
                qr.RETIRE_SYSTEM_STALE:
            retired.append((tid, pub, src, date))
    for tid, pub, src, date in retired:
        marks = sum([tid.startswith("BOT-"), pub == "SYSTEM",
                     src == "BOT_ASSIGNED"])
        assert marks >= 2, f"retired on {marks} mark(s): {(tid, pub, src)}"
        assert date and date != TODAY
        assert src != "MANUAL_QUEUE"


# =========================================================================
# What must happen
# =========================================================================

def test_a_stale_system_row_is_retired():
    assert classify(system()) == qr.RETIRE_SYSTEM_STALE


def test_todays_system_row_is_kept():
    assert classify(system(date=TODAY)) == qr.KEEP_SYSTEM_TODAY


def test_the_live_shape_gives_the_expected_split():
    """16 stale system rows, 5 manual, 2 unrecognised."""
    rows = [(i, system(task=f"BOT-BP-{i}")) for i in range(9, 25)]
    rows += [(i, manual(task=f"TMP-18-000{i-24}")) for i in range(25, 30)]
    rows += [(i, row(**{"Task ID": f"TMP-18-000{i-24}",
                        "Assignment Date": STALE}))
             for i in range(30, 32)]
    plan = qr.build_plan(HEADER, rows, today=TODAY)
    c = plan.counts
    assert c["retired"] == 16
    assert c[qr.KEEP_MANUAL] == 5
    assert c[qr.KEEP_UNRECOGNISED] == 2
    assert c["kept"] == 7


def test_kept_rows_keep_their_original_order():
    rows = [(5, manual(task="TMP-1")), (6, system()),
            (7, manual(task="TMP-2"))]
    plan = qr.build_plan(HEADER, rows, today=TODAY)
    ids = [qr._get(HEADER, v, "Task ID") for v in plan.final_values]
    assert ids == ["TMP-1", "TMP-2"]


def test_new_rows_follow_the_kept_ones():
    rows = [(5, manual(task="TMP-1"))]
    new = [system(task="BOT-BP-424017", date=TODAY)]
    plan = qr.build_plan(HEADER, rows, today=TODAY, new_rows=new)
    ids = [qr._get(HEADER, v, "Task ID") for v in plan.final_values]
    assert ids == ["TMP-1", "BOT-BP-424017"]


def test_a_new_row_does_not_duplicate_one_already_kept():
    """Re-running at 09:05 must not double today's rows."""
    kept = system(task="BOT-BP-424017", date=TODAY)
    plan = qr.build_plan(HEADER, [(5, kept)], today=TODAY,
                         new_rows=[system(task="BOT-BP-424017",
                                          date=TODAY)])
    assert plan.counts["new"] == 0
    assert len(plan.final_values) == 1


def test_a_second_run_is_stable():
    rows = [(5, manual(task="TMP-1")), (6, system())]
    new = [system(task="BOT-BP-424017", date=TODAY)]
    first = qr.build_plan(HEADER, rows, today=TODAY, new_rows=new)
    again = qr.build_plan(
        HEADER, list(enumerate(first.final_values, start=5)),
        today=TODAY, new_rows=new)
    assert again.counts["retired"] == 0
    assert again.final_values == first.final_values


# =========================================================================
# The formula columns
# =========================================================================

def test_the_write_never_covers_the_formula_columns():
    """O and P hold the live 12-field check. A value there would freeze
    it - the bug that reported 3 missing when 6 were empty."""
    ranges = qr.write_ranges(HEADER, 5, [row(**{"Task ID": "X"})])
    assert [r for r, _ in ranges] == ["A5:N5", "Q5:T5"]
    for rng, _ in ranges:
        cols = rng.split(":")
        letters = {"".join(c for c in p if c.isalpha()) for p in cols}
        assert "O" not in letters and "P" not in letters


def test_the_clear_never_covers_the_formula_columns():
    for rng in qr.clear_ranges(HEADER, 20, 27):
        letters = {"".join(c for c in p if c.isalpha())
                   for p in rng.split(":")}
        assert "O" not in letters and "P" not in letters
    assert qr.clear_ranges(HEADER, 20, 27) == ["A20:N27", "Q20:T27"]


def test_nothing_to_clear_when_the_list_did_not_shrink():
    assert qr.clear_ranges(HEADER, 20, 19) == []


def test_each_written_block_is_the_right_width():
    vals = [row(**{"Task ID": "X"}), row(**{"Task ID": "Y"})]
    for rng, block in qr.write_ranges(HEADER, 5, vals):
        assert len(block) == 2
        width = len(block[0])
        assert all(len(r) == width for r in block)


# =========================================================================
# Refusals
# =========================================================================

@pytest.mark.parametrize("missing", [
    "Task ID", "Assignment Date", "Task Source", "Publisher"])
def test_a_missing_classifier_column_refuses_the_whole_run(missing):
    header = [h for h in HEADER if h != missing]
    with pytest.raises(qr.RefreshError, match="Refusing to retire"):
        qr.build_plan(header, [(5, [""] * len(header))], today=TODAY)


def test_a_system_row_built_for_the_tab_matches_its_column_order():
    v = qr.system_row(
        HEADER, post_id=424017, bp_ref="BP-424017",
        assigned_to="Example Name", title="t", instructions="i",
        priority="URGENT", work_date=TODAY, deadline=TODAY,
        status="ASSIGNED", created_at="2026-11-24 06:19:01")
    assert len(v) == len(HEADER)
    assert qr._get(HEADER, v, "Task ID") == "BOT-BP-424017"
    assert qr._get(HEADER, v, "Assigned To") == "Example Name"
    assert qr._get(HEADER, v, "Task Source") == "BOT_ASSIGNED"
    assert qr._get(HEADER, v, "Publisher") == "SYSTEM"
    # the formula columns are emitted blank and excluded from the write
    assert v[14] == "" and v[15] == ""


def test_a_built_row_is_classified_as_todays_system_row():
    """Round trip: what the refresh writes must survive its own rule,
    or the next run would retire what this one just created."""
    v = qr.system_row(
        HEADER, post_id=1, bp_ref="BP-1", assigned_to="X", title="t",
        instructions="i", priority="URGENT", work_date=TODAY,
        deadline=TODAY, status="ASSIGNED", created_at="")
    assert classify(v) == qr.KEEP_SYSTEM_TODAY


def test_a_reordered_tab_does_not_shift_the_values():
    """Values are placed BY HEADING, so a column move cannot
    misattribute them."""
    swapped = list(HEADER)
    i, j = swapped.index("Priority"), swapped.index("Task Title")
    swapped[i], swapped[j] = swapped[j], swapped[i]
    v = qr.system_row(
        swapped, post_id=1, bp_ref="BP-1", assigned_to="X",
        title="THE TITLE", instructions="i", priority="URGENT",
        work_date=TODAY, deadline=TODAY, status="ASSIGNED",
        created_at="")
    assert qr._get(swapped, v, "Task Title") == "THE TITLE"
    assert qr._get(swapped, v, "Priority") == "URGENT"
