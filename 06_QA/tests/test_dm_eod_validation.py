"""Tests for the DM EOD validation runner: classification and the decision.

All fixtures are synthetic - CLAUDE.md forbids committing staff names or
employee content.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import run_dm_eod_validation as rv                      # noqa: E402

SL = timezone(timedelta(hours=5, minutes=30))
WORK_DATE = date(2026, 1, 2)


def task(post_id=1, created_by="PG job CONTENT_DELIVERY v2", priority="TASK",
         created=None, closed=None, due=None, text="Publish ABC12345 on Shopify",
         close_note=None, on_sheet=True):
    created = created or datetime(2026, 1, 1, 9, 0, tzinfo=SL)
    return rv.AssignedTask(post_id=post_id, priority=priority,
                           created_by=created_by, created_at=created,
                           closed_at=closed, due_on=due, text=text,
                           close_note=close_note, on_sheet=on_sheet)


# --------------------------------------------------------------------------
# classification
# --------------------------------------------------------------------------

def test_notice_is_classified_by_created_by_not_by_wording():
    notice = task(created_by="EOD sheet deadline (MD-064)", priority="URGENT",
                  text="EOD not delivered by 15:00 today")
    assert notice.is_notice is True
    assert notice.counts_as_assigned is False


def test_a_task_whose_wording_mentions_eod_is_still_work():
    """Classification must never key on wording: a real task about the EOD
    process would otherwise vanish from the employee's workload."""
    t = task(created_by="Website daily work (WEBSITE_ITEMS_TO_BOARD)",
             text="Fix the EOD banner on the landing page")
    assert t.is_notice is False
    assert t.counts_as_assigned is True


def test_unknown_creator_defaults_to_work():
    t = task(created_by="Some New Job Nobody Registered")
    assert t.is_notice is False
    assert t.counts_as_assigned is True


def test_gate_held_task_is_not_counted_as_assigned():
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    held = task(created=created, closed=created, on_sheet=False,
                close_note="QUALITY_HOLD (MD-094): Q20 staff do not finish")
    assert held.held_by_gate is True
    assert held.counts_as_assigned is False


def test_send_permit_hold_is_also_recognised():
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    held = task(created=created, closed=created, on_sheet=False,
                close_note="QUALITY_HOLD (MD-067): SEND_PERMIT CLOSED")
    assert held.counts_as_assigned is False


def test_instantly_closed_and_never_rendered_is_never_delivered():
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    t = task(created=created, closed=created, on_sheet=False, close_note=None)
    assert t.never_delivered is True
    assert t.counts_as_assigned is False


def test_a_task_that_reached_the_sheet_is_never_never_delivered():
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    t = task(created=created, closed=created, on_sheet=True)
    assert t.never_delivered is False
    assert t.counts_as_assigned is True


def test_open_post_with_no_close_note_counts_as_assigned():
    """The NULL-close_note regression: a genuinely open task must survive
    classification. In SQL `NOT (NULL LIKE ...)` is NULL, which dropped
    every open post from a first run."""
    t = task(closed=None, close_note=None, on_sheet=True)
    assert t.held_by_gate is False
    assert t.never_delivered is False
    assert t.counts_as_assigned is True


def test_null_close_note_does_not_drop_open_posts():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1,
                      identity_state="VERIFIED_FOR_READING")
    v.assigned = [task(post_id=i, close_note=None, closed=None,
                       due=date(2026, 1, 1)) for i in range(1, 10)]
    v.source_states = {"order_management_copy": "OK", "dm_dashboard": "OK"}
    assert len(v.actionable) == 9
    assert v.overdue == 9


def test_overdue_counts_only_past_due_and_still_open():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1)
    v.assigned = [
        task(post_id=1, due=date(2026, 1, 1)),      # overdue
        task(post_id=2, due=WORK_DATE),             # due today, not overdue
        task(post_id=3, due=None),                  # undated, never overdue
    ]
    assert v.overdue == 1


def test_counts_separate_notices_held_and_actionable():
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1)
    v.assigned = (
        [task(post_id=100, created_by="EOD sheet deadline (MD-064)")]
        + [task(post_id=200 + i, created=created, closed=created,
                on_sheet=False, close_note="QUALITY_HOLD (MD-094): x")
           for i in range(66)]
        + [task(post_id=300 + i, due=date(2026, 1, 1)) for i in range(9)]
    )
    assert len(v.notices) == 1
    assert len(v.system_closed) == 66
    assert len(v.actionable) == 9
    assert v.on_sheet == 9
    assert v.not_on_sheet == 0


# --------------------------------------------------------------------------
# identifier matching
# --------------------------------------------------------------------------

def test_sku_tokens_ignore_plain_words():
    assert rv.sku_tokens("Publish ready content on Shopify") == set()
    assert "ABC12345" in rv.sku_tokens("Publish ABC12345 on Shopify")


