"""The 429 defence, tested offline: no network, no credential, no real waiting.

Every test here is a regression test for 2026-12-07 17:55:42, when the evening
publish was refused by Google's per-user read quota on its FIRST read and the
whole report was lost. `sleep`, `rand`, `now` and `pid_alive` are injected, so
the retry ladder and the shared ledger are exercised in microseconds.
"""
from __future__ import annotations

import json

import pytest

from collector import sheets_quota as sq


# --- fakes that look like the two clients Google's libraries raise ---------------------------

class FakeResponse:
    def __init__(self, status, headers=None):
        self.status_code = status
        self.headers = headers or {}


class GspreadLikeError(Exception):
    """gspread.exceptions.APIError carries a requests.Response."""

    def __init__(self, status, headers=None, text="APIError"):
        self.response = FakeResponse(status, headers)
        super().__init__("[%d]: %s" % (status, text))


class ApiClientLikeError(Exception):
    """googleapiclient.errors.HttpError carries an httplib2 response."""

    def __init__(self, status, headers=None, text="HttpError"):
        self.resp = type("R", (), {"status": status, "headers": headers or {}})()
        super().__init__("<HttpError %d: %s>" % (status, text))


class Clock:
    """A clock that only moves when something sleeps."""

    def __init__(self, start=1000.0):
        self.t = start
        self.slept: list[float] = []

    def now(self):
        return self.t

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.t += seconds


# --- recognising the refusal ------------------------------------------------------------------

def test_a_429_is_a_quota_refusal_whichever_client_raised_it():
    assert sq.is_quota_error(GspreadLikeError(429))
    assert sq.is_quota_error(ApiClientLikeError(429))


def test_the_real_incident_text_is_recognised():
    """The exact message from the 2026-12-07 log."""
    exc = GspreadLikeError(429, text=(
        "Quota exceeded for quota metric 'Read requests' and limit "
        "'Read requests per minute per user' of service 'sheets.googleapis.com'"))
    assert sq.is_quota_error(exc)


def test_a_403_about_a_rate_limit_is_a_quota_refusal():
    assert sq.is_quota_error(GspreadLikeError(403, text="User rate limit exceeded"))


def test_a_403_about_permission_is_NOT_retried():
    """Waiting never earns access to a spreadsheet. It must surface at once."""
    assert not sq.is_quota_error(
        GspreadLikeError(403, text="The caller does not have permission"))


def test_other_failures_are_not_quota_refusals():
    for exc in (GspreadLikeError(500), GspreadLikeError(404),
                ValueError("not an HTTP error at all")):
        assert not sq.is_quota_error(exc)


def test_retry_after_is_read_when_google_sends_one():
    assert sq.retry_after_seconds(
        GspreadLikeError(429, {"Retry-After": "30"})) == 30.0
    assert sq.retry_after_seconds(
        ApiClientLikeError(429, {"retry-after": "7.5"})) == 7.5


def test_a_retry_after_we_cannot_parse_falls_back_to_our_own_ladder():
    """The HTTP-date form is legal; guessing at it would be worse than backoff."""
    assert sq.retry_after_seconds(
        GspreadLikeError(429, {"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"})) is None
    assert sq.retry_after_seconds(GspreadLikeError(429)) is None


# --- the ladder, pure -------------------------------------------------------------------------

def test_there_is_one_wait_fewer_than_there_are_attempts():
    """The last refusal is not followed by a pointless sleep."""
    assert len(sq.backoff_delays(6, rand=lambda: 0.5)) == 5
    assert sq.backoff_delays(1, rand=lambda: 0.5) == []


def test_the_waits_double_and_then_stop_doubling():
    got = sq.backoff_delays(8, base=2.0, cap=16.0, jitter=0.0, rand=lambda: 0.5)
    assert got == [2.0, 4.0, 8.0, 16.0, 16.0, 16.0, 16.0]


def test_jitter_keeps_every_wait_inside_its_band():
    """Several processes share one bucket; identical backoff re-collides."""
    low = sq.backoff_delays(5, base=2.0, jitter=0.25, rand=lambda: 0.0)
    high = sq.backoff_delays(5, base=2.0, jitter=0.25, rand=lambda: 1.0)
    for n, (lo, hi) in enumerate(zip(low, high)):
        plain = min(sq.MAX_DELAY, 2.0 * 2 ** n)
        assert lo == pytest.approx(plain * 0.75)
        assert hi == pytest.approx(plain * 1.25)


