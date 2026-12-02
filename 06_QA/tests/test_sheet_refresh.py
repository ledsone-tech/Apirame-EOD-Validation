"""The automatic post-publish refresh: feed build, B4 cache-bust, read-back.

The formula SHAPE here is the live one, read from staff 216's sheet on
2026-12-02 - `=IMPORTDATA(B3&"&r=<14 digits>")`. The keys and the host are
**invented**: a real feed key never enters a fixture, a log or a commit,
because one key is one employee's whole task list.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import mywork_sheet as mw            # noqa: E402
from collector import sheet_refresh as sr           # noqa: E402

KEY = "0" * 32                                      # invented, 32 hex chars
OTHER_KEY = "1" * 32                                # invented
URL = f"https://feed.example.invalid{sr.FEED_PATH}?k={KEY}"
LIVE_SHAPE = '=IMPORTDATA(B3&"&r=20261202133701")'
STAMP = "20261202143000"

HEADER = ("✏️ MY UPDATE,Updated,Ref,Colour,No,What to do,🔗 Details & data,"
          "When,Status,✏️ MY NOTE,🔗 PROOF LINK,TEAM LEADER")
#: Staff 216's own header row, as read live: column A carries his updates
#: and has no caption at all, because IMPORTDATA sits in B4.
HEADER_NOHEAD = HEADER[len("✏️ MY UPDATE"):]


def sheet_csv(refs, *, header=HEADER, note="", proof="", update=""):
    rows = [header]
    for r in refs:
        rows.append(f"{update},14:30 · 02 Dec,{r},YELLOW 🟡 NEEDS TO BE DONE,"
                    f"from the TEAM23_QUEUE bot,Do the thing,link,❗ TODAY,"
                    f"👉 YOUR TURN,{note},{proof},")
    return "\n".join(["pre,,,,,,,,,,,"] * 3 + rows)


def parsed(refs, *, staff_id=216, **kw):
    return mw.parse_csv(sheet_csv(refs, **kw), staff_id=staff_id,
                        employee="Prasath", source_sheet_id="SHEET")


# --- the live sheet's own layout ------------------------------------------

def test_a_sheet_with_no_caption_in_column_a_is_read_not_refused():
    """Staff 216's sheet. Before this, every read of it returned EMPTY."""
    sheet = parsed(["BP-710253"], header=HEADER_NOHEAD, update="DONE")
    assert sheet.read_state == mw.READ_OK
    assert sheet.usable
    assert "BP-710253" in sheet.by_ref()
    task = sheet.by_ref()["BP-710253"]
    assert task.employee_update == mw.A_DONE      # column A still read
    assert any("NOHEAD" in w for w in sheet.warnings)


def test_a_genuinely_different_layout_is_still_refused():
    text = "\n".join(["x,y,z", "Ref,Something,Else", ",BP-1,"])
    sheet = mw.parse_csv(text, staff_id=216, employee="P",
                         source_sheet_id="S")
    assert sheet.read_state in (mw.READ_EMPTY, mw.READ_LAYOUT_CHANGED)
    assert not sheet.usable


# --- the plan: what may be written, and what may not ----------------------

def test_the_live_formula_shape_is_recognised_and_only_the_stamp_changes():
    p = sr.plan_refresh(LIVE_SHAPE, url_cell_value=URL, feed_key=KEY,
                        stamp=STAMP)
    assert p.state == sr.READY
    assert p.cell == "B4"
    assert p.new_formula == f'=IMPORTDATA(B3&"&r={STAMP}")'
    assert "20261202133701" not in p.new_formula
    assert p.old_formula == LIVE_SHAPE


def test_the_same_stamp_twice_writes_nothing():
    p = sr.plan_refresh(LIVE_SHAPE, url_cell_value=URL, feed_key=KEY,
                        stamp="20261202133701")
    assert p.state == sr.ALREADY_FRESH
    assert not p.writes
    assert p.new_formula is None


@pytest.mark.parametrize("formula,why", [
    ("", "empty"),
    ("=IMPORTDATA(B3)", "no cache-busting parameter to change"),
    ('=IMPORTDATA(C9&"&r=1")', "reads its URL from another cell"),
    ('=IMPORTRANGE(B3,"A1:B2")', "not IMPORTDATA"),
    ("some text a person typed", "not a formula"),
])
def test_a_formula_we_do_not_recognise_is_never_rewritten(formula, why):
    p = sr.plan_refresh(formula, url_cell_value=URL, feed_key=KEY,
                        stamp=STAMP)
    assert p.state == sr.REFUSED, why
    assert p.new_formula is None


def test_another_employees_key_in_b3_is_refused():
    other = URL.replace(KEY, OTHER_KEY)
    p = sr.plan_refresh(LIVE_SHAPE, url_cell_value=other, feed_key=KEY,
                        stamp=STAMP)
    assert p.state == sr.REFUSED
    assert "feed key" in p.reason


