"""Resolving a person whose PH Dashboard id was reissued.

Thuwaraga is the case. `ph_allocation_employee` 144 carries `staffUserId`
229; her only `ph_holder_staff_map` row carries the superseded 122. The
bridge joins on that id alone, so she was dropped from every Team 19
report while filing 294 work cards between April and November 2026.

The danger in fixing this is obvious and is what these tests are about:
a mechanism that lets configuration assert WHO someone is would be far
worse than the gap it closes - this project has already resolved one
EOD to the wrong person by name matching. So the alias says only that
two ids are one person, and the `staff_id` still comes from the database
row found under the older id.
"""

from __future__ import annotations

from collector import identity_bridge as ib

ALLOC = [{"alloc_employee_id": 144, "staff_user_id": 229,
          "alloc_name": "Thuwaraga"}]
#: The row as it really is: filed under 122, NAME_EXACT, unconfirmed.
MAP_122 = [{"staff_user_id": 122, "staff_id": 135,
            "staff_name": "Thuwaraga", "match_basis": "NAME_EXACT",
            "confirmed_at": None}]
ALIAS = {229: [122]}


def test_without_the_alias_she_is_unresolved():
    """The behaviour being fixed, pinned so it cannot be called a
    regression later."""
    out = ib.build(ALLOC, MAP_122)
    assert out[144].staff_id is None
    assert out[144].state != ib.RESOLVED


def test_with_the_alias_she_resolves_to_the_map_rows_staff_id():
    out = ib.build(ALLOC, MAP_122, superseded_ids=ALIAS)
    assert out[144].state == ib.RESOLVED
    assert out[144].staff_id == 135
    #: The LIVE id, because that is what the allocation says today.
    assert out[144].staff_user_id == 229


def test_the_staff_id_comes_from_the_database_not_the_alias():
    """THE constraint. With no map row to find, the alias must resolve
    nothing - configuration may say two ids are one person and may never
    say which person."""
    out = ib.build(ALLOC, [], superseded_ids=ALIAS)
    assert out[144].staff_id is None
    assert out[144].state == ib.UNRESOLVED_NO_MAP


def test_a_resolution_through_an_old_id_says_so_every_time():
    """Nothing downstream may mistake it for a direct hit."""
    out = ib.build(ALLOC, MAP_122, superseded_ids=ALIAS)
    assert "via superseded" in out[144].match_basis
    assert "122" in out[144].match_basis
    assert "122" in out[144].detail


def test_the_unconfirmed_map_row_is_still_reported_as_unconfirmed():
    """`confirmed_at` is NULL on that row. Resolving through it must not
    quietly upgrade it to confirmed."""
    out = ib.build(ALLOC, MAP_122, superseded_ids=ALIAS)
    assert out[144].mapping_confirmed is False


def test_the_live_id_always_wins_when_it_matches():
    """An alias is a fallback, never an override. If the production row
    is ever fixed to 229, that row must be the one used."""
    both = MAP_122 + [{"staff_user_id": 229, "staff_id": 135,
                       "staff_name": "Thuwaraga",
                       "match_basis": "CONFIRMED",
                       "confirmed_at": "2026-12-02"}]
    out = ib.build(ALLOC, both, superseded_ids=ALIAS)
    assert out[144].staff_id == 135
    assert "via superseded" not in out[144].match_basis
    assert out[144].mapping_confirmed is True


def test_an_alias_for_someone_else_changes_nothing_here():
    """Requirement 6: no other employee's mapping may move."""
    alloc = ALLOC + [{"alloc_employee_id": 148, "staff_user_id": 123,
                      "alloc_name": "Paul Roshan"}]
    out = ib.build(alloc, MAP_122, superseded_ids=ALIAS)
    assert out[144].staff_id == 135
    assert out[148].staff_id is None, "an unrelated person was resolved"
    assert out[148].state == ib.UNRESOLVED_NO_MAP


def test_no_alias_at_all_is_the_old_behaviour():
    for empty in (None, {}, {229: []}):
        out = ib.build(ALLOC, MAP_122, superseded_ids=empty)
        assert out[144].staff_id is None, empty


def test_an_ambiguous_old_id_is_refused_not_chosen():
    """If the older id reached two staff ids the bridge must still
    refuse, exactly as it does for a live id."""
    two = [dict(MAP_122[0]), dict(MAP_122[0], staff_id=999)]
    out = ib.build(ALLOC, two, superseded_ids=ALIAS)
    assert out[144].staff_id is None
    assert out[144].state == ib.AMBIGUOUS


# -- a second person, and the one the mechanism must NOT reach ----------
#
# Paul Roshan has the same shape as Thuwaraga: allocation 148 carries
# staffUserId 123, his only map row carries the retired 49 -> staff_id
# 134. Mathumathy does not: ph_holder_staff_map has NO row for her under
# any id, so there is nothing for an alias to find - and the mechanism
# must leave her unresolved rather than reach for a name.

ALLOC_19 = [
    {"alloc_employee_id": 144, "staff_user_id": 229, "alloc_name": "T"},
    {"alloc_employee_id": 148, "staff_user_id": 123, "alloc_name": "P"},
    {"alloc_employee_id": 168, "staff_user_id": 271, "alloc_name": "M"},
]
MAP_19 = MAP_122 + [{"staff_user_id": 49, "staff_id": 134,
                     "staff_name": "Paul Roshan",
                     "match_basis": "NAME_EXACT", "confirmed_at": None}]
ALIAS_19 = {229: [122], 123: [49]}


def test_both_recorded_aliases_resolve_and_the_third_person_does_not():
    out = ib.build(ALLOC_19, MAP_19, superseded_ids=ALIAS_19)
    assert out[144].staff_id == 135
    assert out[148].staff_id == 134
    #: Mathumathy. No map row exists for 271 under any id, so she stays
    #: unresolved - the whole point of the staff_id coming from the
    #: database rather than from configuration.
    assert out[168].staff_id is None
    assert out[168].state == ib.UNRESOLVED_NO_MAP


def test_a_person_with_no_map_row_cannot_be_rescued_by_an_alias():
    """Even given an alias, with nothing to find there is nothing to
    resolve. If this ever passes a staff_id, configuration has started
    asserting identities."""
    out = ib.build(ALLOC_19, MAP_19,
                   superseded_ids={**ALIAS_19, 271: [9999]})
    assert out[168].staff_id is None


def test_each_alias_resolves_only_its_own_person():
    """Requirement 6, with two aliases live at once: neither may leak
    into the other's identity."""
    out = ib.build(ALLOC_19, MAP_19, superseded_ids=ALIAS_19)
    assert out[144].staff_id != out[148].staff_id
    assert "122" in out[144].match_basis
    assert "49" in out[148].match_basis
    assert "122" not in out[148].match_basis
    assert "49" not in out[144].match_basis


def test_dropping_one_alias_leaves_the_other_working():
    out = ib.build(ALLOC_19, MAP_19, superseded_ids={123: [49]})
    assert out[148].staff_id == 134
    assert out[144].staff_id is None