def test_the_default_ladder_outlasts_the_twenty_second_poll_that_competes_with_it():
    """Six attempts must span more than one worker poll cycle, or waiting is theatre."""
    assert sum(sq.backoff_delays(rand=lambda: 0.5)) > 20


# --- the retry wrapper ------------------------------------------------------------------------

def test_a_call_that_works_is_made_once_and_nothing_sleeps():
    clock = Clock()
    calls = []
    got = sq.call(lambda: calls.append(1) or "ok", sleep=clock.sleep)
    assert got == "ok" and len(calls) == 1 and clock.slept == []


def test_a_429_is_retried_and_the_run_survives_it():
    """This is the whole point: a neighbour's burst delays us, it does not kill us."""
    clock = Clock()
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise GspreadLikeError(429)
        return "published"

    assert sq.call(flaky, sleep=clock.sleep, rand=lambda: 0.5) == "published"
    assert len(attempts) == 3
    assert len(clock.slept) == 2


def test_googles_own_retry_after_wins_over_our_guess():
    clock = Clock()
    seen = []

    def once():
        seen.append(1)
        if len(seen) == 1:
            raise GspreadLikeError(429, {"Retry-After": "40"})
        return "ok"

    sq.call(once, sleep=clock.sleep, rand=lambda: 0.5)
    assert clock.slept == [40.0]


def test_a_shorter_retry_after_does_not_shorten_our_backoff():
    """Honouring the header must not let us hammer harder than our own ladder."""
    clock = Clock()
    seen = []

    def once():
        seen.append(1)
        if len(seen) == 1:
            raise GspreadLikeError(429, {"Retry-After": "0"})
        return "ok"

    sq.call(once, sleep=clock.sleep, rand=lambda: 0.5, attempts=4)
    assert clock.slept and clock.slept[0] >= 1.5


def test_retries_are_BOUNDED_and_the_failure_says_nothing_was_written():
    clock = Clock()
    tries = []

    def always():
        tries.append(1)
        raise GspreadLikeError(429)

    with pytest.raises(sq.QuotaExhausted) as caught:
        sq.call(always, what="the first read", attempts=4,
                sleep=clock.sleep, rand=lambda: 0.5)
    assert len(tries) == 4                       # bounded, not forever
    assert len(clock.slept) == 3
    assert caught.value.attempts == 4
    assert caught.value.waited == pytest.approx(sum(clock.slept))
    assert "NOT written" in str(caught.value)
    assert "per USER" in str(caught.value)       # names the real cause
    assert isinstance(caught.value.cause, GspreadLikeError)


def test_anything_that_is_not_a_quota_refusal_is_raised_immediately():
    clock = Clock()
    tries = []

    def broken():
        tries.append(1)
        raise GspreadLikeError(403, text="The caller does not have permission")

    with pytest.raises(GspreadLikeError):
        sq.call(broken, sleep=clock.sleep)
    assert len(tries) == 1 and clock.slept == []


def test_the_wait_is_logged_so_an_operator_can_see_why_a_run_took_a_minute():
    clock, lines = Clock(), []
    seen = []

    def once():
        seen.append(1)
        if len(seen) == 1:
            raise GspreadLikeError(429, {"Retry-After": "12"})
        return "ok"

    sq.call(once, what="a batched read", sleep=clock.sleep, rand=lambda: 0.5,
            log=lines.append)
    assert any("a batched read" in line and "Retry-After" in line for line in lines)


# --- the ledger shared by one identity --------------------------------------------------------

def budget(tmp_path, clock, **kw):
    return sq.ReadBudget(tmp_path / "ledger.json", now=clock.now, **kw)


def test_reads_under_the_budget_never_wait(tmp_path):
    clock = Clock()
    ledger = budget(tmp_path, clock, limit=5)
    for _ in range(5):
        assert ledger.take(sleep=clock.sleep) == 0.0
    assert json.loads((tmp_path / "ledger.json").read_text())["reads"]


def test_the_sixth_read_in_a_full_window_waits_for_the_oldest_to_fall_out(tmp_path):
    clock = Clock()
    ledger = budget(tmp_path, clock, limit=3, window=60.0)
    for _ in range(3):
        ledger.take(sleep=clock.sleep)
    waited = ledger.take(sleep=clock.sleep)
    assert waited == pytest.approx(60.0)


