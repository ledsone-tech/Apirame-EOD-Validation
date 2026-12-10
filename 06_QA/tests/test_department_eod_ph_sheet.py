"""The Sheet reader: read-only, cached, and never an empty page on failure.

No Google here. Every client is a fake, so each failure is driven on purpose
rather than waited for. The three things asserted over and over:

* a write is refused before it is made;
* a failed read never replaces a good cached reading;
* an archive tab already cached is never dropped by a later refresh.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_sheet                                # noqa: E402

DAY = "2026-12-07"
ARCHIVE_A = f"Archive Today's Assignments {DAY}"
ARCHIVE_U = f"Archive Employee Task Updates {DAY}"


# --- fakes ------------------------------------------------------------------

class FakeWorksheet:
    def __init__(self, rows, name):
        self._rows, self.name, self.title = rows, name, name
        self.reads = 0

    def get_all_values(self):
        self.reads += 1
        return self._rows


class FakeBook:
    """Models the batched API, because that is what the reader calls.

    `read_live` asks for the worksheet titles once and then fetches every
    tab in ONE `values_batch_get`, rather than two requests per tab. A
    fake that only offered `worksheet()` would let a per-tab regression
    pass unnoticed, so that method is deliberately NOT provided here.
    """

    def __init__(self, tabs, title="Fake Workbook"):
        self._tabs, self.title = tabs, title
        self.listings = 0          # how many metadata calls were made
        self.batches = 0           # how many batch reads were made

    def worksheets(self):
        self.listings += 1
        return [FakeWorksheet(rows, name)
                for name, rows in self._tabs.items()]

    def values_batch_get(self, ranges):
        self.batches += 1
        out = []
        for rng in ranges:
            name = rng.strip("'").replace("''", "'")
            out.append({"values": self._tabs.get(name, [])})
        return {"valueRanges": out}


class FakeClient:
    def __init__(self, tabs=None, title="Fake Workbook", raises=None):
        self._tabs = tabs if tabs is not None else {
            t: [["h"], ["r"]] for t in ph_sheet.TABS}
        self._title, self._raises = title, raises
        self.opened = []

    def open_by_key(self, key):
        self.opened.append(key)
        if self._raises:
            raise self._raises
        self.book = FakeBook(self._tabs, self._title)
        return self.book


@pytest.fixture
def cache_path(tmp_path):
    return tmp_path / "ph_eod_sheet.json"


# --- the allow-list ---------------------------------------------------------

def test_the_five_approved_tabs_are_approved():
    for tab in ph_sheet.TABS:
        assert ph_sheet.is_approved_tab(tab)


def test_the_approved_tabs_are_the_ones_the_instruction_named():
    """Eight since 2026-12-10. The last three were added on the written
    instruction that the workspace show the full operational data, and
    all five workbooks already carry them with identical headers -
    verified in 07_Evidence/.../tab_schemas.json before being read."""
    assert set(ph_sheet.TABS) == {
        "EOD Dashboard KPIs", "EOD Summary", "15-00 EOD Validation",
        "Today's Assignments", "Employee Task Updates",
        "Central Task Queue", "09-00 Assignment QA", "Escalation History",
        "Publish Requests"}


@pytest.mark.parametrize("name", [
    "Daily Archive Index", "Late Arrival Reconciliation",
    "EOD Summary ", " EOD Summary", "eod summary", "Sheet1", "",
])
def test_a_tab_outside_the_allow_list_is_refused(name):
    assert not ph_sheet.is_approved_tab(name)


@pytest.mark.parametrize("name", [
    "Archive Today's Assignments 2026-12-07",
    "Archive Employee Task Updates 2026-11-30",
])
def test_an_archive_tab_of_a_known_family_is_approved(name):
    assert ph_sheet.is_approved_tab(name)


@pytest.mark.parametrize("name", [
    "Archive Today's Assignments",            # no date at all
    "Archive Today's Assignments notadate",
    "Archive Today's Assignments 26-12-07",   # two-digit year
    "Archive Central Task Queue 2026-12-07",  # not a known family
    "Archive Today's Assignments 2026/12/07",
])
def test_an_archive_name_that_is_not_date_shaped_is_refused(name):
    assert not ph_sheet.is_approved_tab(name)


def test_read_live_refuses_before_it_opens_anything():
    """The refusal must come before the workbook is opened, not after."""
    client = FakeClient()
    reading = ph_sheet.read_live(client=client,
                                 tabs=("Daily Archive Index",))

    assert reading.state == ph_sheet.UNAVAILABLE
    assert "refusing to read" in reading.error
    assert client.opened == []


def test_archive_tabs_for_builds_both_names():
    assert ph_sheet.archive_tabs_for(DAY) == (ARCHIVE_A, ARCHIVE_U)


# --- no write, ever ---------------------------------------------------------

@pytest.mark.parametrize("call", [
    "update", "update_cell", "update_cells", "update_acell", "append_row",
    "append_rows", "insert_row", "delete_rows", "clear", "batch_update",
    "batch_clear", "resize", "format", "merge_cells", "update_title", "sort",
])
def test_every_write_method_is_refused_by_name(call):
    with pytest.raises(ph_sheet.SheetWriteAttempt):
        ph_sheet.assert_no_write(call)


def test_an_unknown_update_prefixed_call_is_still_refused():
    """A gspread version adding `update_something` must not slip through."""
    with pytest.raises(ph_sheet.SheetWriteAttempt):
        ph_sheet.assert_no_write("update_something_new")


def test_reading_is_allowed():
    ph_sheet.assert_no_write("get_all_values")
    ph_sheet.assert_no_write("col_values")


def test_a_real_read_returns_every_requested_tab():
    client = FakeClient()
    reading = ph_sheet.read_live(client=client)

    assert reading.state == ph_sheet.FRESH
    assert set(reading.tabs) == set(ph_sheet.TABS)
    assert client.opened == [ph_sheet.SHEET_ID]


def test_every_tab_costs_two_requests_not_two_per_tab():
    """The quota counts REQUESTS per minute, and six publish workers
    share it - they took 429s at 09:04:32 and 09:06:35 on 2026-12-10.
    This reader went from five tabs to nine, so the cost must not scale
    with the tab count."""
    client = FakeClient()
    reading = ph_sheet.read_live(client=client)

    assert reading.state == ph_sheet.FRESH
    assert len(reading.tabs) == len(ph_sheet.TABS), sorted(reading.tabs)
    assert client.book.listings == 1, "one metadata call, not one per tab"
    assert client.book.batches == 1, "one batch read, not one per tab"


def test_asking_for_more_tabs_still_costs_one_batch():
    client = FakeClient()
    ph_sheet.read_live(client=client, tabs=ph_sheet.TABS)
    assert client.book.batches == 1


def test_a_tab_name_with_an_apostrophe_is_escaped_for_the_range():
    """`Today's Assignments` is a real tab name. An unescaped apostrophe
    ends the quoted range early and Sheets returns the wrong tab."""
    client = FakeClient()
    reading = ph_sheet.read_live(client=client,
                                 tabs=("Today's Assignments",))
    assert reading.state == ph_sheet.FRESH
    assert reading.rows("Today's Assignments")


# --- failure never raises ---------------------------------------------------

def test_a_client_that_explodes_becomes_a_state_not_an_exception():
    client = FakeClient(raises=RuntimeError("APIError: 429 quota exceeded"))
    reading = ph_sheet.read_live(client=client)

    assert reading.state == ph_sheet.UNAVAILABLE
    assert "429" in reading.error
    assert not reading.ok


def test_a_long_error_is_capped():
    client = FakeClient(raises=RuntimeError("x" * 5000))
    reading = ph_sheet.read_live(client=client)
    assert len(reading.error) < 400


def test_an_absent_archive_tab_is_recorded_not_raised():
    """A date the workbook never archived is absent, not an outage."""
    client = FakeClient()
    reading = ph_sheet.read_live(
        client=client, tabs=ph_sheet.TABS + (ARCHIVE_A,))

    assert reading.state == ph_sheet.FRESH
    assert reading.ok
    assert set(reading.tabs) == set(ph_sheet.TABS)
    assert ARCHIVE_A in reading.error


def test_when_no_tab_at_all_exists_the_reading_is_unavailable():
    client = FakeClient(tabs={})
    reading = ph_sheet.read_live(client=client)

    assert reading.state == ph_sheet.UNAVAILABLE
    assert not reading.ok


# --- the cache --------------------------------------------------------------

def test_an_absent_cache_is_unavailable_not_empty(cache_path):
    have = ph_sheet.load_cache(cache_path)
    assert have.state == ph_sheet.UNAVAILABLE
    assert not have.ok
    assert "no cached reading yet" in have.error


def test_a_corrupt_cache_is_unavailable_not_a_crash(cache_path):
    cache_path.write_text("{not json", encoding="utf-8")
    have = ph_sheet.load_cache(cache_path)
    assert have.state == ph_sheet.UNAVAILABLE
    assert "unreadable" in have.error


def test_a_cache_holding_no_tab_is_unavailable(cache_path):
    cache_path.write_text(json.dumps({"read_at": 1, "tabs": {}}),
                          encoding="utf-8")
    assert not ph_sheet.load_cache(cache_path).ok


def test_an_unusable_reading_is_never_saved(cache_path):
    bad = ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="boom")
    assert ph_sheet.save_cache(bad, cache_path) is False
    assert not cache_path.exists()


def test_a_good_reading_round_trips(cache_path):
    good = ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["a"]]},
                            read_at=1000.0, title="Book")
    assert ph_sheet.save_cache(good, cache_path) is True

    back = ph_sheet.load_cache(cache_path)
    assert back.ok
    assert back.tabs == {"EOD Summary": [["a"]]}
    assert back.read_at == 1000.0
    assert back.title == "Book"


# --- cached(): the rule that matters ----------------------------------------

def test_a_fresh_cache_is_served_without_calling_google(cache_path):
    ph_sheet.save_cache(
        ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["a"]]},
                         read_at=1000.0), cache_path)
    calls = []

    def refresh():
        calls.append(1)
        return ph_sheet.Reading(ph_sheet.UNAVAILABLE)

    out = ph_sheet.cached(path=cache_path, ttl=900, refresh=refresh,
                          now=lambda: 1100.0)

    assert out.state == ph_sheet.FRESH
    assert calls == []


def test_an_expired_cache_triggers_a_refresh(cache_path):
    ph_sheet.save_cache(
        ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["old"]]},
                         read_at=1000.0), cache_path)
    new = ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["new"]]},
                           read_at=9000.0)

    out = ph_sheet.cached(path=cache_path, ttl=900, refresh=lambda: new,
                          now=lambda: 9000.0)

    assert out.rows("EOD Summary") == [["new"]]
    assert ph_sheet.load_cache(cache_path).rows("EOD Summary") == [["new"]]


def test_a_failed_refresh_serves_the_last_verified_reading(cache_path):
    """The whole point: a broken read must not become an empty dashboard."""
    ph_sheet.save_cache(
        ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["good"]]},
                         read_at=1000.0, title="Book"), cache_path)

    out = ph_sheet.cached(
        path=cache_path, ttl=900, now=lambda: 9000.0,
        refresh=lambda: ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                         error="429 quota exceeded"))

    assert out.state == ph_sheet.STALE
    assert out.ok
    assert out.rows("EOD Summary") == [["good"]]
    assert "429" in out.error
    assert "last verified reading" in out.error


def test_a_failed_refresh_does_not_overwrite_the_cache(cache_path):
    ph_sheet.save_cache(
        ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["good"]]},
                         read_at=1000.0), cache_path)

    ph_sheet.cached(path=cache_path, ttl=900, now=lambda: 9000.0,
                    refresh=lambda: ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                                     error="boom"))

    assert ph_sheet.load_cache(cache_path).rows("EOD Summary") == [["good"]]


def test_a_failed_refresh_with_no_cache_shows_the_reason(cache_path):
    out = ph_sheet.cached(
        path=cache_path, ttl=900,
        refresh=lambda: ph_sheet.Reading(ph_sheet.UNAVAILABLE,
                                         error="no credential"))

    assert out.state == ph_sheet.UNAVAILABLE
    assert not out.ok
    assert "no credential" in out.error


# --- archives carry forward -------------------------------------------------

def test_archives_survive_a_refresh_that_did_not_ask_for_them(cache_path):
    """A refresh asks for the live tabs only; history must not be dropped."""
    previous = ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1000.0,
        tabs={"EOD Summary": [["old"]], ARCHIVE_A: [["a"]], ARCHIVE_U: [["u"]]})
    ph_sheet.save_cache(previous, cache_path)

    fresh = ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["new"]]},
                             read_at=9000.0)
    out = ph_sheet.cached(path=cache_path, ttl=900, refresh=lambda: fresh,
                          now=lambda: 9000.0)

    assert out.rows("EOD Summary") == [["new"]]      # live tab replaced
    assert out.rows(ARCHIVE_A) == [["a"]]            # history kept
    assert out.rows(ARCHIVE_U) == [["u"]]
    assert set(ph_sheet.load_cache(cache_path).tabs) == {
        "EOD Summary", ARCHIVE_A, ARCHIVE_U}


def test_a_live_tab_is_never_carried_forward():
    """Today's rows change, so a stale copy would be a false reading."""
    previous = ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1.0,
        tabs={t: [["stale"]] for t in ph_sheet.TABS})
    fresh = ph_sheet.Reading(ph_sheet.FRESH, read_at=2.0,
                             tabs={"EOD Summary": [["new"]]})

    out = ph_sheet.carry_archives(fresh, previous)

    assert set(out.tabs) == {"EOD Summary"}