def test_sku_tokens_keep_compound_skus():
    toks = rv.sku_tokens("Merge pages for PHSF1PWR40WH+LSBS160YE")
    assert "PHSF1PWR40WH+LSBS160YE" in toks


class _Rep:
    """Minimal stand-in for EodReport in match tests."""
    def __init__(self, content, tasks):
        self.content = content
        self.tasks = tasks
        self.task_count = len(tasks)
        self.evidence = []
        self.is_leave = False
        self.totals_agree = True
        self.parse_warnings = []
        self.provenance = "dashboard"


class _T:
    def __init__(self, description):
        self.description = description


def test_match_requires_a_shared_identifier():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1,
                      identity_state="VERIFIED_FOR_READING")
    v.assigned = [task(post_id=1, text="Publish ABC12345 on Shopify")]
    v.report = _Rep("| 1 | Published ABC12345 | 0h 30m | B | Revenue-Support |",
                    [_T("Published ABC12345")])
    v.report_present = True
    assert v.matches == [(1, "ABC12345")]
    assert v.unmatched_assigned == 0


def test_similar_wording_without_an_identifier_is_not_a_match():
    """The expensive failure mode: two descriptions that read alike are not
    evidence of the same task."""
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1,
                      identity_state="VERIFIED_FOR_READING")
    v.assigned = [task(post_id=1, text="Publish ABC12345 on Shopify")]
    v.report = _Rep("| 1 | Published a product on Shopify | 0h 30m | B | x |",
                    [_T("Published a product on Shopify")])
    v.report_present = True
    assert v.matches == []
    assert v.unmatched_assigned == 1
    assert v.unmatched_eod == 1


# --------------------------------------------------------------------------
# verification and evidence
# --------------------------------------------------------------------------

def test_only_satisfactory_with_reachable_proof_is_verified():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1)
    v.reviews = [
        {"verdict": "SATISFACTORY", "proof_present": True, "proof_reachable": True},
        {"verdict": "SATISFACTORY", "proof_present": True, "proof_reachable": False},
        {"verdict": "UNSATISFACTORY", "proof_present": False, "proof_reachable": None},
    ]
    assert v.verified_completed == 1


def test_no_reviews_means_nothing_verified_not_everything_verified():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1)
    v.reviews = []
    assert v.verified_completed == 0


# --------------------------------------------------------------------------
# the decision - never PASS, never a score
# --------------------------------------------------------------------------

def _ok_validation():
    v = rv.Validation(work_date=WORK_DATE, collected_at=datetime.now(SL),
                      member_name="MEMBER_X", staff_id=1,
                      directory_name="MEMBER_X",
                      identity_state="VERIFIED_FOR_READING")
    v.source_states = {"order_management_copy": "OK", "dm_dashboard": "OK"}
    return v


def test_decision_is_never_pass_or_a_score():
    v = _ok_validation()
    v.assigned = [task(post_id=1)]
    v.report = _Rep("| 1 | x | 0h 30m | B | Revenue-Support |", [_T("x")])
    v.report_present = True
    decision, reason = v.decision()
    assert decision in ("REVIEW", "NOT VERIFIED")
    assert "PASS" not in decision
    assert "FAIL" not in decision
    assert not any(ch.isdigit() and "/" in reason for ch in decision)


def test_unavailable_source_gives_not_verified_and_draws_no_conclusion():
    v = _ok_validation()
    v.source_states["dm_dashboard"] = "UNAVAILABLE"
    decision, reason = v.decision()
    assert decision == "NOT VERIFIED"
    assert "dm_dashboard" in reason
    assert "No conclusion about the employee" in reason


def test_held_tasks_are_named_as_excluded_from_the_employees_workload():
    v = _ok_validation()
    created = datetime(2026, 1, 2, 6, 40, tzinfo=SL)
    v.assigned = [task(post_id=1, created=created, closed=created,
                       on_sheet=False, close_note="QUALITY_HOLD (MD-094): x")]
    decision, reason = v.decision()
    assert decision == "REVIEW"
    assert "never delivered" in reason
    assert "excluded from this employee" in reason


def test_no_delivered_assignment_is_stated_explicitly():
    v = _ok_validation()
    v.assigned = []
    _, reason = v.decision()
    assert "no actionable assigned task was delivered" in reason


def test_unconfirmed_identity_appears_in_the_reason():
    v = _ok_validation()
    v.identity_state = "NEEDS_HUMAN_CONFIRMATION"
    _, reason = v.decision()
    assert "identity NEEDS_HUMAN_CONFIRMATION" in reason


# --------------------------------------------------------------------------
# the output row
# --------------------------------------------------------------------------

def test_row_has_exactly_the_23_approved_columns():
    v = _ok_validation()
    v.assigned = [task(post_id=1)]
    assert len(v.row()) == 23


