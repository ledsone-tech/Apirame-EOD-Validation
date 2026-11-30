"""The per-team Task ID high-water store: sequencing, concurrency, isolation.

The defect this closes, measured on the real engine 2026-11-30:

    existing TMP-19-0001, TMP-19-0002  -> plan_id_issue gives 0003  correct
    existing TMP-19-0001               -> plan_id_issue gives 0002  REUSED

`plan_id_issue` takes the next id from the highest on the TAB, so deleting
the highest row makes its number available again. A tab is a view, not an
allocator. These tests pin the store that remembers what the view forgot.

Every test uses a temporary store file. Nothing here touches
`~/.eod_secrets/task_id_highwater.json`, any workbook or any database.
"""

from __future__ import annotations

import json
import threading

import pytest

from collector import task_id_sequence as seq

PREFIX = {"team19": "TMP-19-", "team22": "TMP-22-", "team23": "TMP-23-"}


@pytest.fixture()
def store(tmp_path):
    """A fresh store file, seeded empty, for team19/22/23."""
    return tmp_path / "highwater.json"


def _seed(store, team="team19", *, sheet_max=0, db_max=0):
    return seq.seed(team, sheet_max=sheet_max, db_max=db_max,
                    evidence="unit test", path=store)


def _reserve(store, team="team19", count=1):
    return seq.reserve(team, count, prefix=PREFIX[team],
                       actor="test", path=store)


# ---------------------------------------------------------------------------
# Sequencing
# ---------------------------------------------------------------------------

def test_an_unused_namespace_starts_at_0001(store):
    """Verified against reality first: 0 rows in all three Central Task
    Queues and 0 TMP-19-/22-/23- source_refs in
    staging_ai.person_board_post on 2026-11-30."""
    _seed(store)
    assert _reserve(store).refs == ("TMP-19-0001",)


def test_ids_increment(store):
    _seed(store)
    assert _reserve(store).refs == ("TMP-19-0001",)
    assert _reserve(store).refs == ("TMP-19-0002",)
    assert _reserve(store).refs == ("TMP-19-0003",)


def test_a_batch_is_contiguous_and_advances_once(store):
    _seed(store)
    r = _reserve(store, count=3)
    assert r.refs == ("TMP-19-0001", "TMP-19-0002", "TMP-19-0003")
    assert (r.high_water_before, r.high_water_after) == (0, 3)
    assert _reserve(store).refs == ("TMP-19-0004",)


def test_the_width_is_four_digits_but_does_not_truncate(store):
    """`TMP-19-0001`, and `TMP-19-10000` once the sequence outgrows four.
    A truncated id would collide; a wider one is still usable."""
    _seed(store, sheet_max=9999)
    assert _reserve(store).refs == ("TMP-19-10000",)


# ---------------------------------------------------------------------------
# Never reused - the defect
# ---------------------------------------------------------------------------

def test_deleting_the_highest_id_does_not_free_it(store):
    """THE regression. The sheet would offer 0002 again; the store does
    not, because the mark never goes down."""
    _seed(store)
    first = _reserve(store, count=2).refs
    assert first == ("TMP-19-0001", "TMP-19-0002")
    # The lead deletes the TMP-19-0002 row. The sheet's max is now 0001.
    # The store is not asked about the sheet.
    assert _reserve(store).refs == ("TMP-19-0003",)


def test_a_reserved_id_that_was_never_written_is_still_spent(store):
    """Rollback. A crash between reserving and writing the cell loses the
    id rather than reusing it: the allocation is durable BEFORE the write.
    A gap means that number was handed out once, which is the truth."""
    _seed(store)
    lost = _reserve(store).refs[0]            # pretend the process dies
    assert lost == "TMP-19-0001"
    assert _reserve(store).refs == ("TMP-19-0002",)


def test_the_mark_can_never_be_lowered_by_reseeding(store):
    """Re-seeding from a cleared sheet is the one thing that would
    reissue history, so it is refused."""
    _seed(store)
    _reserve(store, count=5)
    with pytest.raises(seq.TaskIdSequenceError, match="already seeded"):
        _seed(store)
    # ... and even forced, a lower sheet_max cannot pull the mark down.
    seq.seed("team19", sheet_max=0, db_max=0, evidence="forced",
             path=store, force=True)
    assert _reserve(store).refs == ("TMP-19-0006",)


