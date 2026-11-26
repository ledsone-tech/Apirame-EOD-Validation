"""The rules behind the Central Task Queue mirror and the live name lookup.

Everything here was written on 2026-11-26 and went live on the DM workbook
the same day. Each test pins a decision that, when it was wrong, put
something visibly wrong in front of the lead - the specific failure is
named in the test rather than left to a reader to reconstruct.

Fixtures are synthetic. `MEMBER_X` stands in for a person.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_queue as dq                       # noqa: E402
from collector import dm_sources as ds                      # noqa: E402
from collector import dm_workbook as dw                     # noqa: E402
from collector import queue_rules as qr                     # noqa: E402
from collector import task_identity as ti                   # noqa: E402
from collector import team_profile as tp                    # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))


# --------------------------------------------------------------------------
# the live name lookup
# --------------------------------------------------------------------------

class FakeDb:
    """Returns directory rows and records the parameters it was given."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def query(self, sql, params):
        self.calls.append((sql, params))
        ids = set(params.get("staff_ids", []))
        return [r for r in self.rows if r["staff_id"] in ids]


def test_display_names_maps_every_id_the_directory_knows():
    db = FakeDb([{"staff_id": 51, "name": "MEMBER_X"},
                 {"staff_id": 358, "name": "MEMBER_Y"}])
    assert ds.display_names(db, [51, 358]) == {51: "MEMBER_X",
                                               358: "MEMBER_Y"}


def test_an_unknown_id_is_absent_rather_than_invented():
    """The caller falls back to its own label; a name is never guessed."""
    db = FakeDb([{"staff_id": 51, "name": "MEMBER_X"}])
    assert ds.display_names(db, [51, 999]) == {51: "MEMBER_X"}


def test_a_blank_directory_name_is_dropped_not_used():
    db = FakeDb([{"staff_id": 51, "name": "   "},
                 {"staff_id": 52, "name": None}])
    assert ds.display_names(db, [51, 52]) == {}


def test_no_ids_means_no_query_at_all():
    db = FakeDb([])
    assert ds.display_names(db, []) == {}
    assert db.calls == [], "an empty list must not reach the database"


def test_the_lookup_is_read_only():
    assert ds.DIRECTORY_SQL.strip().upper().startswith("SELECT")
    for verb in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER"):
        assert verb not in ds.DIRECTORY_SQL.upper()


# --------------------------------------------------------------------------
# the mirror's dropdown-safe values
# --------------------------------------------------------------------------

def test_the_mirror_publisher_is_a_dropdown_value_not_a_bot_name():
    """`Publisher` is a short closed list of people who hold an account.
    Writing the bot's own name there flagged every mirrored row red."""
    assert dq.MIRROR_PUBLISHER == "BOT"


def test_the_mirror_prefix_matches_the_one_task_identity_uses():
    """The formulas test `LEFT(A5,4)="BOT-"` and the importer mints
    `BOT-BP-<id>`. If these two ever disagree, a mirrored row would be
    judged by the twelve-field check again."""
    assert dq.MIRROR_PREFIX == ti.IMPORTED_PREFIX
    assert ti.is_imported_ref(dq.MIRROR_PREFIX + "BP-1")


@pytest.mark.parametrize("due, expected_index", [
    ("2026-11-26", 0),      # due on the work date -> URGENT
    ("2026-11-25", 0),      # already overdue      -> URGENT
    ("2026-11-27", 2),      # later                -> NEEDS TO BE DONE
    ("2026-12-31", 2),
    (None, 2),              # no deadline          -> NEEDS TO BE DONE
])
def test_priority_is_banded_by_deadline(due, expected_index):
    assert dq.mirror_priority(due, "2026-11-26") == \
        qr.PRIORITY_VALUES[expected_index]


def test_every_banded_priority_is_one_the_dropdown_accepts():
    """The whole reason this function exists: the post's own priority
    (`TASK`, `URGENT`) is the DATABASE's vocabulary and is not in the
    sheet's eight, so writing it raw flagged every row."""
    for due in ("2026-11-26", "2026-11-30", None):
        assert dq.mirror_priority(due, "2026-11-26") in qr.PRIORITY_VALUES
    assert "TASK" not in qr.PRIORITY_VALUES


