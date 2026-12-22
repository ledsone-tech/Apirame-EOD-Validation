"""Every task on the Daily Overview belongs to the person the source names.

The defect this pins, found on the recovered 2026-12-07 report: `publish.run`
handed `overview_rows` the MORNING task dictionary, so a task that arrived
after the baseline had no record to read its assignee from and fell into a
single row called `UNKNOWN`. That row held 29 of the day's 68 tasks and 23 of
its 28 done-claims, six people's rows counted the morning board alone, and one
person whose five tasks were all late-added had no row at all.

These tests use synthetic payloads, so they do not depend on a stored snapshot
(`snapshots/` is git-ignored and holds real employee records).
"""
from __future__ import annotations

from collector import publish as pb

WORKDAY = "2026-12-07"
#: An ON-checkpoint capture, so these tests exercise attribution and not the
#: off-checkpoint relabelling, which `test_baseline_checkpoint.py` covers.
CAPTURED = "2026-12-07T11:30:04.123456+05:30"

#: Column positions used below, from `overview_rows`'s 16-column row.
EMPLOYEE, ASSIGNMENT, TOTAL = 1, 3, 4
DONE, VERIFIED, REVIEW, NOTE = 11, 12, 13, 15


def task(tid, who, *, kind="OPTIMIZATION", account="LEDSone", place="UK"):
    return {"id": tid, "assignee_name": who, "work_type": kind,
            "account": account, "marketplace_name": place,
            "due_at": "2026-12-07T11:30:00Z"}


def frozen(ids, tasks):
    """A baseline pinning `ids`, with the morning state those tasks had."""
    return {
        "workday": WORKDAY,
        "checkpoint": "11:30",
        "captured_at_colombo": CAPTURED,
        "frozen_at_colombo": CAPTURED,
        "task_ids": list(ids),
        "classification": {str(i): "CARRIED" for i in ids},
        "morning_state": {
            str(i): {"state": "NOT_STARTED", "assignee_name": tasks[i]["assignee_name"]}
            for i in ids},
        "assignment_reasons": {},
    }


def reconciliation(completions, late=()):
    return {"rows": [{"task_id": tid, "completion": state}
                     for tid, state in completions.items()],
            "late_additions": list(late)}


def board(*tasks):
    return {t["id"]: t for t in tasks}


def rows_by_employee(rows):
    return {r[EMPLOYEE]: r for r in rows}


# --- the morning board alone is not the day -----------------------------------------------------

def scenario():
    """Two people on the baseline, a third holding only late-added work."""
    morning = board(task(1, "Ada"), task(2, "Ada"), task(3, "Brij"))
    late = board(task(4, "Ada"), task(5, "Brij"), task(6, "Chandra"),
                 task(7, "Chandra"))
    whole_day = {**morning, **late}
    base = frozen([1, 2, 3], morning)
    result = reconciliation(
        {1: "COMPLETED", 2: "IN_PROGRESS", 3: "NOT_STARTED", 4: "COMPLETED",
         5: "COMPLETED", 6: "COMPLETED", 7: "SUBMITTED"},
        late=[4, 5, 6, 7])
    evidence = {"1": {"evidence_state": "VERIFIED"},
                "4": {"evidence_state": "VERIFIED"},
                "6": {"evidence_state": "NO EVIDENCE"}}
    scope = pb.workday_scope(base, result)
    return base, result, morning, whole_day, evidence, scope


def test_the_morning_board_alone_produces_the_UNKNOWN_row_this_fixed():
    """The defect, stated as a test so the fix cannot be undone quietly."""
    base, result, morning, _whole, evidence, scope = scenario()
    rows = pb.overview_rows(base, result, morning, evidence, scope)
    unknown = rows_by_employee(rows).get("UNKNOWN")
    assert unknown is not None
    assert unknown[TOTAL] == 4                 # the four late-added tasks
    assert "Chandra" not in rows_by_employee(rows)


