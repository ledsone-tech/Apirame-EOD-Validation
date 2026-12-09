"""The durable cache: does it actually stop the repeated source reads?

The claim being tested is quantitative, so the central tests count reads
rather than assert that a function was called. A cache that is merely
"configured" and still reads the source every time is the failure mode this
exists to prevent, and it is invisible to a test that only checks wiring.
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import cache_store, ph_sheet  # noqa: E402


def _reading(tag="t", read_at=1000.0):
    return ph_sheet.Reading(
        ph_sheet.FRESH, tabs={"EOD Summary": [["h"], [tag]]},
        read_at=read_at, title="book")


class FakeCache:
    """A cache shared between instances, as a real backend would be."""

    def __init__(self):
        self.data = {}
        self.sets = 0

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value, timeout=None):
        self.data[key] = value
        self.sets += 1


class BrokenCache:
    def get(self, *a, **k):
        raise RuntimeError("backend down")

    def set(self, *a, **k):
        raise RuntimeError("backend down")


@pytest.fixture
def store(monkeypatch):
    fake = FakeCache()
    s = cache_store.DjangoCacheStore()
    monkeypatch.setattr(s, "_cache", lambda: fake)
    return s, fake


# --- the payload shape is shared, not reinvented ----------------------------

def test_payload_round_trips_through_the_shared_shape():
    original = _reading("abc")
    back = ph_sheet.from_payload(ph_sheet.to_payload(original))
    assert back.tabs == original.tabs
    assert back.read_at == original.read_at
    assert back.title == original.title


def test_a_stored_reading_comes_back_stale_never_fresh():
    """Storage cannot promote its own copy; cached() judges freshness."""
    back = ph_sheet.from_payload(ph_sheet.to_payload(_reading()))
    assert back.state == ph_sheet.STALE


def test_the_file_store_and_the_django_store_agree(tmp_path, store):
    s, _ = store
    original = _reading("same")
    file_store = ph_sheet.FileStore(tmp_path / "c.json")
    file_store.save(original)
    s.save(original)
    assert file_store.load().tabs == s.load().tabs


# --- the measurement that justifies the module ------------------------------

def test_cold_instances_without_a_shared_store_read_every_time(tmp_path):
    reads = []

    def refresh():
        reads.append(1)
        return _reading()

    for i in range(5):                       # five instances, five disks
        ph_sheet.cached(path=tmp_path / f"instance{i}.json", refresh=refresh)
    assert len(reads) == 5, "this is the behaviour the shared store fixes"


def test_cold_instances_with_a_shared_store_read_once(store):
    s, _ = store
    reads = []
    now = [2000.0]

    def refresh():
        reads.append(1)
        return _reading(read_at=now[0])

    for _ in range(5):                       # five instances, one store
        ph_sheet.cached(store=s, refresh=refresh, now=lambda: now[0])
    assert len(reads) == 1, f"expected one source read, got {len(reads)}"


def test_a_stored_reading_with_no_timestamp_is_never_served_as_fresh(store):
    """A reading that cannot be aged must not be trusted as current.

    Found by this suite: an undated reading went into the store happily and
    was then re-read on every request. That is the right behaviour - there
    is no way to tell whether it is a minute or a week old - but it is worth
    pinning, because the symptom is a cache that silently does nothing.
    """
    s, _ = store
    reads = []

    def refresh():
        reads.append(1)
        return _reading(read_at=None)

    for _ in range(3):
        ph_sheet.cached(store=s, refresh=refresh, now=lambda: 2000.0)
    assert len(reads) == 3


def test_the_shared_store_still_refreshes_once_the_ttl_passes(store):
    s, _ = store
    reads = []

    def refresh():
        reads.append(1)
        return ph_sheet.Reading(ph_sheet.FRESH, tabs={"EOD Summary": [["h"]]},
                                read_at=clock[0], title="book")

    clock = [5000.0]
    ph_sheet.cached(store=s, refresh=refresh, ttl=60, now=lambda: clock[0])
    clock[0] += 3600
    ph_sheet.cached(store=s, refresh=refresh, ttl=60, now=lambda: clock[0])
    assert len(reads) == 2, "a cache that never expires is not a cache"


# --- failure is never fatal -------------------------------------------------

def test_an_unreachable_cache_does_not_break_the_page(monkeypatch):
    s = cache_store.DjangoCacheStore()
    monkeypatch.setattr(s, "_cache", lambda: BrokenCache())
    assert s.load().state == ph_sheet.UNAVAILABLE
    assert s.save(_reading()) is False


def test_an_unreachable_cache_falls_back_to_reading_the_source(monkeypatch):
    s = cache_store.DjangoCacheStore()
    monkeypatch.setattr(s, "_cache", lambda: BrokenCache())
    reads = []

    def refresh():
        reads.append(1)
        return _reading()

    out = ph_sheet.cached(store=s, refresh=refresh)
    assert out.ok and len(reads) == 1


def test_a_failed_read_names_the_cache_not_the_source(monkeypatch):
    s = cache_store.DjangoCacheStore()
    monkeypatch.setattr(s, "_cache", lambda: BrokenCache())
    assert "cache" in s.load().error.lower()


def test_an_unusable_reading_is_never_stored(store):
    s, fake = store
    assert s.save(ph_sheet.Reading(ph_sheet.UNAVAILABLE, error="nope")) is False
    assert fake.sets == 0


def test_malformed_stored_data_is_rejected_not_rendered(store):
    s, fake = store
    fake.data[s.key] = {"tabs": "not a dict"}
    assert s.load().state == ph_sheet.UNAVAILABLE


# --- saying plainly which cache is running ----------------------------------

def test_locmem_is_not_counted_as_a_shared_cache(monkeypatch):
    """Per-process memory looks configured and shares nothing."""
    class Settings:
        configured = True
        CACHES = {"default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

    monkeypatch.setitem(sys.modules, "django.conf",
                        type("m", (), {"settings": Settings})())
    assert cache_store.is_shared_cache_configured() is False


def test_a_real_backend_is_counted_as_shared(monkeypatch):
    class Settings:
        configured = True
        CACHES = {"default": {
            "BACKEND": "django.core.cache.backends.db.DatabaseCache"}}

    monkeypatch.setitem(sys.modules, "django.conf",
                        type("m", (), {"settings": Settings})())
    assert cache_store.is_shared_cache_configured() is True


def test_a_serverless_host_without_a_shared_cache_is_warned_about(monkeypatch):
    monkeypatch.setattr(cache_store, "is_shared_cache_configured",
                        lambda: False)
    monkeypatch.setenv("VERCEL", "1")
    store, reason = cache_store.active_store()
    assert isinstance(store, ph_sheet.FileStore)
    assert "every cold start" in reason and "quota" in reason


def test_a_long_running_host_using_a_file_cache_is_not_warned_about():
    """The in-house host owns its disk: the file store is correct there.

    Warning here would put a note on a production page that nobody should
    act on, and notes nobody should act on teach readers to skip the ones
    they should.
    """
    for marker in cache_store.EPHEMERAL_HOST_MARKERS:
        os.environ.pop(marker, None)
    store, reason = cache_store.active_store()
    assert isinstance(store, ph_sheet.FileStore)
    assert reason == ""


def test_the_ephemeral_markers_are_platform_set_not_ours():
    assert "VERCEL" in cache_store.EPHEMERAL_HOST_MARKERS
    assert not cache_store.is_ephemeral_host() or os.environ.get("VERCEL")


def test_with_a_shared_cache_there_is_nothing_to_warn_about(monkeypatch):
    monkeypatch.setattr(cache_store, "is_shared_cache_configured",
                        lambda: True)
    store, reason = cache_store.active_store()
    assert isinstance(store, cache_store.DjangoCacheStore)
    assert reason == ""


def test_every_store_can_describe_itself(tmp_path, store):
    s, _ = store
    assert "django cache" in s.describe()
    assert "file" in ph_sheet.FileStore(tmp_path / "c.json").describe()
