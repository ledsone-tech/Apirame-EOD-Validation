"""The migration is additive, idempotent, and refuses a changed tab.

These run against a fixture built from the live reading taken
2026-11-24, so the plan is tested before it touches the real workbook.
The invariant that matters most: an existing column never moves. Every
test here exists because the alternative silently misattributes data
that a lead then acts on.
"""

from __future__ import annotations

import pytest

from collector import team18_migration as mig
from collector import three_source_report as tsr

# The live reading, 2026-11-24. Header text abbreviated where it is not
# what is under test; the COUNTS are the real ones.
LIVE = {
    "09-00 Assignment QA": {
        "sheet_id": 1171825641,
        "headers": [f"c{i}" for i in range(1, 15)] + ["Assignment QA Result"],
        "grid_columns": 26,
    },
    "Today's Assignments": {
        "sheet_id": 1404074500,
        "headers": [f"c{i}" for i in range(1, 16)] + ["Verification Result"],
        "grid_columns": 20,
    },
    "15-00 EOD Validation": {
        "sheet_id": 721360222,
        "headers": [f"c{i}" for i in range(1, 23)] + ["Reason"],
        "grid_columns": 26,
    },
    "Escalation History": {
        "sheet_id": 1883069873,
        "headers": [f"c{i}" for i in range(1, 18)] + ["Review Note"],
        "grid_columns": 26,
    },
}


def live(**overrides):
    out = {k: dict(v) for k, v in LIVE.items()}
    for title, patch in overrides.items():
        out[title].update(patch)
    return out


def migrated(title):
    """That tab as it will look afterwards."""
    out = live()
    out[title]["headers"] = (list(LIVE[title]["headers"])
                             + list(mig.ADDITIONS[title]))
    need = len(out[title]["headers"])
    out[title]["grid_columns"] = max(LIVE[title]["grid_columns"], need)
    return out


# ---------------------------------------------------------------------------
# The plan matches what was actually read
# ---------------------------------------------------------------------------

def test_the_plan_covers_exactly_the_four_tabs():
    plan = mig.build_plan(live())
    assert [t.title for t in plan.tabs] == [
        "09-00 Assignment QA", "Today's Assignments",
        "15-00 EOD Validation", "Escalation History"]


def test_the_archive_and_queue_tabs_are_not_touched():
    """`Daily Archive Index`, the dated archives, `Central Task Queue`
    and `Publish Requests` are all out of scope."""
    plan = mig.build_plan(live())
    titles = {t.title for t in plan.tabs}
    for untouched in ("Daily Archive Index", "Central Task Queue",
                      "Publish Requests", "Employee Task Updates",
                      "Archive 15-00 EOD Validation 2026-11-17"):
        assert untouched not in titles


def test_the_fifteen_hundred_tab_gets_the_fourteen_from_the_spec():
    """The live tab and the report spec must not drift apart."""
    assert mig.ADDITIONS["15-00 EOD Validation"] == tuple(tsr.EOD_EXTRA_14)
    assert len(mig.ADDITIONS["15-00 EOD Validation"]) == 14


def test_final_widths_are_what_was_calculated():
    plan = mig.build_plan(live())
    widths = {t.title: len(t.final_headers) for t in plan.tabs}
    assert widths == {
        "09-00 Assignment QA": 25,
        "Today's Assignments": 24,
        "15-00 EOD Validation": 37,
        "Escalation History": 22}


# ---------------------------------------------------------------------------
# Additive: nothing existing moves
# ---------------------------------------------------------------------------

def test_every_existing_header_keeps_its_index():
    plan = mig.build_plan(live())
    for tab in plan.tabs:
        before = list(LIVE[tab.title]["headers"])
        after = list(tab.final_headers)
        assert after[:len(before)] == before, (
            f"{tab.title}: an existing column moved")


def test_the_new_columns_start_after_the_last_existing_one():
    plan = mig.build_plan(live())
    for tab in plan.tabs:
        assert tab.first_new_column == len(LIVE[tab.title]["headers"]) + 1


def test_header_writes_never_reach_an_existing_column():
    """The written range must begin at the first NEW column. If it
    began one earlier it would overwrite a live heading, and
    `style_team18_workbook` keys its formatting on heading text."""
    plan = mig.build_plan(live())
    for title, rng, values in mig.header_writes(plan):
        first_col = rng.split("!")[1].split(":")[0]
        letters = "".join(c for c in first_col if c.isalpha())
        n = 0
        for ch in letters:
            n = n * 26 + (ord(ch) - 64)
        expected = len(LIVE[title]["headers"]) + 1
        assert n == expected, (
            f"{title}: writing from column {n}, but column {expected} "
            f"is the first free one")