def test_allocation_is_refused_before_seeding(store):
    """A mark that started at zero on an established team would reissue
    every id it already has."""
    with pytest.raises(seq.TaskIdSequenceError, match="not seeded"):
        _reserve(store)
    with pytest.raises(seq.TaskIdSequenceError, match="not seeded"):
        seq.observe("team19", ["TMP-19-0005"], prefix=PREFIX["team19"],
                    path=store)


def test_seeding_takes_the_greater_of_sheet_and_database(store):
    """The database remembers a row the sheet has lost, so a number in
    either place has been used."""
    assert _seed(store, sheet_max=3, db_max=9) == 9
    assert _reserve(store).refs == ("TMP-19-0010",)


# ---------------------------------------------------------------------------
# Manual ids share the sequence
# ---------------------------------------------------------------------------

def test_a_manual_id_advances_the_mark(store):
    """Phase 2.A.8. A lead types TMP-19-0010; the next automatic id must
    be 0011, not 0002 - which would collide when the counter caught up."""
    _seed(store)
    assert seq.observe("team19", ["TMP-19-0010"],
                       prefix=PREFIX["team19"], path=store) == 10
    assert _reserve(store).refs == ("TMP-19-0011",)


def test_observing_is_idempotent_and_never_lowers(store):
    _seed(store, sheet_max=10)
    assert seq.observe("team19", ["TMP-19-0004"],
                       prefix=PREFIX["team19"], path=store) == 10
    assert seq.observe("team19", ["TMP-19-0004"],
                       prefix=PREFIX["team19"], path=store) == 10
    assert _reserve(store).refs == ("TMP-19-0011",)


def test_manual_and_automatic_interleave_as_one_sequence(store):
    """The Phase 2.C worked example, start to finish."""
    _seed(store)
    seq.observe("team19", ["TMP-19-0001"], prefix=PREFIX["team19"],
                path=store)
    assert _reserve(store).refs == ("TMP-19-0002",)
    seq.observe("team19", ["TMP-19-0010"], prefix=PREFIX["team19"],
                path=store)
    assert _reserve(store).refs == ("TMP-19-0011",)


def test_a_malformed_or_empty_ref_moves_nothing(store):
    _seed(store, sheet_max=2)
    assert seq.observe("team19", ["", "  ", "BOT-BP-1", "TMP-19-", "nope"],
                       prefix=PREFIX["team19"], path=store) == 2
    assert _reserve(store).refs == ("TMP-19-0003",)


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------

def test_concurrent_reservations_never_collide(store):
    """Prevent two users or two issuer runs receiving the same ID.

    Eight threads reserving at once. The allocation is under an
    exclusive lock, so the union must be exactly 1..8 with no repeats -
    the failure this catches is two threads both reading N and both
    returning N+1.
    """
    _seed(store)
    got: list[str] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def worker():
        try:
            refs = _reserve(store).refs
        except BaseException as exc:            # noqa: BLE001
            with lock:
                errors.append(exc)
            return
        with lock:
            got.extend(refs)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(got) == 8
    assert len(set(got)) == 8, f"duplicate ids issued: {sorted(got)}"
    assert sorted(got) == [f"TMP-19-{n:04d}" for n in range(1, 9)]


def test_concurrent_batches_stay_contiguous_per_caller(store):
    """Each caller's batch must be its own unbroken run, or two tasks
    created together would get numbers interleaved with another run's."""
    _seed(store)
    batches: list[tuple[str, ...]] = []
    lock = threading.Lock()

    def worker():
        refs = _reserve(store, count=3).refs
        with lock:
            batches.append(refs)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(batches) == 4
    flat = [r for b in batches for r in b]
    assert len(set(flat)) == 12
    for b in batches:
        nums = [int(r.rsplit("-", 1)[1]) for r in b]
        assert nums == list(range(nums[0], nums[0] + 3)), b


def test_a_stale_lock_is_broken_rather_than_wedging_every_run(store,
                                                              monkeypatch):
    """A crashed issuer must not block the queue for ever."""
    _seed(store)
    lockfile = store.with_suffix(store.suffix + ".lock")
    lockfile.write_text("99999\n", encoding="utf-8")
    monkeypatch.setattr(seq, "LOCK_STALE_SECONDS", -1.0)
    assert _reserve(store).refs == ("TMP-19-0001",)


