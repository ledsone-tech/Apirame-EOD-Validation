"""The eBay identity mapping: Dashboard assignee id -> canonical staff_id.

The queue's `Assignee` column carries an eBay DASHBOARD id (3-14).
`person_board_post` and every My Work table key on `staff_id`. Those are
different number spaces, and getting the join wrong does not fail loudly:
it puts one employee's task on a different employee's My Work sheet, and
the `EBAY-QUEUE-<Task ID>` reference is spent the moment the post exists,
so `task_delivery.existing_submission` will refuse to resubmit it.

The pairs were resolved by NAME, because no email or employee_id links a
Dashboard id to a staff_id. What makes that acceptable, and what these
tests pin, is that each Dashboard name matched exactly ONE person in the
whole company - so there is no same-name person on another team to
mis-deliver to. It is still not a human sign-off, and
`mapping_confirmed` stays false for every member until the owner gives
one.
"""
from __future__ import annotations

import json

import pytest

from collector import publish_profile as pp
from collector import team_profile as tp


@pytest.fixture(scope="module")
def roster() -> dict:
    cfg = json.loads(tp.get_profile("ebay").config_file.read_text("utf-8"))
    return cfg["roster"]


@pytest.fixture(scope="module")
def members(roster) -> list[dict]:
    return roster["members"]


def test_the_roster_is_the_eight_the_directory_places_in_ebay(members):
    assert sorted(m["staff_id"] for m in members) == [
        111, 205, 242, 258, 334, 335, 339, 349]


def test_every_member_declares_a_dashboard_id_slot(members):
    """Present on every member, even when the value is None. A missing key
    would read as 'not looked at'; an explicit None says 'looked at, and
    the Dashboard has never shown an id for this person'."""
    for m in members:
        assert "dashboard_assignee_id" in m, m["staff_id"]
        assert "dashboard_id_evidence" in m, m["staff_id"]


def test_no_two_staff_share_a_dashboard_id(members):
    """The failure this prevents: two queue rows for different people
    resolving to the same employee's sheet."""
    ids = [m["dashboard_assignee_id"] for m in members
           if m["dashboard_assignee_id"] is not None]
    assert len(ids) == len(set(ids)), ids


def test_no_two_dashboard_ids_share_a_staff_id(members):
    """The mirror failure: one employee receiving another's tasks."""
    pairs = {m["dashboard_assignee_id"]: m["staff_id"] for m in members
             if m["dashboard_assignee_id"] is not None}
    assert len(set(pairs.values())) == len(pairs)


def test_the_mapping_is_the_seven_pairs_read_from_the_snapshots(members):
    got = {m["dashboard_assignee_id"]: m["staff_id"] for m in members
           if m["dashboard_assignee_id"] is not None}
    assert got == {5: 111, 6: 242, 4: 258, 7: 334, 3: 335, 14: 339, 12: 349}


def test_the_one_member_with_no_dashboard_id_says_so_in_words(members):
    absent = [m for m in members if m["dashboard_assignee_id"] is None]
    assert len(absent) == 1
    m = absent[0]
    assert m["staff_id"] == 205
    assert m["dashboard_id_evidence"] == "ABSENT"
    assert "NO DASHBOARD ASSIGNEE ID" in m["mapping_basis"]


def test_the_lead_is_the_only_documentary_mapping(members):
    """Everyone else is a unique-name match. Only staff 242 also has an
    email -> staff_id row, which is why the publisher entry can name a
    staff_id at all."""
    documentary = [m for m in members
                   if m["dashboard_id_evidence"].startswith("EMAIL_AND_NAME")]
    assert [m["staff_id"] for m in documentary] == [242]


def test_confirmation_followed_the_owners_instruction_not_a_name_alone():
    """Flipped to true on 2026-12-04 by the owner's instruction to confirm
    from authoritative sources - never as a side effect of resolving a
    name. Every confirmed member must carry the basis that was used."""
    cfg = json.loads(tp.get_profile("ebay").config_file.read_text("utf-8"))
    for m in cfg["roster"]["members"]:
        basis = m["mapping_confirmed_basis"]
        if m["mapping_confirmed"]:
            assert "TWO independent registries" in basis, m["staff_id"]
            assert "exactly ONE person company-wide" in basis, m["staff_id"]
        else:
            assert "NOT CONFIRMED" in basis, m["staff_id"]


def test_only_the_member_without_a_dashboard_id_is_unconfirmed(members):
    unconfirmed = [m["staff_id"] for m in members if not m["mapping_confirmed"]]
    assert unconfirmed == [205]
    assert all(m["mapping_confirmed"] for m in members
               if m["dashboard_assignee_id"] is not None)


def test_the_config_states_what_the_confirmation_is_not(roster):
    """The Dashboard carries only an integer and a display name - no email,
    no staff code. The limit of the evidence is recorded with it, so a
    later reader does not mistake a name link for an id-to-id link."""
    lim = roster["_confirmation_limit"]
    assert "ZERO email" in lim
    assert "NAME link" in lim


def test_the_note_states_the_check_that_makes_name_mapping_safe(roster):
    note = roster["_dashboard_mapping_note"]
    assert "exactly one person company-wide" in note
    assert "mapping_confirmed stays false" in note