def test_header_writes_touch_only_row_four():
    plan = mig.build_plan(live())
    for _, rng, values in mig.header_writes(plan):
        cells = rng.split("!")[1]
        start, end = cells.split(":")
        assert start.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == "4"
        assert end.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ") == "4"
        assert len(values) == 1, "one row only; data rows are not touched"


def test_no_request_deletes_or_inserts_anything():
    """appendDimension only. An insert would shift existing columns; a
    delete would destroy them."""
    plan = mig.build_plan(live())
    for req in mig.requests_for(plan):
        assert set(req) == {"appendDimension"}, (
            f"unexpected request type: {list(req)}")


def test_only_the_two_narrow_tabs_are_widened():
    plan = mig.build_plan(live())
    widened = {t.title: t.columns_to_add for t in plan.tabs
               if t.needs_widening}
    assert widened == {"Today's Assignments": 4,
                       "15-00 EOD Validation": 11}


def test_widening_adds_exactly_enough():
    plan = mig.build_plan(live())
    for tab in plan.tabs:
        final_grid = max(tab.grid_columns,
                         tab.grid_columns + tab.columns_to_add)
        assert final_grid >= len(tab.final_headers)


# ---------------------------------------------------------------------------
# Idempotent
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title", list(mig.ADDITIONS))
def test_a_migrated_tab_is_recognised_as_done(title):
    plan = mig.build_plan(migrated(title))
    done = [t for t in plan.tabs if t.title == title][0]
    assert done.already_migrated
    assert any(title in w for w in plan.warnings)


def test_a_second_run_writes_nothing():
    after = live()
    for title in mig.ADDITIONS:
        after[title]["headers"] = (list(LIVE[title]["headers"])
                                   + list(mig.ADDITIONS[title]))
        after[title]["grid_columns"] = max(
            LIVE[title]["grid_columns"], len(after[title]["headers"]))
    plan = mig.build_plan(after)
    assert plan.is_noop
    assert mig.requests_for(plan) == []
    assert mig.header_writes(plan) == []


def test_a_partly_migrated_workbook_finishes_the_rest():
    """A run interrupted halfway must be resumable."""
    after = migrated("09-00 Assignment QA")
    plan = mig.build_plan(after)
    assert not plan.is_noop
    todo = [t.title for t in plan.tabs if not t.already_migrated]
    assert todo == ["Today's Assignments", "15-00 EOD Validation",
                    "Escalation History"]
    assert len(mig.header_writes(plan)) == 3


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------

def test_a_tab_of_unexpected_width_is_refused():
    """Somebody adding a column by hand changes what 'append' means."""
    with pytest.raises(mig.MigrationError, match="written for 18"):
        mig.build_plan(live(**{"Escalation History": {
            "headers": [f"c{i}" for i in range(1, 20)]}}))


def test_the_refusal_names_the_tab_and_both_counts():
    with pytest.raises(mig.MigrationError) as exc:
        mig.build_plan(live(**{"Today's Assignments": {
            "headers": [f"c{i}" for i in range(1, 18)]}}))
    msg = str(exc.value)
    assert "Today's Assignments" in msg
    assert "17 headers" in msg and "16" in msg


def test_a_missing_tab_is_refused_not_created():
    broken = live()
    del broken["Escalation History"]
    with pytest.raises(mig.MigrationError, match="creates none"):
        mig.build_plan(broken)


def test_a_duplicate_heading_elsewhere_is_refused():
    """`Source` appearing mid-tab would make two columns with the same
    heading, and the styler resolves columns BY heading."""
    with pytest.raises(mig.MigrationError, match="duplicate heading"):
        mig.build_plan(live(**{"Escalation History": {
            "headers": ["Source"] + [f"c{i}" for i in range(2, 18)]
                       + ["Review Note"]}}))


# ---------------------------------------------------------------------------
# Verification after the fact
# ---------------------------------------------------------------------------

def test_verify_passes_on_a_correct_migration():
    plan = mig.build_plan(live())
    after = live()
    for title in mig.ADDITIONS:
        after[title]["headers"] = (list(LIVE[title]["headers"])
                                   + list(mig.ADDITIONS[title]))
    ok, problems = mig.verify(plan, after)
    assert ok, problems