def test_a_url_that_is_not_the_feed_is_refused():
    p = sr.plan_refresh(LIVE_SHAPE,
                        url_cell_value="https://example.invalid/x",
                        feed_key=KEY, stamp=STAMP)
    assert p.state == sr.REFUSED


# --- the whole attempt ----------------------------------------------------

class Sheet:
    """A sheet that is stale for `after` reads, then fresh."""

    def __init__(self, refs_before, refs_after, after=1, staff_id=216):
        self.refs_before = refs_before
        self.refs_after = refs_after
        self.after = after
        self.staff_id = staff_id
        self.reads = 0
        self.writes = []
        self.formula = LIVE_SHAPE

    def read_formula(self):
        return self.formula, URL

    def write_formula(self, cell, formula):
        self.writes.append((cell, formula))
        self.formula = formula

    def read_sheet(self):
        self.reads += 1
        refs = (self.refs_after if self.reads > self.after
                else self.refs_before)
        return parsed(refs, staff_id=self.staff_id)


def run(sheet, *, bp_ref="BP-710253", staff_id=216, build=None, attempts=4):
    return sr.refresh_and_confirm(
        bp_ref=bp_ref, staff_id=staff_id, feed_key=KEY,
        read_formula=sheet.read_formula, write_formula=sheet.write_formula,
        read_sheet=sheet.read_sheet, build_feed=build, attempts=attempts,
        pause_seconds=0, sleep=lambda _s: None)


def test_delivered_only_when_the_ref_is_read_back_and_only_b4_was_written():
    builds = []
    s = Sheet(["BP-631497"], ["BP-631497", "BP-710253"], after=1)
    out = run(s, build=lambda: builds.append(216) or "1 person boards pushed")
    assert out.state == sr.DELIVERED
    assert out.delivered and out.reads == 2
    assert builds == [216]
    assert [c for c, _f in s.writes] == ["B4"]       # nothing else touched
    assert f"&r={out.plan.stamp}" in s.writes[0][1]


def test_a_sheet_that_stays_stale_is_pending_not_failed():
    s = Sheet(["BP-631497"], ["BP-631497"], after=0)
    out = run(s, attempts=3)
    assert out.state == sr.SHEET_REFRESH_PENDING
    assert not out.delivered
    assert out.reads == 3
    assert "not a failed delivery" in out.reason


def test_the_wrong_employees_sheet_fails_loudly():
    s = Sheet([], ["BP-710253"], after=0, staff_id=301)
    out = run(s)
    assert out.state == sr.DELIVERY_FAILED
    assert "301" in out.reason


def test_a_feed_builder_failure_never_reports_delivered():
    def boom():
        raise RuntimeError("feed builder unavailable")

    s = Sheet([], ["BP-710253"], after=0)
    out = run(s, build=boom)
    assert out.state == sr.DELIVERY_FAILED
    assert s.writes == []                           # nothing was written
    assert s.reads == 0


def test_a_google_write_failure_never_reports_delivered():
    s = Sheet([], ["BP-710253"], after=0)

    def refuse(cell, formula):
        raise RuntimeError("Google API unavailable")

    s.write_formula = refuse
    out = run(s)
    assert out.state == sr.DELIVERY_FAILED
    assert "could not be written" in out.reason


def test_a_transient_read_failure_is_retried_then_delivers():
    s = Sheet(["BP-631497"], ["BP-631497", "BP-710253"], after=0)
    real = s.read_sheet
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("Read timed out")
        return real()

    s.read_sheet = flaky
    out = run(s, attempts=4)
    assert out.state == sr.DELIVERED
    assert any("read 1 failed" in n for n in out.notes)


def test_an_unrecognised_formula_still_reads_back_and_can_deliver():
    """A refused rewrite is not a refused delivery: the scheduled feed job
    may have refreshed the sheet already."""
    s = Sheet([], ["BP-710253"], after=0)
    s.formula = "=IMPORTDATA(B3)"
    out = run(s)
    assert out.state == sr.DELIVERED
    assert s.writes == []
    assert any(sr.REFUSED in n for n in out.notes)


def test_running_twice_is_idempotent_and_only_ever_writes_b4():
    s = Sheet(["BP-710253"], ["BP-710253"], after=0)
    first = run(s)
    second = run(s, attempts=1)
    assert first.state == second.state == sr.DELIVERED
    assert all(c == "B4" for c, _f in s.writes)


def test_employee_columns_are_read_never_written():
    s = Sheet(["BP-710253"], ["BP-710253"], after=0)
    out = run(s)
    assert out.delivered
    assert all(c == "B4" for c, _f in s.writes)
    sheet = parsed(["BP-710253"], update="DONE", note="my note",
                   proof="https://proof.invalid/x")
    task = sheet.by_ref()["BP-710253"]
    assert (task.employee_update_raw, task.note, task.proof_link) == (
        "DONE", "my note", "https://proof.invalid/x")