def test_assert_on_roster_accepts_every_mapped_staff_id(members):
    """The cross-team guard must pass for all eight, or a legitimate eBay
    task would be refused as foreign."""
    prof = pp.get_profile("ebay")
    for m in members:
        assert pp.assert_on_roster(m["staff_id"], prof) == m["staff_id"]


def test_assert_on_roster_still_refuses_a_dashboard_id_used_as_a_staff_id(
        members):
    """THE bug this whole file exists to prevent. Dashboard ids are small
    integers (3-14); if one were passed straight through as a staff_id the
    guard must reject it rather than deliver to whoever holds staff_id 3."""
    prof = pp.get_profile("ebay")
    for dash in (3, 4, 5, 6, 7, 12, 14):
        with pytest.raises(pp.PublishProfileError):
            pp.assert_on_roster(dash, prof)


def test_no_staff_name_is_committed_in_the_mapping(roster):
    """CLAUDE.md: never commit staff names."""
    blob = json.dumps(roster).lower()
    for name in ("powsteena", "jarsini", "kobiga", "sivajitha",
                 "sharmilan", "thasanan", "jeevithan", "gengah"):
        assert name not in blob, name


# ===========================================================================
# The publisher approval of 2026-12-04, and what it does NOT unlock
# ===========================================================================

def _ebay_cfg(use_overlay: bool):
    from collector import task_queue as tq
    prof = pp.get_profile("ebay")
    return tq.load_pilot_config(
        tp.get_profile("ebay").config_file,
        overlay=prof.overlay_path if use_overlay else None,
        use_overlay=use_overlay)


def test_the_tracked_config_still_approves_nobody():
    """The approval lives in ~/.eod_secrets, never in the repository.
    Deleting that file must withdraw it completely."""
    from collector import task_queue as tq
    assert tq.authorised_publishers(_ebay_cfg(False)) == []


def test_the_overlay_cannot_invent_or_move_an_identity():
    """It fills approved_by/approved_at only. A standing approval must
    never be able to conjure the staff_id it approves."""
    from collector import task_queue as tq
    with_ = {(p.label, p.staff_id, p.candidate_staff_id)
             for p in _ebay_cfg(True).publishers}
    without = {(p.label, p.staff_id, p.candidate_staff_id)
               for p in _ebay_cfg(False).publishers}
    assert with_ == without


def test_the_namespace_was_approved_and_now_issues():
    """APPROVED 2026-12-04. Was PROPOSED, and this test asserted the
    refusal; it now asserts the approval, because leaving the old
    assertion would have meant the suite no longer described the system."""
    from collector import task_id_namespace as tin
    ns = tin.namespace("ebay")
    assert ns.prefix == "TMP-EBAY-"
    assert ns.state == "APPROVED"
    assert ns.issuing == "MANUAL_ONLY"
    assert pp.get_profile("ebay").task_id_prefix == "TMP-EBAY-"


def test_clearing_either_approval_field_withdraws_the_namespace(
        tmp_path, monkeypatch):
    """The approval is two fields, not a boolean, so it is withdrawn by
    editing configuration and without touching code. Proved against a COPY
    of the real config; the real file is never written by a test."""
    import json as _json
    from collector import task_id_namespace as tin

    # Capture the ORIGINAL before patching: tin.tp is the team_profile
    # module itself, so reading tp.get_profile after the first patch would
    # hand back the stand-in and the restore would be a no-op.
    original = tin.tp.get_profile
    real = original("ebay")
    raw = _json.loads(real.config_file.read_text("utf-8"))
    assert raw["task_id_prefix"]["state"] == "APPROVED"

    for field in ("approved_by", "approved_at"):
        broken = _json.loads(_json.dumps(raw))
        broken["task_id_prefix"][field] = None
        copy = tmp_path / f"ebay_pilot_no_{field}.json"
        copy.write_text(_json.dumps(broken), encoding="utf-8")

        class _Stand:
            key = "ebay"
            config_file = copy

        monkeypatch.setattr(tin.tp, "get_profile",
                            lambda k=None, _s=_Stand: _s)
        with pytest.raises(tin.TaskIdNamespaceError) as exc:
            tin.namespace("ebay", reload=True)
        assert field in str(exc.value) or "approv" in str(exc.value).lower()
        monkeypatch.setattr(tin.tp, "get_profile", original)

    # and the real one still works, uncached
    assert tin.namespace("ebay", reload=True).state == "APPROVED"


def test_the_namespace_collides_with_nothing():
    """Checked before the approval was recorded. The dangerous case is not
    an exact duplicate but one prefix being a prefix of another."""
    from collector import task_id_namespace as tin
    import itertools
    pres = {k: v.prefix for k, v in tin.declared_namespaces().items()}
    assert len(set(pres.values())) == len(pres)
    for (a, pa), (b, pb) in itertools.permutations(pres.items(), 2):
        assert not pb.startswith(pa), f"{a}={pa} is a prefix of {b}={pb}"
    tin.assert_isolated()
    pp.load_profiles()


def test_the_approval_covers_exactly_one_person():
    """An approval for the lead must not read as an approval for the team."""
    from collector import task_queue as tq
    cfg = _ebay_cfg(True)
    approved = [p for p in cfg.publishers if p.authorised]
    assert len(approved) == 1 and approved[0].staff_id == 242
    for other in (111, 205, 258, 334, 335, 339, 349):
        assert tq.resolve_publisher(cfg, other).allowed is False, other
    assert tq.resolve_publisher(cfg, None).allowed is False
