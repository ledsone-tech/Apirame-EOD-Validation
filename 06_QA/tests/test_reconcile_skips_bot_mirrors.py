"""The 08:30 reconciliation must survive BOT mirror rows on the tab.

The bug, fixed 2026-11-25: `queue_reconcile.source_ref_for` raises
`TaskRefError` on a `BOT-BP-*` reference **by design** - it is the last of
three guards stopping a read-only mirror from being published as a second
real task. Three call sites asked it for a mirror's key anyway:

  * `sync_queue_to_board.QueueReader.rows(pending_only=False)`
  * `queue_reconcile.reconcile`
  * `run_queue_publisher.run_reconcile`'s lookup loop

So every 08:30 pass crashed with an unhandled exception from 2026-11-20,
when the mirror rows were introduced, to 2026-11-25 - 20 passes started, 16
finished, last finish 2026-11-19T12:17:12+05:30. The guard was right; the
call sites were wrong.

These tests pin both halves: the pass no longer crashes, AND every guard
that stops a mirror being published is still in place. The second half
matters more. A "fix" that made `source_ref_for` return a key for a mirror
would also make the crash go away, and would create duplicate tasks for
work employees already have.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT / "automation", ROOT / "04_Build"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from collector import queue_intake as qi            # noqa: E402
from collector import queue_reconcile as qr         # noqa: E402
from collector import task_identity as ti           # noqa: E402

MIRROR = "BOT-BP-474443"
REAL = "TMP-18-0009"


def _row(temp_ref, **kw):
    row = {"temp_ref": temp_ref, "staff_id": 356, "bp_ref": None,
           "sync_status": "PENDING_SYNC", "queue_status": "",
           "assignee_name": "someone", "sheet_row": 13}
    row.update(kw)
    return row


# --------------------------------------------------------------- the crash
def test_reconcile_does_not_raise_on_a_mirror_row():
    """The regression. Before the fix this raised TaskRefError."""
    rows = [_row(MIRROR, bp_ref="BP-474443", sync_status="SYNCED"),
            _row(REAL, bp_ref="BP-479516", sync_status="SYNCED")]
    report = qr.reconcile(rows, posts_by_source_ref={})
    assert report is not None


def test_a_mirror_is_skipped_not_reconciled():
    rows = [_row(MIRROR, bp_ref="BP-474443", sync_status="SYNCED"),
            _row(REAL, bp_ref="BP-479516", sync_status="SYNCED")]
    report = qr.reconcile(rows, posts_by_source_ref={})
    assert [f.temp_ref for f in report.rows] == [REAL]


def test_skipped_mirrors_are_counted_not_silently_dropped():
    """"No mirrors on the tab" must be distinguishable from "ignored"."""
    rows = [_row(MIRROR), _row("BOT-BP-999999"), _row(REAL)]
    report = qr.reconcile(rows, posts_by_source_ref={})
    assert report.mirrors_skipped == ["BOT-BP-474443", "BOT-BP-999999"]


def test_no_mirrors_means_an_empty_list():
    report = qr.reconcile([_row(REAL)], posts_by_source_ref={})
    assert report.mirrors_skipped == []


def test_a_tab_of_nothing_but_mirrors_reconciles_cleanly():
    report = qr.reconcile([_row(MIRROR), _row("BOT-BP-475049")],
                          posts_by_source_ref={})
    assert report.rows == []
    assert len(report.mirrors_skipped) == 2


# ------------------------------------------- the guards, all still in place
def test_guard_3_source_ref_for_still_refuses_a_mirror():
    """The guard the crash came from. It must NOT have been relaxed."""
    with pytest.raises(ti.TaskRefError, match="never be submitted"):
        qr.source_ref_for(MIRROR)


def test_guard_3_still_refuses_whatever_the_case():
    with pytest.raises(ti.TaskRefError):
        qr.source_ref_for("bot-bp-474443")


def test_source_ref_for_still_works_for_a_real_task():
    assert qr.source_ref_for(REAL) == f"TEAM18-QUEUE-{REAL}"


def test_guard_1_identity_still_rejects_a_mirror():
    """`eligible_rows` rejects on identity before anything is submitted."""
    assert ti.is_imported_ref(MIRROR) is True
    assert ti.is_temp_ref(MIRROR) is False
    assert ti.is_temp_ref(REAL) is True


def test_guard_2_intake_still_classifies_a_mirror_as_imported():
    report = qi.review([
        {"row_hint": 13, "cells": {"Task ID": MIRROR,
                                   "BP Ref (Phase 2)": "BP-474443",
                                   "Assigned To": "Abinaya",
                                   "Publisher": "SYSTEM",
                                   "Sync Status": "SYNCED"}}])
    states = {f.temp_ref: f.state for f in report.rows()}
    assert states[MIRROR] == qi.IMPORTED


def test_imported_is_not_treated_as_needing_attention():
    """Otherwise the 08:30 pass would exit 3 every morning for every bot
    task on the board, which is why IMPORTED is deliberately excluded."""
    assert qi.IMPORTED not in getattr(qi, "NEEDS_ATTENTION", ())


# ------------------------------------------------ the eager key in rows()
def test_queue_reader_gives_a_mirror_no_source_ref():
    """`rows(pending_only=False)` reads the whole tab, mirrors included."""
    import sync_queue_to_board as sqb

    src = Path(sqb.__file__).read_text(encoding="utf-8")
    # The call must be guarded. Pinned as text because constructing a real
    # QueueReader needs a live Google client.
    assert "if ti.is_imported_ref(temp_ref)" in src or \
           "None if ti.is_imported_ref(temp_ref)" in src, \
        "rows() must not ask source_ref_for for a mirror's key"