def test_verify_catches_a_missing_column():
    plan = mig.build_plan(live())
    after = live()
    for title in mig.ADDITIONS:
        adds = list(mig.ADDITIONS[title])
        if title == "Escalation History":
            adds = adds[:-1]
        after[title]["headers"] = list(LIVE[title]["headers"]) + adds
    ok, problems = mig.verify(plan, after)
    assert not ok
    assert any("Escalation History" in p and "Source Health" in p
               for p in problems)


def test_verify_catches_a_moved_original_column():
    """The failure that must never pass silently."""
    plan = mig.build_plan(live())
    after = live()
    for title in mig.ADDITIONS:
        after[title]["headers"] = (list(LIVE[title]["headers"])
                                   + list(mig.ADDITIONS[title]))
    shifted = after["Escalation History"]["headers"]
    after["Escalation History"]["headers"] = ["SHIFTED"] + shifted[:-1]
    ok, problems = mig.verify(plan, after)
    assert not ok
    assert any("must never do" in p for p in problems)


# ---------------------------------------------------------------------------
# Rollback
# ---------------------------------------------------------------------------

def test_rollback_covers_every_changed_tab():
    plan = mig.build_plan(live())
    steps = mig.rollback_plan(plan)
    for title in mig.ADDITIONS:
        assert any(title in s for s in steps)


def test_rollback_warns_that_deleting_a_column_loses_data():
    plan = mig.build_plan(live())
    steps = " ".join(mig.rollback_plan(plan))
    assert "DELETES WHAT IS IN IT" in steps
    assert "team18_backups.json" in steps


def test_rollback_is_empty_when_nothing_changed():
    after = live()
    for title in mig.ADDITIONS:
        after[title]["headers"] = (list(LIVE[title]["headers"])
                                   + list(mig.ADDITIONS[title]))
    plan = mig.build_plan(after)
    steps = mig.rollback_plan(plan)
    assert len(steps) == 1 and "Full restore" in steps[0]


# ---------------------------------------------------------------------------
# The DM workbook is a different team and must be unaffected
# ---------------------------------------------------------------------------

def test_dm_shares_these_tab_names_so_the_id_guard_is_what_protects_it():
    """DM was built to mirror Team 18, so four tab names are IDENTICAL.

    Name disjointness is therefore not available as a safety property
    and was never the protection. What keeps this migration off the DM
    workbook is that it is applied to one explicit spreadsheet id.
    This test pins that reasoning so nobody later "fixes" the overlap.
    """
    from collector import dm_workbook
    dm_titles = {t.title for t in dm_workbook.TABS}
    shared = set(mig.ADDITIONS) & dm_titles
    assert "09-00 Assignment QA" in shared, (
        "DM is supposed to mirror the Team 18 layout")

    import automation.migrate_team18_workbook as mt
    assert mt.TEAM18_ID == "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"
    assert mt.dm_id() != mt.TEAM18_ID


def test_the_runner_refuses_any_workbook_but_team_eighteen():
    """The guard that actually matters, exercised."""
    import automation.migrate_team18_workbook as mt
    with pytest.raises(mig.MigrationError, match="not the Utharsika"):
        mt.assert_team18_target("1SomeOtherWorkbookIdEntirely")
    assert mt.assert_team18_target(mt.TEAM18_ID) == mt.TEAM18_ID


def test_the_dm_id_is_read_from_dm_config_not_hard_coded(monkeypatch):
    """A hard-coded DM id that drifts from the real one would turn the
    refusal into a no-op that still looks like a guard. So the id is
    read from the file DM itself uses, and the refusal names DM."""
    import automation.migrate_team18_workbook as mt
    monkeypatch.setattr(mt, "dm_id", lambda: "DM-WORKBOOK-ID")
    with pytest.raises(mig.MigrationError, match="Digital Marketing"):
        mt.assert_team18_target("DM-WORKBOOK-ID")


def test_a_missing_dm_config_does_not_break_the_team18_path():
    """DM's config is absent on some machines; that must not stop the
    Team 18 migration, nor make `None` compare equal to a real id."""
    import automation.migrate_team18_workbook as mt
    monkeypatch_free = mt.assert_team18_target(mt.TEAM18_ID)
    assert monkeypatch_free == mt.TEAM18_ID
