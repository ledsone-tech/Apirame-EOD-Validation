"""A confirmed spelling may find a person; it may never invent one.

TMP-22-0001 is the case. Team 22's `Assigned To` dropdown offers
`Illakiya`; the staff directory and the team's roster both say
`Ilakkiya` (staff_id 198). The lead picked a valid dropdown value, the
name matched nothing, and the publish pass refused the row with no
staff_id to deliver to.

The dangerous fix would have been to match the two spellings - they are
one edit apart, and `ph_holder_staff_map` even links them, by
`match_basis 'NAME_NEAR (Illakiya/Ilakkiya)'` with `confirmed_at` NULL.
An unconfirmed near-match is not a basis for a write, and this project
has already delivered one person's work to another that way.

So an alias records a HUMAN's confirmation that one spelling denotes one
staff_id (account owner, 2026-12-01), and these tests pin the two things
it must never be able to do.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

AUTOMATION = Path(__file__).resolve().parents[2] / "automation"
if str(AUTOMATION) not in sys.path:
    sys.path.insert(0, str(AUTOMATION))

import sync_queue_to_board as sync                   # noqa: E402

ROSTER = {198: "Ilakkiya", 110: "Jubista", 33: "Mothajini"}


def reader(aliases):
    """A reader with its two caches primed and no sheet behind it.

    The merge is what is under test, so the file reads either side of it
    are stubbed exactly as the existing cross-team tests stub
    `_roster_cache`.
    """
    r = object.__new__(sync.GoogleQueueReader)
    r._roster_cache = dict(ROSTER)
    r._alias_cache = dict(aliases)
    return r


def test_without_an_alias_the_queue_spelling_finds_nobody():
    """The behaviour being fixed, pinned so it cannot be called a
    regression later."""
    assert reader({})._assignee_index().get("Illakiya") is None


def test_a_confirmed_alias_resolves_to_the_rosters_staff_id():
    index = reader({198: ["Illakiya"]})._assignee_index()
    assert index["Illakiya"] == 198
    #: and the canonical spelling still works
    assert index["Ilakkiya"] == 198


def test_an_alias_cannot_introduce_a_person_the_roster_lacks():
    """THE constraint. Configuration may say how a KNOWN person is
    spelled; it may never add one. If this ever resolves, a sheet could
    deliver work to somebody who is not on the team."""
    index = reader({999: ["Somebody"]})._assignee_index()
    assert "Somebody" not in index
    assert 999 not in index.values()


def test_an_alias_cannot_shadow_a_real_roster_name():
    """An alias only ever ADDS a way to find someone. Letting it
    override would silently redirect one person's tasks to another."""
    index = reader({110: ["Ilakkiya"]})._assignee_index()
    assert index["Ilakkiya"] == 198, "an alias stole a canonical name"


def test_each_alias_resolves_only_its_own_person():
    index = reader({198: ["Illakiya"], 33: ["Mothajiny"]})._assignee_index()
    assert index["Illakiya"] == 198
    assert index["Mothajiny"] == 33


def test_blank_and_malformed_alias_entries_are_ignored():
    for bad in ({198: []}, {198: ["", "   "]}, {198: None}):
        index = reader(bad)._assignee_index()
        assert index.get("Illakiya") is None, bad
        #: and the roster itself is untouched
        assert index["Ilakkiya"] == 198


def test_no_aliases_at_all_is_the_old_behaviour():
    assert reader({})._assignee_index() == {
        name: sid for sid, name in ROSTER.items()}


@pytest.mark.parametrize("team", ["team19", "team22", "team23"])
def test_reading_the_real_sources_file_never_adds_an_unknown_id(team):
    """Whatever the operator has recorded on this PC, an alias that
    names a staff_id outside the roster must drop out. Runs against the
    real file when it exists, and asserts nothing about its contents."""
    from collector import team_profile as tp
    r = object.__new__(sync.GoogleQueueReader)
    r.team_key = team
    r._alias_cache = None
    try:
        aliases = r._queue_name_aliases()
    except Exception as exc:                          # noqa: BLE001
        pytest.skip(f"{team} sources unreadable here: {exc!r}")
    assert isinstance(aliases, dict)
    for sid, names in aliases.items():
        assert isinstance(sid, int)
        assert names and all(isinstance(n, str) and n.strip() for n in names)
    #: The guard itself, independent of what the file happens to hold.
    r._roster_cache = dict(ROSTER)
    index = r._assignee_index()
    assert set(index.values()) <= set(ROSTER)
    del tp
