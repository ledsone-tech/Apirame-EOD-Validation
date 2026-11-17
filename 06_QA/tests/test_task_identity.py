"""F-12: the BP task id is the identity. A row number never is."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import task_identity as ti        # noqa: E402


def rec(post_id=9001, staff_id=136, **over):
    return ti.TaskRecord(post_id=post_id, staff_id=staff_id, **over)


# --- references -----------------------------------------------------------

def test_a_reference_round_trips():
    assert ti.parse_ref(ti.format_ref(9001)) == 9001


@pytest.mark.parametrize("raw", ["BP-9001", "bp-9001", " BP-9001 "])
def test_references_are_read_case_and_space_insensitively(raw):
    assert ti.parse_ref(raw) == 9001


@pytest.mark.parametrize("raw", [None, "", "9001", "BP-", "BP-abc",
                                 "row 14", "BP-9001-2"])
def test_an_unreadable_reference_raises_rather_than_returning_a_sentinel(raw):
    """A task whose identity cannot be read must stop, not travel as id 0."""
    with pytest.raises(ti.TaskRefError):
        ti.parse_ref(raw)


@pytest.mark.parametrize("bad", [0, -1, "9001", 9.0, True])
def test_a_reference_cannot_be_built_from_a_bad_post_id(bad):
    with pytest.raises(ti.TaskRefError):
        ti.format_ref(bad)


def test_a_record_derives_its_own_reference():
    assert rec(post_id=9001).bp_ref == "BP-9001"
    assert rec(post_id=9001).key == "BP-9001"


def test_a_record_refuses_a_reference_that_contradicts_its_post_id():
    with pytest.raises(ti.TaskRefError):
        ti.TaskRecord(post_id=9001, staff_id=136, bp_ref="BP-9002")


# --- the snapshot keeps identity -----------------------------------------

def test_a_record_survives_a_snapshot_round_trip_with_its_identity():
    original = rec(post_id=9001, staff_id=136, progress="DONE",
                   has_proof=True, proof="https://example.invalid/p")
    restored = ti.TaskRecord.from_dict(original.as_dict())
    assert restored == original
    assert restored.bp_ref == "BP-9001"


def test_issues_survive_a_round_trip():
    original = rec().with_issue(ti.DUPLICATE_BP_REF)
    restored = ti.TaskRecord.from_dict(original.as_dict())
    assert restored.issues == (ti.DUPLICATE_BP_REF,)


def test_with_issue_does_not_duplicate_a_code():
    r = rec().with_issue("X").with_issue("X")
    assert r.issues == ("X",)


# --- duplicates and missing references ------------------------------------

def test_a_duplicate_reference_is_reported():
    out = ti.check_duplicates([rec(9001), rec(9001), rec(9002)])
    assert [f.code for f in out] == [ti.DUPLICATE_BP_REF]
    assert out[0].bp_ref == "BP-9001"
    assert "2 rows" in out[0].detail


def test_distinct_references_report_nothing():
    assert ti.check_duplicates([rec(9001), rec(9002)]) == []


def test_indexing_refuses_to_let_one_task_overwrite_another():
    with pytest.raises(ti.TaskRefError):
        ti.index_by_ref([rec(9001), rec(9001)])


def test_rows_with_no_usable_post_id_are_reported_not_guessed():
    out = ti.check_missing_refs([{"post_id": None, "staff_id": 136},
                                 {"post_id": "x", "staff_id": 85},
                                 {"post_id": 9001, "staff_id": 136}])
    assert [f.code for f in out] == [ti.MISSING_BP_REF] * 2


# --- updates attached to the wrong task -----------------------------------

def test_an_update_on_somebody_elses_task_is_caught():
    """The failure row-position anchoring hides completely."""
    tasks = [rec(9001, staff_id=136), rec(9002, staff_id=85)]
    out = ti.check_update_alignment(
        tasks, [{"item_id": "BP-9001", "staff_id": 85}])
    assert [f.code for f in out] == [ti.FOREIGN_UPDATE]
    assert "belongs to staff 136" in out[0].detail


def test_an_update_on_a_task_not_in_scope_is_an_orphan():
    out = ti.check_update_alignment(
        [rec(9001)], [{"item_id": "BP-7777", "staff_id": 136}])
    assert [f.code for f in out] == [ti.ORPHAN_UPDATE]


def test_an_update_with_no_task_reference_is_an_orphan():
    """A row number is not an identity, in either reference scheme."""
    out = ti.check_update_alignment(
        [rec(9001)], [{"item_id": "row 14", "staff_id": 136}])
    assert [f.code for f in out] == [ti.ORPHAN_UPDATE]
    assert "neither a BP nor a temporary task reference" in out[0].detail


def test_a_correctly_attached_update_raises_nothing():
    out = ti.check_update_alignment(
        [rec(9001, staff_id=136)],
        [{"item_id": "BP-9001", "staff_id": 136}])
    assert out == []


# --- the reordering guard -------------------------------------------------

def test_reordering_the_same_tasks_changes_nothing():
    """IMPORTDATA can return rows in any order; meaning must not move."""
    tasks = [rec(9001, 136), rec(9002, 136), rec(9003, 85), rec(9004, 85)]
    shuffled = tasks[:]
    random.Random(7).shuffle(shuffled)

    assert ti.stable_order(shuffled) == ti.stable_order(tasks)
    assert ti.index_by_ref(shuffled) == ti.index_by_ref(tasks)


def test_inserting_a_row_does_not_move_another_tasks_result():
    before = ti.index_by_ref([rec(9001, 136), rec(9003, 85)])
    after = ti.index_by_ref([rec(9001, 136), rec(9002, 136), rec(9003, 85)])
    assert after["BP-9001"] == before["BP-9001"]
    assert after["BP-9003"] == before["BP-9003"]


def test_a_task_dropping_out_of_scope_does_not_shift_the_others():
    full = ti.index_by_ref([rec(9001, 136), rec(9002, 136), rec(9003, 85)])
    reduced = ti.index_by_ref([rec(9001, 136), rec(9003, 85)])
    assert reduced["BP-9003"] == full["BP-9003"]
    assert "BP-9002" not in reduced


def test_stable_order_groups_by_person_then_task():
    out = ti.stable_order([rec(9003, 136), rec(9001, 85), rec(9002, 136)])
    assert [t.bp_ref for t in out] == ["BP-9001", "BP-9002", "BP-9003"]


# --- the combined report --------------------------------------------------

def test_the_integrity_report_collects_every_kind_of_finding():
    tasks = [rec(9001, 136), rec(9001, 136), rec(9002, 85)]
    out = ti.integrity_report(
        tasks,
        updates=[{"item_id": "BP-9002", "staff_id": 136},
                 {"item_id": "BP-7777", "staff_id": 85}],
        raw_rows=[{"post_id": None, "staff_id": 136}])
    codes = sorted({f["code"] for f in out})
    assert codes == [ti.DUPLICATE_BP_REF, ti.FOREIGN_UPDATE,
                     ti.MISSING_BP_REF, ti.ORPHAN_UPDATE]


def test_a_clean_collection_reports_nothing():
    assert ti.integrity_report(
        [rec(9001, 136)], updates=[{"item_id": "BP-9001", "staff_id": 136}],
        raw_rows=[{"post_id": 9001, "staff_id": 136}]) == []