def test_a_hold_is_bounded_so_an_unattended_job_cannot_stall_forever(tmp_path):
    clock = Clock()
    ledger = budget(tmp_path, clock, limit=1, window=600.0, max_wait=5.0)
    ledger.take(sleep=clock.sleep)
    assert ledger.take(sleep=clock.sleep) == pytest.approx(5.0)


def test_two_processes_see_each_others_reads_through_the_file(tmp_path):
    """The point of a file ledger: separate runs of this job take turns."""
    clock = Clock()
    first = budget(tmp_path, clock, limit=2)
    second = budget(tmp_path, clock, limit=2)
    first.take(sleep=clock.sleep)
    first.take(sleep=clock.sleep)
    assert second.take(sleep=clock.sleep) > 0


def test_an_unreadable_ledger_fails_OPEN(tmp_path):
    """Bookkeeping must never be the reason a publish does not happen."""
    path = tmp_path / "ledger.json"
    path.write_text("{ this is not json", encoding="utf-8")
    clock = Clock()
    ledger = sq.ReadBudget(path, now=clock.now, limit=2)
    assert ledger.take(sleep=clock.sleep) == 0.0


def test_the_ledger_lives_outside_the_repository(tmp_path, monkeypatch):
    monkeypatch.setenv("EBAY_EOD_STATE_DIR", str(tmp_path))
    assert sq.default_ledger().parent == tmp_path
    assert "ebay_eod_validation" not in str(sq.default_ledger())


def test_this_project_reserves_only_part_of_the_shared_sixty():
    """A self-restraint, not an allocation: other jobs keep what they had."""
    assert sq.SELF_READ_BUDGET < sq.READS_PER_MINUTE
    assert sq.READS_PER_MINUTE == 60


# --- one publish at a time --------------------------------------------------------------------

def test_a_second_run_is_refused_while_the_first_holds_the_lock(tmp_path):
    clock = Clock()
    path = tmp_path / "publish.lock.json"
    with sq.RunLock(path, now=clock.now, pid=111, pid_alive=lambda p: True):
        with pytest.raises(sq.RunBusy, match="already running"):
            sq.RunLock(path, now=clock.now, pid=222,
                       pid_alive=lambda p: True).acquire()


def test_the_lock_is_released_when_the_run_ends(tmp_path):
    clock = Clock()
    path = tmp_path / "publish.lock.json"
    with sq.RunLock(path, now=clock.now, pid=111):
        assert path.is_file()
    assert not path.is_file()
    sq.RunLock(path, now=clock.now, pid=222).acquire().release()   # free again


def test_the_lock_is_released_even_when_the_run_fails(tmp_path):
    clock = Clock()
    path = tmp_path / "publish.lock.json"
    with pytest.raises(RuntimeError):
        with sq.RunLock(path, now=clock.now, pid=111):
            raise RuntimeError("the publish refused a row")
    assert not path.is_file()


def test_a_lock_whose_process_is_gone_is_taken_over(tmp_path):
    """A crashed run must not block tomorrow's."""
    clock = Clock()
    path = tmp_path / "publish.lock.json"
    sq.RunLock(path, now=clock.now, pid=111).acquire()
    lines = []
    taken = sq.RunLock(path, now=clock.now, pid=222,
                       pid_alive=lambda p: False, log=lines.append).acquire()
    assert taken.taken_over
    assert any("abandoned" in line for line in lines)


def test_a_lock_older_than_the_stale_window_is_taken_over(tmp_path):
    clock = Clock()
    path = tmp_path / "publish.lock.json"
    sq.RunLock(path, now=clock.now, pid=111).acquire()
    clock.t += sq.STALE_LOCK_SECONDS + 1
    assert sq.RunLock(path, now=clock.now, pid=222,
                      pid_alive=lambda p: True).acquire().taken_over


def test_a_corrupt_lock_file_does_not_block_a_run(tmp_path):
    path = tmp_path / "publish.lock.json"
    path.write_text("not json", encoding="utf-8")
    clock = Clock()
    sq.RunLock(path, now=clock.now, pid=222).acquire()        # no raise
    assert json.loads(path.read_text())["pid"] == 222


def test_the_lock_lives_outside_the_repository(tmp_path, monkeypatch):
    monkeypatch.setenv("EBAY_EOD_STATE_DIR", str(tmp_path))
    assert sq.default_lock("publish").parent == tmp_path
