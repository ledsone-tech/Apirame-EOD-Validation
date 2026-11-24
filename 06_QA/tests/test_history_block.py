"""Accumulating history on one tab, newest first.

The property that matters most is not the ordering - it is that a re-run
cannot duplicate a date and cannot lose one. A checkpoint runs twice for
the same work date more often than it looks: a recovery run, a `--only`
refresh, a retry after a 429. If any of those appended instead of
replacing, the tab would show one date twice with two different readings
and no way to tell which was real.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import history_block as hb          # noqa: E402


def r(date, who, n=1):
    return [date, f"{date}T09:00:01+05:30", who, str(n)]


D19 = [r("2026-11-19", "Arudchelvi"), r("2026-11-19", "Jathisha")]
D18 = [r("2026-11-18", "Arudchelvi"), r("2026-11-18", "Jathisha")]
D17 = [r("2026-11-17", "Arudchelvi")]


# ===========================================================================
# Ordering
# ===========================================================================

def test_today_goes_on_top_and_older_dates_follow_newest_first():
    out = hb.merge(D17 + D18, D19, "2026-11-19")
    assert hb.dates_on(out) == ["2026-11-19", "2026-11-18", "2026-11-17"]


def test_the_order_of_the_existing_tab_does_not_matter():
    """It is sorted by date, not trusted to already be in order."""
    out = hb.merge(D18 + D17, D19, "2026-11-19")
    assert hb.dates_on(out) == ["2026-11-19", "2026-11-18", "2026-11-17"]


def test_one_blank_row_separates_each_date_block():
    out = hb.merge(D18, D19, "2026-11-19")
    blanks = [i for i, row in enumerate(out) if not any(row)]
    assert len(blanks) == 1
    assert out[:2] == D19
    assert out[blanks[0] + 1:] == D18


def test_no_separator_before_the_first_block():
    out = hb.merge([], D19, "2026-11-19")
    assert out == D19
    assert any(out[0])


# ===========================================================================
# A re-run corrects, never duplicates
# ===========================================================================

def test_rerunning_the_same_date_replaces_that_block():
    first = hb.merge(D18, D19, "2026-11-19")
    corrected = [r("2026-11-19", "Arudchelvi", 99),
                 r("2026-11-19", "Jathisha", 99)]
    second = hb.merge(first, corrected, "2026-11-19")
    assert hb.dates_on(second) == ["2026-11-19", "2026-11-18"]
    assert second[0][3] == "99", "the newer reading did not win"
    assert hb.row_count(second) == 4, "the date was duplicated"


def test_a_rerun_does_not_disturb_any_other_date():
    first = hb.merge(D17 + D18, D19, "2026-11-19")
    second = hb.merge(first, [r("2026-11-19", "Only", 5)], "2026-11-19")
    kept = [row for row in second if row and row[0] == "2026-11-18"]
    assert kept == D18
    assert [row for row in second if row and row[0] == "2026-11-17"] == D17


def test_merging_is_stable_when_nothing_changed():
    """Running it twice with the same input gives the same tab."""
    once = hb.merge(D18, D19, "2026-11-19")
    twice = hb.merge(once, D19, "2026-11-19")
    assert once == twice


def test_a_date_with_fewer_rows_than_before_shrinks_the_block():
    """Four employees today, five yesterday: the block must not keep five."""
    wide = [r("2026-11-19", n) for n in "ABCDE"]
    first = hb.merge([], wide, "2026-11-19")
    narrow = [r("2026-11-19", n) for n in "ABC"]
    second = hb.merge(first, narrow, "2026-11-19")
    assert hb.row_count(second) == 3


# ===========================================================================
# Nothing is lost
# ===========================================================================

def test_an_undated_row_is_kept_at_the_bottom_not_dropped():
    stray = [["", "", "someone typed this", ""]]
    out = hb.merge(D18 + stray, D19, "2026-11-19")
    assert hb.dates_on(out) == ["2026-11-19", "2026-11-18", ""]
    assert stray[0] in out


def test_blank_rows_the_lead_left_behind_do_not_multiply():
    """Separators are rewritten each time, never accumulated."""
    messy = D18 + [[], [], []] + D17 + [[]]
    out = hb.merge(messy, D19, "2026-11-19")
    blanks = [i for i, row in enumerate(out) if not any(row)]
    assert len(blanks) == 2, "one separator per gap, no more"
    assert hb.row_count(out) == 5


def test_a_blank_row_cannot_split_a_date_in_two():
    split = [D18[0], [], D18[1]]
    out = hb.merge(split, D19, "2026-11-19")
    assert hb.dates_on(out) == ["2026-11-19", "2026-11-18"]
    eighteen = [row for row in out if row and row[0] == "2026-11-18"]
    assert len(eighteen) == 2


def test_every_existing_row_survives_a_merge():
    out = hb.merge(D17 + D18, D19, "2026-11-19")
    for row in D17 + D18 + D19:
        assert row in out


# ===========================================================================
# Grouping
# ===========================================================================

def test_group_by_date_keeps_row_order_within_a_date():
    groups = dict(hb.group_by_date(D18))
    assert groups["2026-11-18"] == D18


def test_row_count_ignores_separators():
    assert hb.row_count(D19 + [[]] + D18) == 4


def test_date_of_tolerates_a_short_row():
    assert hb.date_of([], 0) == ""
    assert hb.date_of(["2026-11-19"], 0) == "2026-11-19"
    assert hb.date_of(["a", "b"], 5) == ""


# ===========================================================================
# rebuild: bulk migration lands in the same shape as daily accumulation
# ===========================================================================

def test_rebuild_orders_every_date_newest_first():
    """Folding several archives in at once must not leave the last on top.

    `merge` puts its own block first by design, so merging 11-17 then 11-18
    into a tab holding 11-19 produced 18, 19, 17. That was a real bug in
    the migration script, caught here.
    """
    pile = hb.merge(hb.merge(D19, D17, "2026-11-17"), D18, "2026-11-18")
    # exactly what the migration script printed before rebuild() existed
    assert hb.dates_on(pile) == ["2026-11-18", "2026-11-19", "2026-11-17"]
    assert hb.dates_on(hb.rebuild(pile)) ==         ["2026-11-19", "2026-11-18", "2026-11-17"]


def test_rebuild_loses_no_row():
    pile = D18 + [[]] + D19 + D17
    out = hb.rebuild(pile)
    assert hb.row_count(out) == hb.row_count(pile)
    for row in D17 + D18 + D19:
        assert row in out


def test_rebuild_is_idempotent():
    once = hb.rebuild(D17 + D19 + D18)
    assert hb.rebuild(once) == once


def test_rebuild_keeps_one_separator_between_blocks():
    out = hb.rebuild(D17 + D18 + D19)
    blanks = [i for i, r in enumerate(out) if not any(r)]
    assert len(blanks) == 2


def test_rebuild_of_an_already_ordered_block_changes_nothing():
    ordered = hb.merge(D17 + D18, D19, "2026-11-19")
    assert hb.rebuild(ordered) == ordered