def test_a_datetime_due_date_bands_the_same_as_a_date_string():
    at = datetime(2026, 11, 26, 9, 0, tzinfo=SL)
    assert dq.mirror_priority(at, "2026-11-26") == qr.PRIORITY_VALUES[0]


# --------------------------------------------------------------------------
# the MIRROR branch in the two generated formulas
# --------------------------------------------------------------------------

def test_a_mirrored_row_is_never_called_incomplete():
    f = dq.required_fields_formula(5)
    assert '"MIRROR"' in f
    assert f.index('"MIRROR"') < f.index('"INCOMPLETE"'), \
        "the MIRROR branch must be tested BEFORE the completeness check"


def test_a_mirrored_row_lists_nothing_as_missing():
    assert f'IF(LEFT(A5,4)="{dq.MIRROR_PREFIX}",""' in \
        dq.missing_fields_formula(5)


def test_an_untouched_row_still_reads_blank_not_mirror():
    """A row nobody has typed in is EMPTY, not incomplete and not a
    mirror. Two hundred rows each announcing twelve missing fields is
    what the outer COUNTA guard prevents."""
    for f in (dq.required_fields_formula(5), dq.missing_fields_formula(5)):
        assert f.startswith('=IF(COUNTA(')
        assert ')=0,"",' in f


def test_the_formulas_reference_the_task_id_column():
    """`LEFT(A5,...)` only works while Task ID is column A."""
    assert dq.index_of("Task ID") == 0
    assert "LEFT(A5,4)" in dq.required_fields_formula(5)


# --------------------------------------------------------------------------
# the queue population rule
# --------------------------------------------------------------------------

def test_the_dm_queue_takes_open_work_due_from_the_work_date_on():
    """Asserted on the SQL text because the fault would be structural.

    Overdue work is deliberately excluded - 30 tasks, oldest due 3
    November, swamped the 9 that were current - and a held task must
    never reach the queue at all.
    """
    import import_assigned_tasks_to_queue as iat

    src = Path(iat.__file__).read_text(encoding="utf-8")
    assert "p.closed_at IS NULL" in src
    assert "p.due_on >= %(work_date)s::date" in src
    assert "ds.is_held_or_undelivered(p)" in src
    assert "ds.split_posts(" in src


def test_the_team18_path_is_unchanged():
    """Team 18 still mirrors what ARRIVED today, with the post's own
    priority and the bot's name - changing that was not asked for."""
    import import_assigned_tasks_to_queue as iat

    src = Path(iat.__file__).read_text(encoding="utf-8")
    assert 'if team == "team18":' in src
    assert "created_at::date = %(work_date)s" in src
    assert '"--team", default="team18"' in src


def test_the_mirror_joins_sheet_position_without_fanning_out():
    """`person_sheet_position` holds a row per RENDER; joining it raw
    multiplies the post and counts duplicates as real tasks."""
    import import_assigned_tasks_to_queue as iat

    src = Path(iat.__file__).read_text(encoding="utf-8")
    assert "GROUP BY staff_id, item_id" in src


# --------------------------------------------------------------------------
# the task-report runner's tab guard
# --------------------------------------------------------------------------

def test_the_report_runner_refuses_an_unknown_tab():
    """`--tab` exists to back-fill `dm_dashboard` for a past date. Any
    other tab has different columns, so writing to it would put the
    wrong shape on a live sheet."""
    import run_dm_task_report as rtr

    src = Path(rtr.__file__).read_text(encoding="utf-8")
    assert "allowed = (dw.REPORT_TAB, dw.DASHBOARD_TAB" in src
    assert "--tab must be one of" in src


def test_each_tab_is_shaped_for_its_own_question():
    """They shared one 25-column contract until 2026-11-26, when the
    project owner reported the result unreadable. The audit report keeps
    the wide shape; the reader-facing tabs are shaped for what they
    answer."""
    assert dw.spec(dw.REPORT_TAB).headers == dw.REPORT_HEADERS
    assert dw.spec(dw.DASHBOARD_TAB).headers == dw.DASHBOARD_HEADERS
    assert dw.spec(dw.EOD_SUMMARY_TAB).headers == dw.EOD_SUMMARY_HEADERS