def test_a_fresh_archive_wins_over_a_cached_one():
    previous = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                                tabs={ARCHIVE_A: [["old"]]})
    fresh = ph_sheet.Reading(ph_sheet.FRESH, read_at=2.0,
                             tabs={ARCHIVE_A: [["new"]]})

    assert ph_sheet.carry_archives(fresh, previous).rows(ARCHIVE_A) == [["new"]]


def test_carrying_refuses_a_tab_outside_the_allow_list():
    """A cache tampered with cannot smuggle a tab past the allow-list."""
    previous = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                                tabs={"Central Task Queue": [["secret"]]})
    fresh = ph_sheet.Reading(ph_sheet.FRESH, read_at=2.0,
                             tabs={"EOD Summary": [["new"]]})

    assert set(ph_sheet.carry_archives(fresh, previous).tabs) == {"EOD Summary"}


def test_carrying_leaves_a_failed_reading_alone():
    previous = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                                tabs={ARCHIVE_A: [["a"]]})
    bad = ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="boom")

    assert ph_sheet.carry_archives(bad, previous) is bad


# --- small things that would bite -------------------------------------------

def test_rows_of_an_absent_tab_is_empty_not_a_keyerror():
    assert ph_sheet.Reading(ph_sheet.FRESH, tabs={}).rows("nope") == []


