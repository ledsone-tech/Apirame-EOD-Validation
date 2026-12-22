"""Row 2 must name the workday the report is about.

On 2026-12-08 the live banner read `workday 2026-12-03` above 68 rows of
2026-12-07 work. A reader cannot tell a stale banner from a current one, so
the wrong date simply reads as the report's date. Row 2 was previously never
written at all; it is now rewritten under the same guard the four approved
header renames use - only where this tool wrote it in the first place.
"""
from __future__ import annotations

from collector import sheets_writer as sw

WORKDAY = "2026-12-07"
SOURCE = "2026-12-07T17:55:02.647647+05:30"
DETAILS = "2026-12-07T17:55:39.337795+05:30"


class BannerApi:
    """Reports row 2 as `cells` says, and records what would be written."""

    def __init__(self, cells=None):
        self.cells = cells or {}
        self.writes: list[tuple[str, list[list]]] = []

    def read_cell(self, tab, row, col):
        return self.cells.get((tab, row, col), "")

    def values_update(self, a1_range, values):
        self.writes.append((a1_range, values))
        return {"updatedRange": a1_range}

    def values_clear(self, a1_range):
        raise AssertionError("fix_banners must never clear anything")


def stale(workday="2026-12-03"):
    return sw.banner_text(workday, source_captured="2026-12-03T12:40:35+05:30")


def generated(tabs, text):
    return {(tab, sw.BANNER_ROW, 1): text for tab in tabs}


# --- the text ------------------------------------------------------------------------------------

def test_the_workday_is_the_reports_own_and_comes_first():
    text = sw.banner_text(WORKDAY, source_captured=SOURCE)
    assert text.startswith("%s | workday %s" % (sw.BANNER_PREFIX, WORKDAY))


def test_the_capture_instants_stay_separate_and_whole():
    """They answer when the board was READ, which is a different question."""
    text = sw.banner_text(WORKDAY, source_captured=SOURCE, details_captured=DETAILS)
    assert "source captured %s" % SOURCE in text
    assert "details captured %s" % DETAILS in text
    assert text.count("workday") == 1


def test_a_capture_instant_we_do_not_have_is_omitted_not_faked():
    text = sw.banner_text(WORKDAY)
    assert "source captured" not in text and "details captured" not in text
    assert "workday %s" % WORKDAY in text


def test_the_standing_eod_fact_is_always_last():
    text = sw.banner_text(WORKDAY, source_captured=SOURCE, note="SOMETHING")
    assert text.endswith(sw.BANNER_EOD_NOTE)
    assert "SOMETHING" in text


def test_the_off_checkpoint_note_rides_in_the_banner():
    """So the one place every reader looks carries the caveat."""
    text = sw.banner_text(WORKDAY, note="BASELINE TAKEN AT 08:34, NOT 11:30")
    assert "BASELINE TAKEN AT 08:34, NOT 11:30" in text


# --- who may be overwritten ----------------------------------------------------------------------

def test_a_stale_generated_banner_is_refreshed_on_every_written_tab():
    tabs = ["Daily Overview", "Activity & EOD"]
    api = BannerApi(generated(tabs, stale()))
    report = sw.fix_banners(api, tabs, sw.banner_text(WORKDAY, source_captured=SOURCE))
    assert [r for r, _v in api.writes] == ["'Daily Overview'!A2", "'Activity & EOD'!A2"]
    assert all("refreshed" in line for line in report)
    assert "was 'workday 2026-12-03'" in report[0]


def test_a_banner_somebody_wrote_is_SKIPPED_not_overwritten():
    """The Task Evidence Details tab documents its own endpoint in row 2."""
    api = BannerApi({("Task Evidence Details", 2, 1):
                     "Source: GET /api/v1/lod/tasks/{id} - the endpoint"})
    report = sw.fix_banners(api, ["Task Evidence Details"],
                            sw.banner_text(WORKDAY))
    assert api.writes == []
    assert "SKIPPED" in report[0] and "not a generated banner" in report[0]


def test_the_live_work_date_FORMULA_on_activity_and_eod_is_preserved():
    """The real cell, read from the sheet on 2026-12-08. Somebody replaced the
    generated banner there with
        ="WORK DATE"&CHAR(10)&IFERROR(UPPER(TEXT(MAX(ARRAYFORMULA(...A5:A...)))))
    which already derives the work date from the data rows. Writing text over
    it would delete a working formula to achieve what it already does."""
    api = BannerApi({("Activity & EOD", 2, 1): "WORK DATE\n07 DEC 2026"})
    report = sw.fix_banners(api, ["Activity & EOD"],
                            sw.banner_text(WORKDAY, source_captured=SOURCE))
    assert api.writes == []
    assert "SKIPPED" in report[0]


def test_an_empty_row_two_is_left_alone():
    """Nothing is written where this tool never wrote: it may be a design choice."""
    api = BannerApi()
    report = sw.fix_banners(api, ["Daily Overview"], sw.banner_text(WORKDAY))
    assert api.writes == [] and "SKIPPED" in report[0]


def test_a_banner_that_is_already_current_is_not_rewritten():
    text = sw.banner_text(WORKDAY, source_captured=SOURCE)
    api = BannerApi(generated(["Daily Overview"], text))
    report = sw.fix_banners(api, ["Daily Overview"], text)
    assert api.writes == []
    assert "already current" in report[0]


def test_only_the_tabs_this_writer_may_address_are_touched():
    api = BannerApi(generated(["READ ME FIRST"], stale()))
    report = sw.fix_banners(api, ["READ ME FIRST"], sw.banner_text(WORKDAY))
    assert api.writes == []
    assert "not a tab this writer may address" in report[0]


def test_the_banner_write_is_one_cell_and_never_a_block():
    """A2 only: row 2 is merged, and a block write would reach rows 3 and 4."""
    api = BannerApi(generated(["Daily Overview"], stale()))
    sw.fix_banners(api, ["Daily Overview"], sw.banner_text(WORKDAY))
    (a1_range, values), = api.writes
    assert sw.single_cell(a1_range) == (sw.BANNER_ROW, 1)
    assert len(values) == 1 and len(values[0]) == 1


def test_a_tab_name_with_an_ampersand_is_quoted():
    api = BannerApi(generated(["Activity & EOD"], stale()))
    sw.fix_banners(api, ["Activity & EOD"], sw.banner_text(WORKDAY))
    assert api.writes[0][0] == "'Activity & EOD'!A2"


def test_rows_one_three_and_four_are_still_never_written_here():
    api = BannerApi(generated(["Daily Overview"], stale()))
    sw.fix_banners(api, ["Daily Overview"], sw.banner_text(WORKDAY))
    rows = {sw.single_cell(r)[0] for r, _v in api.writes}
    assert rows == {2}
