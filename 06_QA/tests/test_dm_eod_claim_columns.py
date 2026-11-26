"""The DM Dashboard columns on `15-00 EOD Validation`, and the one matcher.

All fixtures are synthetic - CLAUDE.md forbids committing staff names or
employee content. `MEMBER_X` stands in for a person throughout.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import dm_eod_match as dmm                   # noqa: E402
from collector import dm_workbook as dw                     # noqa: E402

import run_dm_checkpoint as rc                              # noqa: E402

MEMBER_X = "MEMBER_X"


# --------------------------------------------------------------------------
# the header contract - one copy, never reordered
# --------------------------------------------------------------------------

def test_the_team18_columns_keep_their_published_order():
    """A shifted column writes correct cells into wrong meanings.

    Rows were already published against this order, so reordering or
    inserting would silently change what an existing row says.
    """
    assert dw.EOD_HEADERS_TEAM18 == (
        "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
        "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
        "Claimed done", "Evidence provided", "Evidence checked",
        "Verified completed", "Partial", "Blocked", "Not done", "No update",
        "Source unavailable", "System closed",
        "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
    )


def test_the_dm_columns_are_appended_never_inserted():
    # The nine are no longer on this tab at all. It carries EXACTLY
    # Team 18's 23 columns on the project owner's instruction of
    # 2026-11-26, and the DM Dashboard side moved to its own two tabs.
    # The constant stays, because those tabs still report the same nine
    # facts; what changed is where a reader finds them.
    assert dw.EOD_HEADERS == dw.EOD_HEADERS_TEAM18
    assert len(dw.EOD_HEADERS) == 23
    assert len(dw.EOD_HEADERS_DM_DASHBOARD) == 9


def test_the_writer_shares_one_header_contract_with_the_workbook():
    """Two writers, one shape. A second literal list would drift."""
    import write_dm_eod_row as wr

    assert wr.EXPECTED_HEADERS == list(dw.EOD_HEADERS)


# --------------------------------------------------------------------------
# a source that did not answer is never a zero
# --------------------------------------------------------------------------

def test_an_unavailable_dashboard_never_reports_zero_activities():
    """The whole point. A zero here says 'this person filed nothing',
    which would be a finding about them made out of a database outage."""
    cells = rc._eod_claim_cells(51, {}, "SOURCE_UNAVAILABLE", [])
    assert len(cells) == len(dw.EOD_HEADERS_DM_DASHBOARD)
    assert cells[-1] == "SOURCE_UNAVAILABLE"
    assert all(c == "NOT VERIFIED" for c in cells[:-1])
    assert 0 not in cells


def test_an_unresolved_identity_is_reported_not_guessed():
    """Source answered, but this person matched no Dashboard member."""
    cells = rc._eod_claim_cells(51, {99: None}, "OK", [])
    assert cells[-1] == "IDENTITY_UNRESOLVED"
    assert all(c == "NOT VERIFIED" for c in cells[:-1])


def test_identity_resolved_but_nothing_filed_is_not_submitted():
    """A missing KEY and a None VALUE mean different things.

    None means: identity resolved, source answered, no report for the date.
    That is a real NOT_SUBMITTED, not an unresolved identity.
    """
    cells = rc._eod_claim_cells(51, {51: None}, "OK",
                               [(1, "task"), (2, "task")])
    assert cells[0] == "NOT_SUBMITTED"
    assert cells[2] == 0                      # EOD activities
    assert cells[6] == 2                      # both assigned stay unmatched
    assert cells[-1] == "no report for this work date"


# --------------------------------------------------------------------------
# the matcher: identifiers only, never wording
# --------------------------------------------------------------------------

def test_a_shared_identifier_matches():
    r = dmm.match([(1, "Publish ABC12345 on Shopify")],
                  ["Updated ABC12345 meta description"])
    assert r.matched == 1
    assert r.unmatched_assigned == 0
    assert r.pairs == [(1, "ABC12345")]


def test_similar_wording_alone_never_matches():
    """The rule that stops manufactured completions.

    Both sides say 'updated the meta description'. Nothing ties them to the
    same page, so this must NOT be a match.
    """
    r = dmm.match([(1, "Update the meta description")],
                  ["Updated the meta description"])
    assert r.matched == 0
    assert r.unmatched_assigned == 1
    assert r.unmatched_eod == 1


def test_an_all_letter_token_is_not_an_identifier():
    """`SHOPIFY` is the SKU shape but is a platform, not a product."""
    assert dmm.sku_tokens("Publish on SHOPIFY") == set()
    assert dmm.sku_tokens("URGENT STEADY work") == set()


def test_an_identifier_must_carry_a_digit():
    assert dmm.sku_tokens("ABCDEFGH") == set()
    assert dmm.sku_tokens("ABCDEF12") == {"ABCDEF12"}


def test_a_bundle_identifier_survives():
    assert dmm.sku_tokens("ship ABC12345+XY99") == {"ABC12345+XY99"}


def test_matching_is_case_insensitive():
    r = dmm.match([(1, "Publish ABC12345")], ["done abc12345"])
    assert r.matched == 1


def test_no_identifiers_anywhere_is_distinguished_from_found_nothing():
    """'The comparison could not run' is not 'it ran and found nothing'."""
    silent = dmm.match([(1, "write the copy")], ["wrote some copy"])
    assert silent.no_identifiers is True

    ran = dmm.match([(1, "Publish ABC12345")], ["did QR77777"])
    assert ran.no_identifiers is False
    assert ran.matched == 0


def test_the_report_body_counts_for_the_assigned_side():
    """An identifier is often named in the prose or the evidence list
    rather than inside a task row, so the whole body is searched."""
    r = dmm.match([(1, "Publish ABC12345")],
                  ["generic activity with no id"],
                  report_blob="## Evidence\n- https://x/p/ABC12345")
    assert r.matched == 1


def test_an_empty_report_leaves_every_assigned_task_unmatched():
    r = dmm.match([(1, "Publish ABC12345"), (2, "Publish QR77777")], [])
    assert r.matched == 0
    assert r.unmatched_assigned == 2
    assert r.unmatched_eod == 0


def test_the_matcher_mutates_nothing():
    assigned = [(1, "Publish ABC12345")]
    activities = ["Updated ABC12345"]
    dmm.match(assigned, activities)
    assert assigned == [(1, "Publish ABC12345")]
    assert activities == ["Updated ABC12345"]


# --------------------------------------------------------------------------
# a comparison that could not run is never published as a count
# --------------------------------------------------------------------------

def _report(tasks, content="", **kw):
    """A minimal EodReport stand-in. Only the fields the cells read."""
    class _T:
        def __init__(self, d):
            self.description = d

    class _R:
        pass

    r = _R()
    r.tasks = [_T(t) for t in tasks]
    r.content = content or " ".join(tasks)
    r.task_count = len(tasks)
    r.reported_total_raw = kw.get("reported", "7h 00m")
    r.calculated_minutes = kw.get("minutes", 420)
    r.submitted_at = kw.get("submitted_at")
    r.is_leave = kw.get("is_leave", False)
    r.edited_after_submission = kw.get("edited", False)
    return r


def test_prose_on_either_side_makes_all_three_match_columns_unverifiable():
    """The finding that drove this.

    A DM SEO employee's assigned tasks carry SKUs but her EOD is written in
    prose. Every assigned task is then unmatched BY CONSTRUCTION, and
    publishing `25` would describe her report's writing style as though it
    described her work.
    """
    cells = rc._eod_claim_cells(
        51, {51: _report(["wrote some copy", "fixed a heading"])}, "OK",
        [(1, "Publish ABC12345"), (2, "Publish QR77777")])
    matched, un_assigned, un_eod = cells[5], cells[6], cells[7]
    assert matched == "NOT_VERIFIABLE"
    assert un_assigned == "NOT_VERIFIABLE"
    assert un_eod == "NOT_VERIFIABLE"
    assert "could not run" in cells[-1]


def test_identifiers_on_both_sides_do_produce_counts():
    """The guard must not swallow a comparison that CAN run."""
    cells = rc._eod_claim_cells(
        51, {51: _report(["updated ABC12345 meta", "did QR77777"])}, "OK",
        [(1, "Publish ABC12345"), (2, "Publish ZZ88888")])
    assert cells[5] == 1                    # ABC12345 matched
    assert cells[6] == 1                    # ZZ88888 unmatched
    assert cells[7] == 1                    # QR77777 not in any assigned task
    assert "could not run" not in cells[-1]


def test_the_submission_time_is_the_dashboards_own_timestamp():
    from datetime import datetime, timedelta, timezone

    sl = timezone(timedelta(hours=5, minutes=30))
    at = datetime(2026, 11, 25, 17, 47, 23, tzinfo=sl)
    cells = rc._eod_claim_cells(51, {51: _report(["x"], submitted_at=at)},
                                "OK", [])
    assert cells[1] == "2026-11-25T17:47:23+05:30"


def test_leave_is_reported_as_leave_not_as_a_submission():
    cells = rc._eod_claim_cells(
        51, {51: _report([], is_leave=True)}, "OK", [])
    assert cells[0] == "LEAVE"


def test_an_edit_after_submission_is_surfaced():
    cells = rc._eod_claim_cells(
        51, {51: _report(["x"], edited=True)}, "OK", [])
    assert "edited after submission" in cells[-1]


# --------------------------------------------------------------------------
# a task the employee was never shown is not their workload
# --------------------------------------------------------------------------

def _post(post_id=1, close_note=None, created=None, closed=None,
          first_shown_at=None):
    from datetime import datetime, timedelta, timezone

    sl = timezone(timedelta(hours=5, minutes=30))
    created = created or datetime(2026, 11, 25, 9, 0, tzinfo=sl)
    return {"post_id": post_id, "close_note": close_note,
            "created_at": created, "closed_at": closed,
            "first_shown_at": first_shown_at}


def test_a_gate_hold_is_not_the_employees_workload():
    assert rc._is_held_or_undelivered(
        _post(close_note="QUALITY_HOLD: MD-094 Q19 unanswered")) is True


def test_a_hold_is_matched_case_insensitively_and_when_padded():
    assert rc._is_held_or_undelivered(
        _post(close_note="  quality_hold trailing text")) is True


def test_closed_in_the_same_instant_and_never_rendered_is_not_workload():
    from datetime import datetime, timedelta, timezone

    sl = timezone(timedelta(hours=5, minutes=30))
    t = datetime(2026, 11, 25, 9, 0, tzinfo=sl)
    assert rc._is_held_or_undelivered(
        _post(created=t, closed=t, first_shown_at=None)) is True


def test_a_task_that_reached_the_sheet_and_was_later_closed_is_workload():
    """Delivered then closed is a DIFFERENT question from never delivered.

    Treating it as undelivered would quietly drop real completed work.
    """
    from datetime import datetime, timedelta, timezone

    sl = timezone(timedelta(hours=5, minutes=30))
    t = datetime(2026, 11, 25, 9, 0, tzinfo=sl)
    assert rc._is_held_or_undelivered(
        _post(created=t, closed=t + timedelta(hours=3),
              first_shown_at=t)) is False
    # same instant, but it DID render
    assert rc._is_held_or_undelivered(
        _post(created=t, closed=t, first_shown_at=t)) is False


def test_an_open_post_with_a_null_close_note_is_workload():
    """The NULL trap. `NOT (NULL LIKE 'QUALITY_HOLD%')` is NULL, and a
    filter built on that drops every genuinely open task - once reported
    as 367 actionable and 0 overdue for someone who had 9 and 8."""
    assert rc._is_held_or_undelivered(_post(close_note=None)) is False


# --------------------------------------------------------------------------
# the 09:00 tab must not count a task nobody was given
# --------------------------------------------------------------------------

def test_the_qa_tab_excludes_held_tasks_but_still_shows_them():
    """The defect found on the first live run.

    All 59 posts created that day for the pilot employee carried
    QUALITY_HOLD and none had ever rendered to her sheet, yet the row read
    `New Assignments Today 59` and `Completed Rows 59`. Excluding them and
    saying nothing would be the opposite error: the delivery failure would
    become invisible.
    """
    from datetime import datetime, timedelta, timezone

    sl = timezone(timedelta(hours=5, minutes=30))
    t = datetime(2026, 11, 26, 8, 0, tzinfo=sl)

    class Arr:
        arrival_class = rc.dex.ON_TIME

    class Member:
        staff_id = 51
        label = MEMBER_X
        is_resolved = True

    class Sheet:
        staff_id = 51
        read_state = rc.mw.READ_OK
        tasks = ()

    class Roster:
        members = [Member()]

    class Sched:
        def for_staff(self, _sid):
            class C:
                @staticmethod
                def as_cells(_n):
                    return ("NOT_VERIFIABLE", "NOT_VERIFIABLE")
            return C()

    def post(pid, held):
        return {"post_id": pid, "staff_id": 51, "post_class": rc.ds.WORK,
                "priority": "TASK", "text": "x", "due_on": None,
                "created_at": t,
                "closed_at": t if held else None,
                "close_note": "QUALITY_HOLD: MD-094" if held else None,
                "first_shown_at": None if held else t}

    classified = [(post(n, True), Arr()) for n in range(1, 60)]
    classified += [(post(100, False), Arr())]

    rows = rc._qa_rows("2026-11-26", "2026-11-26T09:00:00+05:30", Roster(),
                       classified, {51: Sheet()}, Sched(), t)
    hdr = list(rc.dw.spec("09-00 Assignment QA").headers)
    row = dict(zip(hdr, rows[0]))

    assert row["Total Tasks in Scope"] == 1
    assert row["New Assignments Today"] == 1
    assert row["Completed Rows"] == 0
    assert row["Held / Never Delivered"] == 59