def test_ok_is_false_when_a_state_is_good_but_no_tab_came_back():
    assert not ph_sheet.Reading(ph_sheet.FRESH, tabs={}).ok


def test_age_is_none_when_nothing_was_ever_read():
    assert ph_sheet.Reading(ph_sheet.UNAVAILABLE).age_seconds is None


def test_the_repr_carries_no_row_data():
    """A log line must not leak staff rows."""
    text = repr(ph_sheet.Reading(ph_sheet.FRESH,
                                 tabs={"EOD Summary": [["Utharsika", "136"]]}))
    assert "Utharsika" not in text
    assert "136" not in text
    assert "EOD Summary" in text


def test_the_sheet_id_is_the_approved_one():
    assert ph_sheet.SHEET_ID == "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"


def test_the_ttl_floor_is_enforced(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_CACHE_TTL", "5")
    assert ph_sheet.ttl_seconds() == 60


def test_a_nonsense_ttl_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_CACHE_TTL", "soon")
    assert ph_sheet.ttl_seconds() == ph_sheet.DEFAULT_TTL_SECONDS


def test_the_cache_lives_outside_the_repository():
    assert "eod-dev" not in str(ph_sheet.DEFAULT_CACHE_DIR)
    assert str(ph_sheet.DEFAULT_CACHE_DIR).startswith(str(Path.home()))


# --- which source answers ---------------------------------------------------

def test_live_is_the_default(monkeypatch):
    monkeypatch.delenv("DEPARTMENT_EOD_SOURCE", raising=False)
    assert ph_sheet.source_mode() == ph_sheet.LIVE
    assert ph_sheet.active_reader() is ph_sheet.read_live


def test_synthetic_is_opt_in(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "synthetic")
    assert ph_sheet.source_mode() == ph_sheet.SYNTHETIC
    assert ph_sheet.active_reader() is not ph_sheet.read_live


@pytest.mark.parametrize("raw", ["typo", "LIVE_", "prod", "0", "synthetic"])
def test_an_unrecognised_mode_discloses_nothing(monkeypatch, raw):
    """If the intent is unclear, the safe reading is the one with no real data."""
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", raw)
    assert ph_sheet.source_mode() == ph_sheet.SYNTHETIC


def test_an_empty_value_behaves_as_unset(monkeypatch):
    """Many shells cannot tell an empty variable from an absent one, and
    absent must stay live or every existing deployment changes behaviour on
    upgrade. Opting out of real data is an explicit act, not an empty one."""
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "")
    assert ph_sheet.source_mode() == ph_sheet.LIVE


