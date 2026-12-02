"""`deliver_now`: the step between a submitted task and a visible one.

It runs after `sync_one` and may never change what `sync_one` decided. The
tests that matter here are the negative ones: nothing created means nothing
refreshed, and a Google fault never turns a saved task into a lost one.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

import publish_request_worker as w                 # noqa: E402
import sync_queue_to_board as sync                 # noqa: E402
from collector import sheet_refresh as sr          # noqa: E402

from test_sheet_refresh import LIVE_SHAPE, URL, KEY, parsed   # noqa: E402

STAFF = 216
REF = "BP-710253"


class FakeAudit:
    def __init__(self):
        self.events = []

    def write(self, event):
        self.events.append(event)


class FakeSheets:
    """The employee's sheet, with the live B3/B4 shape."""

    def __init__(self, refs=(REF,), staff_id=STAFF, formula=LIVE_SHAPE):
        self.refs = list(refs)
        self.staff_id = staff_id
        self.formula = formula
        self.writes = []
        self.reads = 0

    def read_refresh_cells(self, staff_id):
        assert int(staff_id) == STAFF
        return self.formula, URL

    def write_refresh_cell(self, staff_id, cell, formula):
        self.writes.append((int(staff_id), cell, formula))
        self.formula = formula

    def sheet_for(self, staff_id):
        self.reads += 1
        return parsed(self.refs, staff_id=self.staff_id)


def board(**kw):
    kw.setdefault("feed_keys", {STAFF: KEY})
    return sync.FakeBoard(**kw)


def result(**kw):
    base = dict(temp_ref="TMP-23-0001", staff_id=STAFF, state="SAVED",
                reason="saved", bp_ref=REF)
    base.update(kw)
    return sync.SyncResult(**base)


def deliver(res, sheets, brd, audit=None):
    # The feed key comes from the fake board, so no real key is involved.
    return w.deliver_now(res, board=brd, sheets=sheets,
                         audit=audit or FakeAudit(),
                         request_id="2026-12-02:REQ:TMP-23-0001:1",
                         run_id="test-run", attempts=2, pause_seconds=0,
                         sleep=lambda _s: None)


def test_a_submitted_task_is_feed_built_refreshed_and_read_back():
    s, b = FakeSheets(), board()
    out = deliver(result(), s, b)
    assert out.state == sr.DELIVERED
    assert b.feed_builds == [STAFF]                  # that employee only
    assert [c for _sid, c, _f in s.writes] == ["B4"]
    assert s.reads >= 1


def test_nothing_was_created_so_nothing_is_refreshed():
    """A gate-refused publish: no post, no feed build, no sheet write."""
    s, b = FakeSheets(refs=[]), board()
    out = deliver(result(bp_ref=None, state="FAILED"), s, b)
    assert out is None
    assert b.feed_builds == []
    assert s.writes == [] and s.reads == 0


def test_a_recovered_duplicate_click_delivers_without_a_second_post():
    """The second Publish click. `sync_one` recovered the reference, so
    nothing was inserted; the refresh still runs and is idempotent."""
    s, b = FakeSheets(), board()
    out = deliver(result(recovered=True), s, b)
    assert out.state == sr.DELIVERED
    assert b.submitted == []                         # no new submission
    assert b.feed_builds == [STAFF]


def test_a_v3_employee_gets_both_builds():
    s, b = FakeSheets(), board(v3_ids=(STAFF,))
    out = deliver(result(), s, b)
    assert out.state == sr.DELIVERED
    assert b.feed_version(STAFF) == "v2+v3"
    assert any("v2+v3" in str(n) for n in out.notes)


def test_a_feed_builder_fault_is_reported_not_raised():
    s, b = FakeSheets(), board(feed_broken=True)
    out = deliver(result(), s, b)
    assert out.state == sr.DELIVERY_FAILED
    assert s.writes == []


def test_a_stale_sheet_is_pending_and_the_task_is_still_saved():
    s, b = FakeSheets(refs=["BP-631497"]), board()
    out = deliver(result(), s, b)
    assert out.state == sr.SHEET_REFRESH_PENDING
    assert b.feed_builds == [STAFF]
    assert out.bp_ref == REF


def test_the_attempt_is_audited_with_its_own_event():
    audit = FakeAudit()
    deliver(result(), FakeSheets(), board(), audit)
    kinds = [e.get("event") for e in audit.events]
    assert "post_publish_delivery" in kinds
    ev = next(e for e in audit.events
              if e.get("event") == "post_publish_delivery")
    assert ev["bp_ref"] == REF and ev["staff_id"] == STAFF
    assert ev["state"] == sr.DELIVERED
    assert KEY not in str(ev)            # the feed key is never audited


def test_a_board_without_the_feed_builder_is_skipped_not_crashed():
    class OldBoard:
        pass

    out = deliver(result(), FakeSheets(), OldBoard())
    assert out is None
