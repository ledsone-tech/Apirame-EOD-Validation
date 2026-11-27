"""`Today's Assignments` holds only tasks the employee was actually given.

The rule, in the lead's words
-----------------------------
A row belongs on this tab when the task was **created today AND shown on
that person's sheet**. Anything else was not assigned to them: they never
saw it.

What was getting through
------------------------
Two exclusions were already in place - a `QUALITY_HOLD` close note, and a
post closed in the same INSTANT it was created. Neither catches the third
shape, observed live on 2026-11-27:

    BP-574353  staff 48
      created_at     06:42:01
      closed_at      06:47:01          <- five minutes, not the same instant
      close_note     'REASSIGNED: you told us on 21 Nov ...'   <- not a HOLD
      first_shown_at NULL              <- never rendered to her sheet

It reached the tab reading `CLOSED_BEFORE_DELIVERY`: a row on a tab
called Today's Assignments, for a task the employee was never given.

Why `first_shown_at` and not `sheet_pos`
----------------------------------------
`sheet_pos` is where a task sits on the sheet NOW. A task delivered this
morning and since taken off it was still assigned, and testing the
current position would drop real work. `first_shown_at` records that it
was shown at all, which is the question being asked.

`dm_sources.is_held_or_undelivered` is deliberately unchanged: its other
callers judge an employee's WORKLOAD, where a delivered-then-closed task
still counts.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import dm_sources as ds                 # noqa: E402

NOW = datetime(2026, 11, 27, 6, 42, 1)


def post(**kw):
    base = dict(post_id=1, staff_id=48, created_at=NOW, closed_at=None,
                close_note=None, first_shown_at=None,
                post_class=ds.WORK, text="a task")
    base.update(kw)
    return base


def on_tab(p) -> bool:
    """The exact condition `run_dm_checkpoint` applies to the tab."""
    return (not ds.is_held_or_undelivered(p)
            and p.get("post_class") == ds.WORK
            and p.get("first_shown_at") is not None)


# --------------------------------------------------------------------------
# the defect
# --------------------------------------------------------------------------

def test_the_live_shape_that_got_through_is_now_excluded():
    """BP-574353: closed five minutes later, never shown, not a HOLD."""
    p = post(closed_at=NOW + timedelta(minutes=5),
             close_note="REASSIGNED: you told us on 21 Nov this kind of "
                        "task is not yours",
             first_shown_at=None)
    assert ds.is_held_or_undelivered(p) is False, (
        "fixture must reproduce the gap: the old test passes it")
    assert on_tab(p) is False, "a task never shown is not an assignment"


def test_a_task_that_reached_the_sheet_is_on_the_tab():
    assert on_tab(post(first_shown_at=NOW + timedelta(minutes=9))) is True


def test_a_task_delivered_then_closed_is_still_on_the_tab():
    """Delivered and later closed is real work, not a non-delivery."""
    p = post(first_shown_at=NOW + timedelta(minutes=9),
             closed_at=NOW + timedelta(hours=2),
             close_note="REJECTED BY LEAD (staff 24): Reason OK")
    assert on_tab(p) is True


def test_an_open_task_never_shown_is_not_on_the_tab():
    """Open, no hold, but the employee has still never seen it."""
    assert on_tab(post(closed_at=None, first_shown_at=None)) is False


def test_a_gate_held_task_stays_excluded():
    p = post(closed_at=NOW,
             close_note="QUALITY_HOLD (MD-094): Q20 sources",
             first_shown_at=None)
    assert ds.is_held_or_undelivered(p) is True
    assert on_tab(p) is False


def test_a_gate_held_task_that_was_somehow_shown_stays_excluded():
    """The hold wins: a held task is not an assignment even if rendered."""
    p = post(closed_at=NOW,
             close_note="QUALITY_HOLD (MD-067): Q8 alt text",
             first_shown_at=NOW)
    assert on_tab(p) is False


def test_a_process_notice_is_not_an_assignment():
    p = post(first_shown_at=NOW, post_class=ds.EOD_PROCESS_NOTICE)
    assert on_tab(p) is False


# --------------------------------------------------------------------------
# what must not change
# --------------------------------------------------------------------------

def test_the_workload_predicate_is_unchanged():
    """`is_held_or_undelivered` has three callers and judges WORKLOAD.

    A delivered-then-closed task still counts there, so this file must
    not have tightened it into a delivery test.
    """
    delivered_then_closed = post(first_shown_at=NOW,
                                 closed_at=NOW + timedelta(hours=3),
                                 close_note="done")
    assert ds.is_held_or_undelivered(delivered_then_closed) is False

    same_instant_never_shown = post(closed_at=NOW, first_shown_at=None)
    assert ds.is_held_or_undelivered(same_instant_never_shown) is True