def test_live_is_case_insensitive(monkeypatch):
    monkeypatch.setenv("DEPARTMENT_EOD_SOURCE", "  LIVE ")
    assert ph_sheet.source_mode() == ph_sheet.LIVE


# --- rehydration, without a quota loop --------------------------------------

def test_a_requested_archive_missing_from_the_cache_forces_a_read(cache_path):
    ph_sheet.save_cache(ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1000.0,
        tabs={t: [["x"]] for t in ph_sheet.TABS}), cache_path)
    calls = []

    def refresh():
        calls.append(1)
        return ph_sheet.Reading(
            ph_sheet.FRESH, read_at=1001.0,
            tabs={**{t: [["x"]] for t in ph_sheet.TABS},
                  ARCHIVE_A: [["archived"]]})

    out = ph_sheet.cached(path=cache_path, ttl=900, refresh=refresh,
                          now=lambda: 1001.0, extra_tabs=(ARCHIVE_A,))

    assert calls == [1]
    assert out.rows(ARCHIVE_A) == [["archived"]]


def test_a_cold_cache_rehydrates(cache_path):
    """A restart wipes the disk on Render Free; this is the normal path."""
    fresh = ph_sheet.Reading(ph_sheet.FRESH, read_at=1.0,
                             tabs={t: [["x"]] for t in ph_sheet.TABS})
    out = ph_sheet.cached(path=cache_path, ttl=900, refresh=lambda: fresh)

    assert out.ok
    assert ph_sheet.load_cache(cache_path).ok