def test_the_three_eod_tabs_sit_together_in_reading_order():
    """A day is read left to right: what the 15:00 checkpoint saw, then
    the tasks the bot assigned, then what the employee reported that
    evening. The two assignment universes are deliberately on SEPARATE
    tabs - one tab carrying assigned tasks, reported activities and
    summaries together is what nobody could read."""
    titles = list(dw.TAB_TITLES)
    i = titles.index("15-00 EOD Validation")
    assert titles[i + 1] == dw.EOD_SUMMARY_TAB
    assert titles[i + 2] == dw.DASHBOARD_TAB


# --------------------------------------------------------------------------
# the 09:00 tab reports what an employee is CARRYING
# --------------------------------------------------------------------------

def _post(pid, due=None, closed=None, note=None, shown="x", created=None):
    created = created or datetime(2026, 11, 20, 9, 0, tzinfo=SL)
    # `created_by` matters: classification is BY CREATOR, and a post
    # with no creator is UNCLASSIFIABLE rather than work. Every real post
    # carries one, so a fixture without it tests nothing real.
    return {"post_id": pid, "staff_id": 51, "created_by": "SEO Bot",
            "priority": "TASK", "text": "t", "due_on": due,
            "created_at": created, "closed_at": closed, "close_note": note,
            "first_shown_at": created if shown else None}


def test_the_morning_tab_counts_carried_work_not_only_arrivals():
    """It used to count only posts created that day.

    On 2026-11-26 that read 0 open and 0 overdue for all sixteen people
    while they were carrying 49 open tasks, 30 of them overdue - a lead
    would have concluded the team had nothing to do.
    """
    import run_dm_checkpoint as rc

    class Member:
        staff_id, label, is_resolved = 51, "MEMBER_X", True

    class Sheet:
        staff_id, read_state, tasks = 51, rc.mw.READ_OK, ()

    class Roster:
        members = [Member()]

    class Sched:
        def for_staff(self, _s):
            class C:
                @staticmethod
                def as_cells(_n):
                    return ("NOT_VERIFIABLE", "NOT_VERIFIABLE")
            return C()

    carried = [
        _post(1, due="2026-11-20"),                 # overdue
        _post(2, due="2026-11-20"),                 # overdue
        _post(3, due="2026-11-26"),                 # due on the work date
        _post(4, due="2026-12-01"),                 # due later
        _post(5, due=None),                         # open, no deadline
        _post(6, due="2026-11-20", closed=datetime(2026, 11, 21, 9, 0,
                                                   tzinfo=SL)),   # closed
        _post(7, due="2026-11-20", note="QUALITY_HOLD: MD-094",
              closed=datetime(2026, 11, 20, 9, 0, tzinfo=SL),
              shown=None),                          # held, never delivered
    ]
    rows = rc._qa_rows("2026-11-26", "2026-11-26T06:00:00+05:30", Roster(),
                       [], {51: Sheet()}, Sched(),
                       datetime(2026, 11, 26, 6, 0, tzinfo=SL),
                       in_scope=carried, profile=tp.DM,
                       display={51: "MEMBER_X"})
    H = list(dw.spec("09-00 Assignment QA").headers)
    row = dict(zip(H, rows[0]))

    assert row["Employee"] == "MEMBER_X"
    assert row["Open Actionable Tasks"] == 5     # 1,2,3,4,5 - not 6, not 7
    assert row["Overdue Tasks"] == 2             # 1,2
    assert row["Due Today"] == 1                 # 3
    assert row["Due Later"] == 1                 # 4
    assert row["New Assignments Today"] == 0     # nothing ARRIVED today


def test_the_three_always_unverifiable_columns_are_gone():
    """Each could only ever read NOT_VERIFIABLE for DM, and a column that
    never says anything costs a reader attention."""
    H = dw.spec("09-00 Assignment QA").headers
    for gone in ("Updates Verified by 09:00", "Expected By 09:00",
                 "Missing At 09:00"):
        assert gone not in H
    assert dw.QA_REMOVED_FROM_TEAM18 == ("Updates Verified by 09:00",)