def test_a_live_lock_times_out_without_allocating(store, monkeypatch):
    """When it cannot take the lock it raises instead of guessing, and
    the message says retrying is safe - because nothing was allocated."""
    _seed(store)
    lockfile = store.with_suffix(store.suffix + ".lock")
    lockfile.write_text("1\n", encoding="utf-8")
    monkeypatch.setattr(seq, "LOCK_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(seq, "LOCK_STALE_SECONDS", 10_000.0)
    with pytest.raises(seq.TaskIdSequenceError, match="could not take"):
        _reserve(store)
    lockfile.unlink()
    assert _reserve(store).refs == ("TMP-19-0001",)


# ---------------------------------------------------------------------------
# Cross-team isolation
# ---------------------------------------------------------------------------

def test_another_teams_id_does_not_move_this_teams_mark(store):
    """`TMP-18-0007` on team 19's tab is a FOREIGN_TEAM_REF finding in
    plan_id_issue. It must not raise team 19's sequence either, or one
    team's numbering would be driven by another's mistake."""
    _seed(store)
    assert seq.observe("team19", ["TMP-18-0007", "TMP-22-0009", "TMP-DM-0003"],
                       prefix=PREFIX["team19"], path=store) == 0
    assert _reserve(store).refs == ("TMP-19-0001",)


def test_each_team_has_its_own_independent_sequence(store):
    for team in ("team19", "team22", "team23"):
        _seed(store, team)
    _reserve(store, "team19", count=5)
    _reserve(store, "team22", count=2)
    assert _reserve(store, "team19").refs == ("TMP-19-0006",)
    assert _reserve(store, "team22").refs == ("TMP-22-0003",)
    assert _reserve(store, "team23").refs == ("TMP-23-0001",)


@pytest.mark.parametrize("team", ["team18", "dm", "team20", "", "TEAM19"])
def test_only_the_three_expanded_teams_use_this_store(store, team):
    """Team 18 is absent deliberately: its issuing behaviour is proven in
    production and this change must not alter it."""
    with pytest.raises(seq.TaskIdSequenceError, match="does not use this store"):
        seq.seed(team, sheet_max=0, db_max=0, evidence="x", path=store)


def test_team18_does_not_consult_the_store():
    """The guarantee that Team 18's behaviour is unchanged, as a test."""
    from collector import task_id_namespace as tin
    assert "team18" not in seq.STORE_TEAMS
    assert not tin.namespace("team18", reload=True).uses_sequence_store
    for key in seq.STORE_TEAMS:
        assert tin.namespace(key, reload=True).uses_sequence_store


# ---------------------------------------------------------------------------
# The file on disk
# ---------------------------------------------------------------------------

def test_the_store_records_evidence_for_every_allocation(store):
    """An id handed out with no record is an untracked id (Phase 2.B.8)."""
    _seed(store, sheet_max=4, db_max=7)
    _reserve(store, count=2)
    seq.observe("team19", ["TMP-19-0020"], prefix=PREFIX["team19"],
                path=store)
    rec = json.loads(store.read_text(encoding="utf-8"))["team19"]
    assert rec["high_water"] == 20
    assert rec["seeded_from"] == {"sheet_max": 4, "db_max": 7,
                                  "evidence": "unit test"}
    reasons = [e["reason"] for e in rec["issued"]]
    assert reasons == ["RESERVED", "OBSERVED_MANUAL"]
    assert rec["issued"][0]["refs"] == ["TMP-19-0008", "TMP-19-0009"]


def test_the_store_is_replaced_atomically(store):
    """A truncated store would read as a LOWER mark and reissue ids, so
    the write goes to a temp file and is renamed."""
    _seed(store)
    _reserve(store, count=3)
    assert not list(store.parent.glob("*.tmp")), "a temp file was left behind"
    assert json.loads(store.read_text(encoding="utf-8"))["team19"][
        "high_water"] == 3


def test_no_lock_file_is_left_behind(store):
    _seed(store)
    _reserve(store)
    assert not list(store.parent.glob("*.lock"))