def test_row_reports_evidence_as_not_checked_until_it_is():
    v = _ok_validation()
    assert v.row()[11] == "NOT CHECKED"
    v.evidence_checked = {"checked": "3 of 15 reachable, 12 SOURCE_THROTTLED"}
    assert "SOURCE_THROTTLED" in v.row()[11]


def test_row_never_contains_pass():
    v = _ok_validation()
    v.assigned = [task(post_id=1)]
    assert "PASS" not in " ".join(str(c) for c in v.row())


# --------------------------------------------------------------------------
# D7 - the EOD deadline is configuration, never a literal
# --------------------------------------------------------------------------

def _config_with(tmp_path, *, eod, state="VERIFIED", authority="MD-064"):
    """The real DM config with its EOD block rewritten, in a temp file.

    Copied rather than hand-built so the file still satisfies every
    validation `checkpoints.load` performs; only the values under test move.
    """
    raw = json.loads((ROOT / "config" / "dm_pilot.json")
                     .read_text(encoding="utf-8"))
    raw["eod_checkpoint"] = eod
    block = raw["_checkpoint_verification"]["eod_checkpoint"]
    if state is None:
        block.pop("state", None)
    else:
        block["state"] = state
    if authority is None:
        block.pop("authority", None)
    else:
        block["authority"] = authority
    path = tmp_path / "dm_pilot.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def _point_dm_at(monkeypatch, path):
    import dataclasses

    from collector import team_profile as tp

    stub = dataclasses.replace(tp.DM, config_file=path)
    monkeypatch.setattr(tp, "get_profile",
                        lambda key=None: stub, raising=True)


def test_the_eod_cutoff_label_comes_from_the_config(tmp_path, monkeypatch):
    """Move the approved deadline and the report must move with it.

    This is the test that fails if anyone puts the time back in Python: with
    a literal `15:00 (VERIFIED, MD-064)` in `row()` this assertion reads
    15:00 while the config says 16:30.
    """
    _point_dm_at(monkeypatch, _config_with(tmp_path, eod="16:30",
                                           authority="MD-999"))
    assert rv.eod_cutoff_label() == "16:30 (VERIFIED, MD-999)"


def test_a_config_with_no_authority_is_cited_without_one(tmp_path, monkeypatch):
    _point_dm_at(monkeypatch, _config_with(tmp_path, eod="16:30",
                                           state="PROPOSED", authority=None))
    assert rv.eod_cutoff_label() == "16:30 (PROPOSED)"


def test_an_unstated_verification_state_reads_unverified(tmp_path, monkeypatch):
    """Absent is UNVERIFIED, never assumed verified."""
    _point_dm_at(monkeypatch, _config_with(tmp_path, eod="16:30",
                                           state=None, authority=None))
    assert rv.eod_cutoff_label() == "16:30 (UNVERIFIED)"


def test_the_shipped_config_still_carries_the_verified_15_00_deadline():
    """The approved value itself, so a silent config edit is visible here."""
    assert rv.eod_cutoff_label() == "15:00 (VERIFIED, MD-064)"


def test_the_row_publishes_the_configured_cutoff(tmp_path, monkeypatch):
    """The column itself, not just the helper.

    `eod_cutoff_label` can be correct while `row()` goes on printing its own
    literal, which is exactly how this started. Asserting on the published
    cell is what makes that impossible.
    """
    _point_dm_at(monkeypatch, _config_with(tmp_path, eod="16:30",
                                           authority="MD-999"))
    v = _ok_validation()
    v.assigned = [task(post_id=1)]
    assert v.row()[1] == "16:30 (VERIFIED, MD-999)"


def test_no_eod_deadline_literal_survives_in_the_runner_source():
    """D7 as a source check, not a behaviour check.

    `row()` could read the config and some other line still print its own
    15:00 beside it. Comments and docstrings name the old literal on
    purpose, so only executable lines are scanned.
    """
    src = (ROOT / "automation" / "run_dm_eod_validation.py")
    offenders = []
    in_doc = False
    for n, line in enumerate(src.read_text(encoding="utf-8").splitlines(), 1):
        stripped = line.strip()
        if stripped.count('"""') == 1:
            in_doc = not in_doc
            continue
        if in_doc or stripped.startswith("#"):
            continue
        if re.search(r'"\d{2}:\d{2}', line):
            offenders.append("%d: %s" % (n, stripped))
    assert not offenders, "hard-coded clock time(s): %s" % offenders


def test_the_banner_quotes_the_payloads_own_cutoff():
    """One deadline on the tab, not two that can disagree."""
    import write_dm_eod_row as wr

    note = wr.banner_note("16:30 (PROPOSED)")
    assert "16:30 (PROPOSED)" in note
    assert "15:00" not in note