def test_an_absent_tab_is_asked_for_once_not_every_view(cache_path):
    """Re-reading to rediscover an absent tab is how a cache becomes a 429."""
    calls = []

    def refresh():
        calls.append(1)
        return ph_sheet.Reading(
            ph_sheet.FRESH, read_at=1000.0,
            tabs={t: [["x"]] for t in ph_sheet.TABS},
            absent=(ARCHIVE_A,))

    for _ in range(5):
        out = ph_sheet.cached(path=cache_path, ttl=900, refresh=refresh,
                              now=lambda: 1000.0, extra_tabs=(ARCHIVE_A,))

    assert calls == [1]
    assert ARCHIVE_A in out.absent


def test_the_absent_list_survives_the_cache(cache_path):
    ph_sheet.save_cache(ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1.0, tabs={"EOD Summary": [["a"]]},
        absent=(ARCHIVE_A,)), cache_path)

    assert ph_sheet.load_cache(cache_path).absent == (ARCHIVE_A,)


def test_a_cached_tab_is_served_without_a_read(cache_path):
    ph_sheet.save_cache(ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1000.0,
        tabs={**{t: [["x"]] for t in ph_sheet.TABS},
              ARCHIVE_A: [["a"]]}), cache_path)
    calls = []

    ph_sheet.cached(path=cache_path, ttl=900, now=lambda: 1100.0,
                    extra_tabs=(ARCHIVE_A,),
                    refresh=lambda: calls.append(1) or ph_sheet.Reading(
                        ph_sheet.UNAVAILABLE))

    assert calls == []


def test_an_unapproved_extra_tab_is_ignored(cache_path):
    ph_sheet.save_cache(ph_sheet.Reading(
        ph_sheet.FRESH, read_at=1000.0,
        tabs={t: [["x"]] for t in ph_sheet.TABS}), cache_path)
    calls = []

    ph_sheet.cached(path=cache_path, ttl=900, now=lambda: 1100.0,
                    extra_tabs=("Central Task Queue",),
                    refresh=lambda: calls.append(1) or ph_sheet.Reading(
                        ph_sheet.UNAVAILABLE))

    assert calls == []
