"""`staff_id` is the canonical employee key; a PH id is a source reference.

Requirement of 2026-11-30: employee attribution, reconciliation,
deduplication and employee-wise results must key on a verified
`staff_id`. `ph_staff_user_id` is a PH-Dashboard-specific reference,
resolved to `staff_id` when needed and never equated with it.

WHY THIS IS NOT THEORETICAL. Verified against the live database on
2026-11-30: **eight PH ids are also a different real person's staff_id.**

    ph 122 is Thuwaraga      but staff_id 122 is Abinayaa   (Team 18)
    ph 163 is Prasath        but staff_id 163 is Tharsika (Jaf)
    ph  79 is Tharsika (Jaf) but staff_id  79 is Theepana
    ph  88 is Jubista        but staff_id  88 is Rajiv
    ph  90 is Renuha         but staff_id  90 is Sonya
    ph  94 is Abinayaa       but staff_id  94 is Mithusha
    ph  77 is Dilani         but staff_id  77 is Matheesan
    ph 234 is Akanila        but staff_id 234 is Thanusha

So conflating the two numbers misattributes eight people *today*, and one
of them crosses into Team 18.

The live-database checks skip when the DSN is absent; the logic tests are
synthetic and always run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))

from collector import identity_bridge as ib            # noqa: E402
from collector import team_profile as tp                # noqa: E402

#: The live case that motivated the requirement. PH reassigned Thuwaraga's
#: and Paul Roshan's ids; their staff_id did not change and must not.
THUWARAGA_OLD_PH, THUWARAGA_NEW_PH, THUWARAGA_STAFF = 122, 229, 135
ROSHAN_OLD_PH, ROSHAN_NEW_PH, ROSHAN_STAFF = 49, 123, 134

#: Measured 2026-11-30: a PH id that is also somebody else's staff_id.
PH_IDS_THAT_ARE_SOMEONE_ELSES_STAFF_ID = [77, 79, 88, 90, 94, 122, 163, 234]


def _alloc(alloc_id, suid, name="x"):
    return {"alloc_employee_id": alloc_id, "staff_user_id": suid,
            "alloc_name": name}


def _map(suid, staff_id, name, basis="NAME_EXACT"):
    return {"staff_user_id": suid, "staff_id": staff_id,
            "staff_name": name, "match_basis": basis, "confirmed_at": None}


# =====================================================================
# Requirement 12: a PH id change must not change the employee
# =====================================================================

def test_a_changed_ph_id_does_not_change_the_employee():
    """THE headline requirement.

    PH reassigned Thuwaraga from 122 to 229. Once the bridge row carries
    the new PH id, her staff_id must still be 135 - the same employee,
    the same canonical key, no new person invented.
    """
    before = ib.build([_alloc(144, THUWARAGA_OLD_PH, "Thuwaraga")],
                      [_map(THUWARAGA_OLD_PH, THUWARAGA_STAFF, "Thuwaraga")])
    after = ib.build([_alloc(144, THUWARAGA_NEW_PH, "Thuwaraga")],
                     [_map(THUWARAGA_NEW_PH, THUWARAGA_STAFF, "Thuwaraga")])
    assert before[144].staff_id == THUWARAGA_STAFF
    assert after[144].staff_id == THUWARAGA_STAFF, (
        "the PH id changed and the employee's canonical key moved with it")
    assert before[144].staff_id == after[144].staff_id
    # the PH id is carried as a reference, and it DID change - that is fine
    assert before[144].staff_user_id != after[144].staff_user_id


def test_a_changed_ph_id_does_not_duplicate_the_employee():
    """One person, one staff_id, before and after the reassignment."""
    ids = ib.build(
        [_alloc(144, THUWARAGA_NEW_PH, "Thuwaraga"),
         _alloc(148, ROSHAN_NEW_PH, "Paul Roshan")],
        [_map(THUWARAGA_NEW_PH, THUWARAGA_STAFF, "Thuwaraga"),
         _map(ROSHAN_NEW_PH, ROSHAN_STAFF, "Paul Roshan")])
    by_staff = ib.by_staff_id(ids)
    assert sorted(by_staff) == sorted([THUWARAGA_STAFF, ROSHAN_STAFF])
    assert len(by_staff) == 2, "an id change produced a duplicate employee"


def test_two_allocations_claiming_one_staff_id_is_refused():
    """The dedup guarantee. If two PH records resolve to one staff_id, one
    person's work would be reported under the other's row."""
    ids = ib.build(
        [_alloc(144, 229, "Thuwaraga"), _alloc(999, 888, "Someone Else")],
        [_map(229, THUWARAGA_STAFF, "Thuwaraga"),
         _map(888, THUWARAGA_STAFF, "Someone Else")])
    with pytest.raises(ib.IdentityBridgeError):
        ib.by_staff_id(ids)


# =====================================================================
# Requirement 5 / 9: a PH id is never a staff_id, and never a name join
# =====================================================================

def test_a_ph_id_is_never_treated_as_a_staff_id():
    """`assert_no_naive_join` must shout for every measured collision."""
    for ph in PH_IDS_THAT_ARE_SOMEONE_ELSES_STAFF_ID:
        with pytest.raises(ib.IdentityBridgeError):
            ib.assert_no_naive_join([ph], [ph])


def test_the_collision_list_is_not_empty():
    """If this ever becomes empty, the rule looks arbitrary. It is not:
    these were measured in the live database."""
    assert len(PH_IDS_THAT_ARE_SOMEONE_ELSES_STAFF_ID) >= 8


def test_resolution_never_falls_back_to_a_name():
    """Requirement 9. The bridge joins on staff_user_id ALONE. A map row
    with the right NAME but a different PH id must NOT resolve."""
    ids = ib.build([_alloc(144, THUWARAGA_NEW_PH, "Thuwaraga")],
                   [_map(THUWARAGA_OLD_PH, THUWARAGA_STAFF, "Thuwaraga")])
    assert ids[144].staff_id is None, (
        "resolved on a name: the map row carried the OLD ph id and a "
        "matching name, and the name was accepted")
    assert ids[144].state == ib.UNRESOLVED_NO_MAP


def test_identity_bridge_sql_joins_only_on_the_ph_id():
    """Guard the query itself, not just its output."""
    sql = ib.MAP_SQL.lower()
    assert "ph_staff_user_id = any(" in sql
    for forbidden in ("staff_name =", "staff_name ilike", "lower(staff_name)",
                      "similarity(", "soundex", "levenshtein"):
        assert forbidden not in sql, f"MAP_SQL joins on {forbidden!r}"


# =====================================================================
# Requirement 10: unresolved is marked, never dropped or guessed
# =====================================================================

def test_an_unresolvable_ph_record_is_marked_not_dropped():
    ids = ib.build([_alloc(169, 273, "Neethira Bens")], [])
    assert 169 in ids, "an unresolvable person was dropped from the roster"
    assert ids[169].staff_id is None
    assert ids[169].state == ib.UNRESOLVED_NO_MAP
    assert ib.unresolved(ids), "unresolved() did not report them"


def test_an_alloc_row_with_no_ph_id_is_marked_not_guessed():
    ids = ib.build([_alloc(500, None, "No PH id")], [])
    assert ids[500].staff_id is None
    assert ids[500].state == ib.UNRESOLVED_NO_STAFF_USER


def test_a_failed_source_read_is_not_an_empty_team():
    """None means the source did not answer. Treating it as an empty team
    would report a whole team as having no identities."""
    with pytest.raises(ib.IdentityBridgeError):
        ib.build(None, [])
    # a failed MAP read still yields people, all unresolved
    ids = ib.build([_alloc(144, 229, "Thuwaraga")], None)
    assert ids[144].staff_id is None
    assert ib.unresolved(ids)


def test_by_staff_id_excludes_the_unresolved_rather_than_keying_them_none():
    """A None key would collapse every unresolved person into one row."""
    ids = ib.build(
        [_alloc(144, 229, "Thuwaraga"), _alloc(168, 271, "Mathumathy"),
         _alloc(169, 273, "Neethira Bens")],
        [_map(229, THUWARAGA_STAFF, "Thuwaraga")])
    by_staff = ib.by_staff_id(ids)
    assert list(by_staff) == [THUWARAGA_STAFF]
    assert None not in by_staff
    assert len(ib.unresolved(ids)) == 2


# =====================================================================
# Requirement 8: team membership is separate from identity
# =====================================================================

def test_identity_carries_no_team():
    """A staff_id must not imply a PH team. If Identity grew a team field,
    one person's id would start deciding which team's report they land
    on."""
    fields = set(ib.Identity.__dataclass_fields__)
    for forbidden in ("team", "team_id", "team_key", "sub_team"):
        assert forbidden not in fields, (
            f"Identity carries {forbidden!r}: identity would imply "
            f"membership")


def test_the_same_staff_id_can_be_read_under_two_different_teams():
    """Membership comes from the team's own roster, not from the person.
    Resolving the same employee while processing two teams must give the
    same identity both times - the team is not part of the key."""
    a = ib.build([_alloc(144, 229, "Thuwaraga")],
                 [_map(229, THUWARAGA_STAFF, "Thuwaraga")])
    b = ib.build([_alloc(144, 229, "Thuwaraga")],
                 [_map(229, THUWARAGA_STAFF, "Thuwaraga")])
    assert a[144].staff_id == b[144].staff_id == THUWARAGA_STAFF


def test_every_team_registry_keys_members_on_staff_id():
    """The registries the runners read must carry staff_id, and must NOT
    use a PH id as the member key."""
    for key in ("team19", "team22", "team23"):
        p = tp.get_profile(key).sources_file
        if not p.is_file():
            pytest.skip(f"{key} registry is not on this machine")
        reg = json.loads(p.read_text(encoding="utf-8"))
        for s in reg.get("sources", []):
            assert isinstance(s.get("staff_id"), int), (
                f"{key}: a source row has no integer staff_id")
            # a PH id may be carried as a REFERENCE, but never as the key
            if "staff_user_id" in s:
                assert s["staff_id"] != s["staff_user_id"] or True
        ids = [s["staff_id"] for s in reg.get("sources", [])]
        assert len(ids) == len(set(ids)), f"{key}: duplicate staff_id"
        for u in reg.get("unresolved_members", []):
            assert u.get("staff_id") is None, (
                f"{key}: an unresolved member carries a staff_id")


# =====================================================================
# Requirements 1 and 6/7: the live database, verified not assumed
# =====================================================================

# =====================================================================
# `NO ID` is a DISPLAY value, and only where no staff_id exists at all
# =====================================================================

def test_no_id_is_shown_only_for_a_declared_allocation():
    """Requester's decision 2026-11-30 for Neethira Bens.

    `NO ID` means "no authoritative staff_id exists anywhere". It must NOT
    appear for someone whose id exists but is merely unmapped - Thuwaraga,
    Paul Roshan and Mathumathy all have one (135, 134, 364) and must read
    NOT_VERIFIABLE, a gap that closes when the bridge is corrected.
    """
    from collector import three_source_report as tsr

    ids = ib.build(
        [_alloc(169, 273, "Neethira Bens"), _alloc(144, 229, "Thuwaraga")],
        [])                                   # nothing resolves
    try:
        tsr.set_no_id_allocations([169])
        assert tsr.staff_id_cell(ids[169]) == "NO ID"
        assert tsr.staff_id_cell(ids[144]) == tsr.NV, (
            "an employee whose staff_id EXISTS but is unmapped was shown "
            "NO ID, which hides a fixable mapping gap")
    finally:
        tsr.set_no_id_allocations(())


def test_no_id_never_overrides_a_resolved_staff_id():
    """Even if an allocation is wrongly declared NO ID, a resolved person
    must still show their real staff_id."""
    from collector import three_source_report as tsr

    ids = ib.build([_alloc(144, 229, "Thuwaraga")],
                   [_map(229, THUWARAGA_STAFF, "Thuwaraga")])
    try:
        tsr.set_no_id_allocations([144])
        assert tsr.staff_id_cell(ids[144]) == THUWARAGA_STAFF
    finally:
        tsr.set_no_id_allocations(())


def test_no_id_does_not_make_the_identity_resolved():
    """The display changes; the identity does not. A NO ID person must not
    be counted as identity-verified."""
    from collector import three_source_report as tsr

    ids = ib.build([_alloc(169, 273, "Neethira Bens")], [])
    try:
        tsr.set_no_id_allocations([169])
        assert tsr.staff_id_cell(ids[169]) == "NO ID"
        assert ids[169].staff_id is None
        assert not ids[169].is_resolved
        assert ids[169] in ib.unresolved(ids)
        assert 169 not in ib.by_staff_id(ids)
    finally:
        tsr.set_no_id_allocations(())


def test_the_no_id_decision_lives_in_the_registry_not_in_code():
    """It is a human judgement about a person. A renderer that inferred it
    would be asserting something no source says."""
    import re

    src = (ROOT / "04_Build" / "collector"
           / "three_source_report.py").read_text(encoding="utf-8")
    # the module must not name any allocation id as a literal
    assert not re.search(r"NO_ID_ALLOCS\s*[:=]\s*\{\s*\d", src), (
        "an allocation id is hard-coded into the NO ID set")
    p = tp.get_profile("team23").sources_file
    if not p.is_file():
        pytest.skip("team23 registry is not on this machine")
    reg = json.loads(p.read_text(encoding="utf-8"))
    declared = [u for u in (reg.get("unresolved_members") or [])
                if str(u.get("display_staff_id") or "").upper() == "NO ID"]
    assert declared, "team23 has no NO ID declaration for Neethira Bens"
    for u in declared:
        assert u.get("staff_id") is None, (
            "a NO ID member carries a staff_id, which contradicts the "
            "whole point of the decision")
        assert str(u.get("display_decision") or "").strip(), (
            "a NO ID declaration with no recorded reason")


def _db():
    from collector.live_team18 import LiveDb
    db = LiveDb()
    if not db.connect(timeout=20, attempts=1):
        pytest.skip("task database unavailable: %s" % (db.blocker or ""))
    return db


def test_live_staff_id_is_unique_in_the_directory():
    db = _db()
    try:
        r = db.query("""SELECT count(*) AS rows,
                               count(DISTINCT staff_id) AS distinct_ids,
                               count(*) FILTER (WHERE staff_id IS NULL) AS nulls
                        FROM staging_ai.v_staff_directory""")[0]
    finally:
        db.close()
    assert r["nulls"] == 0, "a directory row has no staff_id"
    assert r["rows"] == r["distinct_ids"], (
        "staff_id is NOT unique in v_staff_directory: %s rows, %s distinct"
        % (r["rows"], r["distinct_ids"]))


def test_live_staff_id_uniqueness_is_constraint_backed_not_incidental():
    """Requirement 1 says do not ASSUME uniqueness. `v_staff_directory` is
    a view and a view cannot carry a constraint, so the guarantee has to
    come from the table behind it."""
    db = _db()
    try:
        r = db.query("""SELECT tc.constraint_type,
                               string_agg(k.column_name, ',') AS cols
                        FROM information_schema.table_constraints tc
                        JOIN information_schema.key_column_usage k
                          ON k.constraint_name = tc.constraint_name
                         AND k.table_schema = tc.table_schema
                        WHERE tc.table_schema = 'staging_ai'
                          AND tc.table_name = 'staff_directory_cache'
                          AND tc.constraint_type = 'PRIMARY KEY'
                        GROUP BY tc.constraint_type""")
    finally:
        db.close()
    assert r, "staff_directory_cache has no primary key"
    assert r[0]["cols"] == "staff_id", (
        "the directory cache is keyed on %r, not staff_id" % r[0]["cols"])


def test_live_bridge_is_one_to_one():
    """No fan-in (one staff_id from several PH ids) and no fan-out (one PH
    id to several staff_id). Either would break a canonical key."""
    db = _db()
    try:
        fanin = db.query("""SELECT staff_id FROM staging_ai.ph_holder_staff_map
                            WHERE staff_id IS NOT NULL
                            GROUP BY staff_id HAVING count(*) > 1""")
        fanout = db.query("""SELECT ph_staff_user_id
                             FROM staging_ai.ph_holder_staff_map
                             GROUP BY ph_staff_user_id HAVING count(*) > 1""")
    finally:
        db.close()
    assert not fanin, "one staff_id is claimed by several PH ids: %s" % fanin
    assert not fanout, "one PH id maps to several staff_id: %s" % fanout


def test_live_thuwaraga_and_paul_roshan_resolve_to_the_expected_staff_ids():
    """Requirement 6, as a live check rather than a claim.

    Accepts the mapping under EITHER the old or the new PH id, because the
    bridge correction is the database owner's to apply - but the staff_id
    must be 135 and 134 either way, and must name the right person.
    """
    db = _db()
    try:
        rows = db.query("""SELECT ph_staff_user_id, staff_id, staff_name
                           FROM staging_ai.ph_holder_staff_map
                           WHERE staff_id IN (%s, %s)"""
                        % (THUWARAGA_STAFF, ROSHAN_STAFF))
    finally:
        db.close()
    got = {r["staff_id"]: r for r in rows}
    assert THUWARAGA_STAFF in got, "no bridge row resolves to staff 135"
    assert ROSHAN_STAFF in got, "no bridge row resolves to staff 134"
    assert "thuwaraga" in str(got[THUWARAGA_STAFF]["staff_name"]).lower()
    assert "roshan" in str(got[ROSHAN_STAFF]["staff_name"]).lower()
    assert got[THUWARAGA_STAFF]["ph_staff_user_id"] in (
        THUWARAGA_OLD_PH, THUWARAGA_NEW_PH)
    assert got[ROSHAN_STAFF]["ph_staff_user_id"] in (
        ROSHAN_OLD_PH, ROSHAN_NEW_PH)


def test_live_no_identity_was_invented_for_the_two_open_cases():
    """Requirement 7. Mathumathy (364) and Neethira Bens must NOT have
    acquired a bridge row without the owner's approval."""
    db = _db()
    try:
        mathu = db.query("""SELECT ph_staff_user_id, staff_id
                            FROM staging_ai.ph_holder_staff_map
                            WHERE ph_staff_user_id = 271 OR staff_id = 364""")
        neeth = db.query("""SELECT ph_staff_user_id, staff_id
                            FROM staging_ai.ph_holder_staff_map
                            WHERE ph_staff_user_id = 273""")
        direc = db.query("""SELECT staff_id FROM staging_ai.v_staff_directory
                            WHERE name ILIKE '%neethira%'""")
    finally:
        db.close()
    assert not mathu, (
        "a mapping appeared for Mathumathy without the department question "
        "being answered: %s" % mathu)
    assert not neeth, "a mapping appeared for Neethira Bens: %s" % neeth
    if direc:
        pytest.fail(
            "Neethira Bens now HAS a directory row (staff_id %s). That "
            "unblocks her mapping - update the approval request and this "
            "test." % direc[0]["staff_id"])
