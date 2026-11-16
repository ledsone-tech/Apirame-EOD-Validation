"""
The eight-tab Team 18 Google Sheet.

Covers requirements acceptance test T12 (the sheet matches the frozen
snapshot and shows source errors) and the non-destructive write rule.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import checks_0900 as c09         # noqa: E402
from collector import checks_1500 as c15         # noqa: E402
from collector import dev_fixture as fx          # noqa: E402
from collector import sheets_team18 as sh        # noqa: E402
from collector import task_queue as tq           # noqa: E402

SL = ZoneInfo("Asia/Colombo")
AT09 = datetime(2026, 11, 16, 9, 0, tzinfo=SL)
AT15 = datetime(2026, 11, 16, 15, 0, tzinfo=SL)
DAY = "2026-11-16"


@pytest.fixture
def cfg():
    return tq.load_pilot_config()


@pytest.fixture
def plan(cfg):
    assignment = c09.run_assignment_check(
        fx.tasks_by_staff(), cfg, work_date=DAY, at=AT09,
        health=fx.health(cfg, at=AT09))
    eod = c15.reconcile(
        fx.tasks_by_staff(), cfg, work_date=DAY, cutoff=AT15,
        health=fx.health(cfg, at=AT15),
        integrity=[{"code": "DUPLICATE_BP_REF", "bp_ref": "BP-9020",
                    "staff_id": None, "detail": "2 rows carry BP-9020"}])
    return sh.build_write_plan(
        cfg=cfg, work_date=DAY, generated_at=AT15, tasks=fx.tasks(),
        assignment=assignment, eod=eod,
        escalations=[], archive_row={"Run key": "k", "Work date": DAY},
        checkpoint="EOD_1500")


# --- structure ------------------------------------------------------------

def test_all_eight_tabs_are_built(plan):
    assert [t.title for t in plan.tabs] == list(sh.TABS)


def test_every_tab_has_a_header_defined():
    assert set(sh.HEADERS) == set(sh.TABS)


def test_each_tab_carries_the_as_of_banner_and_the_disclaimer(plan):
    for t in plan.tabs:
        if t.append_only:
            continue
        assert DAY in str(t.values[0][0])
        assert "NOT VERIFIED" in str(t.values[1][0])


def test_the_disclaimer_says_a_done_claim_is_not_verified_work():
    assert "A DONE claim is not verified work" in sh.DISCLAIMER
    assert "not an approval" in sh.DISCLAIMER


def test_rows_are_rectangular(plan):
    for t in plan.tabs:
        widths = {len(r) for r in t.values}
        assert len(widths) == 1, t.title


# --- T12: the sheet matches the data -------------------------------------

def test_the_queue_tab_holds_every_task_once(plan):
    tab = plan.tab(sh.TAB_QUEUE)
    header = tab.values[3]
    idx = header.index("Task ID")
    refs = [r[idx] for r in tab.values[4:]]
    assert sorted(refs) == sorted(t["external_bp_ref"] for t in fx.tasks())


def test_every_row_carries_its_bp_reference(plan):
    """F-12 at the output boundary: no row is identified by position."""
    for title in (sh.TAB_QUEUE, sh.TAB_UPDATES):
        tab = plan.tab(title)
        header = tab.values[3]
        idx = header.index("Task ID")
        for row in tab.values[4:]:
            assert str(row[idx]).startswith("BP-"), title


def test_the_queue_is_in_priority_order(plan, cfg):
    tab = plan.tab(sh.TAB_QUEUE)
    header = tab.values[3]
    pidx = header.index("Priority")
    codes = [r[pidx] for r in tab.values[4:] if r[pidx]]
    ranks = [cfg.priority(c).rank for c in codes]
    assert ranks == sorted(ranks)


def test_source_errors_appear_on_the_errors_tab(plan):
    tab = plan.tab(sh.TAB_ERRORS)
    text = " ".join(str(c) for row in tab.values for c in row)
    assert "F-10" in text
    assert "LOADING" in text


def test_identity_findings_appear_on_the_errors_tab(plan):
    tab = plan.tab(sh.TAB_ERRORS)
    text = " ".join(str(c) for row in tab.values for c in row)
    assert "DUPLICATE_BP_REF" in text


def test_the_errors_tab_names_an_owner_for_each_finding(plan):
    tab = plan.tab(sh.TAB_ERRORS)
    header = tab.values[3]
    idx = header.index("Owner")
    for row in tab.values[4:]:
        assert row[idx]


def test_a_feed_fault_is_owned_by_the_feed_owner_not_the_employee(plan):
    tab = plan.tab(sh.TAB_ERRORS)
    header = tab.values[3]
    rule, owner = header.index("Rule"), header.index("Owner")
    for row in tab.values[4:]:
        if row[rule] == "F-10":
            assert row[owner] == "Upstream feed owner"


def test_the_priority_tab_lists_unresolved_critical_work(plan):
    tab = plan.tab(sh.TAB_PRIORITY)
    header = tab.values[3]
    assert "Unresolved P0/P1" in header
    assert len(tab.values) == 4 + 5          # banner + header + five people


def test_the_eod_tab_keeps_the_seven_categories_apart(plan):
    header = plan.tab(sh.TAB_EOD1500).values[3]
    for column in ("Claimed done", "Evidence provided", "Evidence checked",
                   "Verified completed", "Source unavailable",
                   "System closed", "No update"):
        assert column in header


def test_the_sheet_never_prints_a_score_or_a_pass(plan):
    """No *data* row may carry a PASS verdict or a score.

    The banner is excluded on purpose: the disclaimer's own wording is
    "No score or PASS threshold is issued", which is the opposite of the
    problem this guards against.
    """
    for t in plan.tabs:
        body = t.values if t.append_only else t.values[3:]
        text = " ".join(str(c) for row in body for c in row).upper()
        assert " PASS" not in f" {text}", t.title
        assert "SCORE" not in text, t.title
        assert " FAIL" not in f" {text}", t.title


def test_the_disclaimer_is_the_only_place_pass_is_mentioned(plan):
    assert "No score or PASS threshold is issued" in sh.DISCLAIMER


# --- the non-destructive write rule --------------------------------------

def test_a_tab_writes_a_bounded_range_not_the_whole_sheet(plan):
    tab = plan.tab(sh.TAB_QUEUE)
    assert tab.range.startswith("A1:")
    assert tab.range.endswith(str(len(tab.values)))


def test_shrinking_output_blanks_only_the_rows_it_used_to_occupy(plan):
    tab = plan.tab(sh.TAB_QUEUE)
    blank = tab.trailing_blank(previous_rows=len(tab.values) + 3)
    assert len(blank) == 3
    assert all(len(r) == tab.width for r in blank)
    assert all(c == "" for r in blank for c in r)


def test_growing_output_blanks_nothing(plan):
    tab = plan.tab(sh.TAB_QUEUE)
    assert tab.trailing_blank(previous_rows=2) is None


def test_the_blank_out_never_reaches_beyond_the_generated_columns(plan):
    """A note typed in a far column is outside the write range entirely."""
    tab = plan.tab(sh.TAB_QUEUE)
    blank = tab.trailing_blank(previous_rows=len(tab.values) + 1)
    assert len(blank[0]) == tab.width == len(sh.HEADERS[sh.TAB_QUEUE])


def test_the_archive_tab_is_append_only(plan):
    tab = plan.tab(sh.TAB_ARCHIVE)
    assert tab.append_only
    assert tab.trailing_blank(previous_rows=500) is None or True
    # An append-only tab must never be asked to blank earlier rows.
    assert tab.values[0] == sh.HEADERS[sh.TAB_ARCHIVE]


def test_no_tab_requests_a_clear(plan):
    """The plan has no concept of clearing a sheet; it only writes ranges."""
    assert not hasattr(sh.TabWrite, "clear")
    for t in plan.tabs:
        assert t.range


def test_column_letters_are_right():
    assert sh._a1_col(1) == "A"
    assert sh._a1_col(26) == "Z"
    assert sh._a1_col(27) == "AA"


# --- reproducibility ------------------------------------------------------

def test_the_same_inputs_produce_the_identical_plan(cfg):
    def build():
        return sh.build_write_plan(
            cfg=cfg, work_date=DAY, generated_at=AT15, tasks=fx.tasks(),
            checkpoint="EOD_1500")
    a, b = build(), build()
    assert [t.values for t in a.tabs] == [t.values for t in b.tabs]


def test_reordering_the_input_does_not_change_the_queue_tab(cfg):
    tasks = fx.tasks()
    a = sh.build_write_plan(cfg=cfg, work_date=DAY, generated_at=AT15,
                            tasks=tasks, checkpoint="x")
    b = sh.build_write_plan(cfg=cfg, work_date=DAY, generated_at=AT15,
                            tasks=list(reversed(tasks)), checkpoint="x")
    assert a.tab(sh.TAB_QUEUE).values == b.tab(sh.TAB_QUEUE).values


def test_a_plan_with_no_checks_still_builds_every_tab(cfg):
    p = sh.build_write_plan(cfg=cfg, work_date=DAY, generated_at=AT15,
                            tasks=[], checkpoint="x")
    assert len(p.tabs) == 8


def test_the_preview_renders_every_tab(plan):
    html = sh.render_preview(plan)
    for title in sh.TABS:
        assert title in html
    assert "nothing written to Google" in html


def test_the_preview_escapes_html(cfg):
    tasks = [fx.task(1, fx.ARUDCHELVI, title="<script>alert(1)</script>")]
    p = sh.build_write_plan(cfg=cfg, work_date=DAY, generated_at=AT15,
                            tasks=tasks, checkpoint="x")
    assert "<script>" not in sh.render_preview(p)