def test_the_whole_day_scope_attributes_every_task_to_a_real_person():
    base, result, _morning, whole, evidence, scope = scenario()
    rows = pb.overview_rows(base, result, whole, evidence, scope)
    by_name = rows_by_employee(rows)
    assert "UNKNOWN" not in by_name
    assert set(by_name) == {"Ada", "Brij", "Chandra"}
    assert by_name["Ada"][TOTAL] == 3          # 2 carried + 1 late
    assert by_name["Brij"][TOTAL] == 2
    assert by_name["Chandra"][TOTAL] == 2      # all late; still gets a row


def test_the_day_total_is_unchanged_by_the_fix():
    """Attribution moves tasks between rows. It must not add or lose one."""
    base, result, morning, whole, evidence, scope = scenario()
    before = pb.overview_rows(base, result, morning, evidence, scope)
    after = pb.overview_rows(base, result, whole, evidence, scope)
    assert sum(r[TOTAL] for r in before) == sum(r[TOTAL] for r in after) == 7
    for column in (DONE, VERIFIED, REVIEW):
        assert sum(r[column] for r in before) == sum(r[column] for r in after)


def test_the_assignee_comes_from_the_source_and_is_never_guessed():
    """A task whose payload names nobody stays UNKNOWN rather than being
    assigned to whoever held the neighbouring task."""
    base, result, _morning, whole, evidence, scope = scenario()
    whole = dict(whole)
    whole[6] = {**whole[6], "assignee_name": None}
    whole[7] = {**whole[7], "assignee_name": ""}
    rows = rows_by_employee(pb.overview_rows(base, result, whole, evidence, scope))
    assert rows["UNKNOWN"][TOTAL] == 2
    assert "Chandra" not in rows


# --- a done-claim is not verified work ----------------------------------------------------------

def test_a_done_claim_is_counted_as_claimed_and_NOT_as_verified():
    base, result, _morning, whole, evidence, scope = scenario()
    rows = rows_by_employee(pb.overview_rows(base, result, whole, evidence, scope))
    # Chandra: task 6 COMPLETED with NO EVIDENCE, task 7 SUBMITTED.
    assert rows["Chandra"][DONE] == 1
    assert rows["Chandra"][VERIFIED] == 0
    assert rows["Chandra"][REVIEW] == 2


def test_verified_counts_only_what_the_evidence_engine_called_VERIFIED():
    base, result, _morning, whole, _evidence, scope = scenario()
    rows = rows_by_employee(
        pb.overview_rows(base, result, whole, {}, scope))     # no evidence at all
    assert sum(r[VERIFIED] for r in rows.values()) == 0
    assert sum(r[DONE] for r in rows.values()) == 4           # the claims survive


def test_claimed_done_can_exceed_verified_and_that_is_the_point():
    base, result, _morning, whole, evidence, scope = scenario()
    rows = pb.overview_rows(base, result, whole, evidence, scope)
    assert sum(r[DONE] for r in rows) > sum(r[VERIFIED] for r in rows)


# --- the row still says how the work entered the day --------------------------------------------

def test_each_row_still_breaks_its_total_down_by_how_the_work_arrived():
    base, result, _morning, whole, evidence, scope = scenario()
    rows = rows_by_employee(pb.overview_rows(base, result, whole, evidence, scope))
    assert "2 carried over" in rows["Ada"][ASSIGNMENT]
    assert "1 late added" in rows["Ada"][ASSIGNMENT]
    assert "2 late added" in rows["Chandra"][ASSIGNMENT]
    assert "3 task(s) in the 2026-12-07 workday" in rows["Ada"][NOTE]


def test_no_eod_submission_is_ever_invented():
    """The Dashboard records none; these two columns must stay empty/NO SOURCE."""
    base, result, _morning, whole, evidence, scope = scenario()
    for row in pb.overview_rows(base, result, whole, evidence, scope):
        assert row[9] == ""                     # EOD Submitted At
        assert row[10] == pb.NO_EOD             # EOD Status
        assert row[14] == ""                    # Overall QA - no approved rule


def test_the_account_column_is_filled_for_late_added_work_too():
    """It was blank for the UNKNOWN row: no task record, no account."""
    base, result, _morning, whole, evidence, scope = scenario()
    rows = rows_by_employee(pb.overview_rows(base, result, whole, evidence, scope))
    assert rows["Chandra"][2] == "LEDSone / UK"
