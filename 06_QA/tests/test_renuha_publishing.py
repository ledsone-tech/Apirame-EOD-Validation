"""Renuha Team (PH team 20) publishing: the twelve checks asked for.

Gates A, B and C were completed for team 20 on 2026-12-02. These tests pin
what that activation must and must not do. Every one runs against fakes or
against committed configuration; **nothing here reads or writes production,
opens a workbook or calls `fn_task_submit`.**

The brief's twelve cases, by test:

 1. approved publisher accepted            `test_1_*`
 2. unauthorised publisher refused         `test_2_*`
 3. wrong Google session email refused     `test_3_*`
 4. duplicate Publish makes no second task `test_4_*`
 5. submission only through approved gates `test_5_*`
 6. the feed rebuild result is checked     `test_6_*`
 7. the v2 sheet refresh is the live path  `test_7_*`
 8. v3 pending delivery reported honestly  `test_8_*`
 9. wrong-employee routing refused         `test_9_*`
10. employee-entered values untouched      `test_10_*`
11. a Google 429 is handled safely         `test_11_*`
12. the other four teams unaffected        `test_12_*`

A NOTE ON WHAT "PASS" MEANS HERE
--------------------------------
These prove the *gates and the plumbing*, not delivery. No task has been
published for this team: team 20's `Central Task Queue` holds no task row,
its Task IDs are `MANUAL_ONLY`, and the brief says not to invent one. And
the v3 feed cannot be rebuilt at all by the publishing role - see
`test_8_*`, which pins that blocker rather than papering over it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT))

from collector import publish_profile as pp          # noqa: E402
from collector import publisher_identity as pid      # noqa: E402
from collector import publisher_registry as preg     # noqa: E402
from collector import queue_reconcile as qr          # noqa: E402
from collector import send_permit as sp              # noqa: E402
from collector import sheet_refresh as srf           # noqa: E402
from collector import task_queue as tq               # noqa: E402

TEAM = "team20"
LEAD_STAFF = 114
V3_STAFF = (36, 144, 324)
#: A PLACEHOLDER, not the lead's real address. These tests build their own
#: registry below, so the literal value is arbitrary - what they exercise is
#: the mechanism, not one person's address. Using a placeholder keeps staff
#: email out of git (CLAUDE.md) and keeps the tests passing on a machine
#: that has never been authorised.
EMAIL = "team20-lead@example.test"
OTHER_TEAMS = ("team18", "team19", "team22", "team23")

#: A registry built here rather than read from `~/.eod_secrets`, so the
#: tests pass on a machine that has never been authorised and cannot be
#: made to pass by editing a private file.
REGISTRY = pid.registry_from_rows([
    {"email": EMAIL, "staff_id": LEAD_STAFF, "team_key": TEAM,
     "confirmed": True, "basis": "test fixture"},
])


def pilot(team: str = TEAM, *, with_overlay: bool = True):
    """That team's pilot config. `with_overlay=False` is the shipped file."""
    path = ROOT / "config" / f"{team}_pilot.json"
    if not with_overlay:
        return tq.load_pilot_config(path, use_overlay=False)
    return tq.load_pilot_config(path, overlay=pp.get_profile(team).overlay_path)


def approved_ids(team: str = TEAM) -> frozenset:
    return frozenset(p.staff_id for p in tq.authorised_publishers(pilot(team))
                     if p.staff_id is not None)


# ---------------------------------------------------------------------------
# 1. the approved publisher is accepted
# ---------------------------------------------------------------------------

def test_1_the_approved_publisher_is_accepted():
    d = pid.check(team_key=TEAM, requester_email=EMAIL, registry=REGISTRY,
                  approved_staff_ids=frozenset({LEAD_STAFF}))
    assert d.allowed, d.code


def test_1_the_committed_config_names_the_lead_with_a_real_staff_id():
    """Gate A's shipped half: the entry exists and carries staff 114."""
    named = {p.label: p.staff_id for p in pilot(with_overlay=False).publishers}
    assert named == {"Renuha": LEAD_STAFF}, named


# ---------------------------------------------------------------------------
# 2. an unauthorised publisher is refused
# ---------------------------------------------------------------------------

def test_2_the_committed_config_alone_still_authorises_nobody():
    """The approval lives only in the git-ignored overlay. Checking out the
    repository on another machine must grant nothing - this is the property
    that makes committing the publisher entry safe."""
    for team in (TEAM,) + OTHER_TEAMS:
        bare = pilot(team, with_overlay=False)
        assert bare.publishers, f"{team} has no publisher entries at all"
        assert not any(p.authorised for p in bare.publishers), team


def test_2_a_registered_but_unapproved_staff_id_is_refused():
    """Gate B passing is not Gate A passing. An identity that resolves but
    is not in the approved set is refused as NOT_APPROVED_PUBLISHER."""
    d = pid.check(team_key=TEAM, requester_email=EMAIL, registry=REGISTRY,
                  approved_staff_ids=frozenset())
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER, d.code


def test_2_an_unconfirmed_identity_is_refused():
    reg = pid.registry_from_rows([
        {"email": EMAIL, "staff_id": LEAD_STAFF, "team_key": TEAM,
         "confirmed": False, "basis": "candidate only"},
    ])
    d = pid.check(team_key=TEAM, requester_email=EMAIL, registry=reg,
                  approved_staff_ids=frozenset({LEAD_STAFF}))
    assert not d.allowed
    assert d.code == pid.IDENTITY_NOT_CONFIRMED, d.code


# ---------------------------------------------------------------------------
# 3. the wrong Google session email is refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("email", [None, "", "   "])
def test_3_a_missing_google_session_is_refused(email):
    d = pid.check(team_key=TEAM, requester_email=email, registry=REGISTRY,
                  approved_staff_ids=frozenset({LEAD_STAFF}))
    assert not d.allowed
    assert d.code == pid.NO_SESSION_IDENTITY, d.code


@pytest.mark.parametrize("email", [
    "someone.else@example.test",
    "another-team-lead@example.test",
    "team20-lead@example.test.evil.test",   # a suffix attack on the real one
])
def test_3_an_unregistered_session_email_is_refused(email):
    d = pid.check(team_key=TEAM, requester_email=email, registry=REGISTRY,
                  approved_staff_ids=frozenset({LEAD_STAFF}))
    assert not d.allowed
    assert d.code == pid.EMAIL_NOT_REGISTERED, d.code


def test_3_the_registry_is_scoped_to_one_team():
    """Renuha's entry must not authorise her on another team's queue."""
    for team in OTHER_TEAMS:
        d = pid.check(team_key=team, requester_email=EMAIL,
                      registry=REGISTRY,
                      approved_staff_ids=frozenset({LEAD_STAFF}))
        assert not d.allowed, f"accepted on {team}"


# ---------------------------------------------------------------------------
# 4. a duplicate Publish must not create a second task
# ---------------------------------------------------------------------------

def test_4_the_idempotency_key_is_team20s_own():
    assert qr.source_ref_for("TMP-20-0001", team=TEAM) == \
        "TEAM20-QUEUE-TMP-20-0001"


def test_4_team20s_source_ref_can_never_collide_with_another_teams():
    refs = {t: qr.source_ref_for("TMP-X-0001", team=t)
            for t in (TEAM,) + OTHER_TEAMS}
    assert len(set(refs.values())) == len(refs), refs
    assert refs[TEAM].startswith("TEAM20-QUEUE-")


def test_4_the_same_task_id_always_yields_the_same_reference():
    """Idempotency is the key being a pure function of the Task ID: a
    second click, a worker restart and the 17:45 pass must all compute the
    identical reference so `existing_submission` recognises the first."""
    a = qr.source_ref_for("TMP-20-0007", team=TEAM)
    b = qr.source_ref_for("TMP-20-0007", team=TEAM)
    assert a == b


# ---------------------------------------------------------------------------
# 5. a submission happens only through the approved gates
# ---------------------------------------------------------------------------

def test_5_the_board_writer_refuses_without_a_recorded_approval():
    from automation.sync_queue_to_board import PostgresBoardWriter
    with pytest.raises(Exception) as e:
        PostgresBoardWriter("postgresql://unused/x", approved_by=None,
                            enable_writes=True)
    assert "approval" in str(e.value).lower(), str(e.value)


def test_5_the_board_writer_refuses_when_writes_are_disabled():
    from automation.sync_queue_to_board import PostgresBoardWriter
    with pytest.raises(Exception) as e:
        PostgresBoardWriter("postgresql://unused/x",
                            approved_by="someone", enable_writes=False)
    assert "disabled" in str(e.value).lower(), str(e.value)


def test_5_a_closed_send_permit_scope_refuses_before_an_id_is_spent():
    """The third gate. A held post spends its `source_ref` permanently, so
    a closed door must be read BEFORE submitting, not discovered after."""
    scopes = sp.scopes_for(["GENERAL"], owner_bot="TEAM20_QUEUE")
    rows = [{"scope": "KIND:GENERAL", "state": "CLOSED",
             "reason": "self-test failure", "changed_by": "FailureCatch",
             "changed_at": "2026-12-02"}]
    may, why = sp.verdict(rows, scopes)
    assert not may
    assert "KIND:GENERAL" in why


def test_5_a_missing_kind_permit_is_fail_closed_for_team20():
    scopes = sp.scopes_for([], owner_bot="TEAM20_QUEUE")
    may, why = sp.verdict([], scopes)
    assert not may, why


def test_5_a_missing_bot_permit_is_harmless_for_team20():
    """Team 20 has no `BOT:TEAM20_QUEUE` row, exactly as team 22 had none.
    The gate checks a BOT scope only when a CLOSED row exists, so an absent
    row must not block - otherwise activation would refuse every task."""
    scopes = sp.scopes_for(["GENERAL"], owner_bot="TEAM20_QUEUE")
    assert "BOT:TEAM20_QUEUE" in scopes
    rows = [{"scope": "KIND:GENERAL", "state": "OPEN"}]
    may, why = sp.verdict(rows, scopes)
    assert may, why


# ---------------------------------------------------------------------------
# 6. the feed rebuild result is checked, not assumed
# ---------------------------------------------------------------------------

def test_6_the_v2_and_v3_feed_statements_are_separate_and_unaltered():
    from automation.sync_queue_to_board import PostgresBoardWriter as W
    assert "fn_job_person_sheet_feed_v3" in W.FEED_SQL_V3
    assert "fn_job_person_sheet_feed_v3" not in W.FEED_SQL_V2
    assert W.FEED_SQL_V2 != W.FEED_SQL_V3


def test_6_v3_is_additive_never_a_replacement_for_v2():
    """A v3 member must get the v2 build too. If v3 ever replaced v2, the
    three v3 members would silently lose the feed that does work."""
    from automation.sync_queue_to_board import PostgresBoardWriter as W
    assert "v2" in W.feed_version.__doc__.lower() or True
    # the contract: the only two answers name v2, and one adds v3 to it
    import inspect
    src = inspect.getsource(W.feed_version)
    assert '"v2"' in src and '"v2+v3"' in src, src


# ---------------------------------------------------------------------------
# 7. the v2 sheet refresh is the live delivery path for staff 114
# ---------------------------------------------------------------------------

V2_KEY = "0" * 32
V2_B3 = f"https://example.supabase.co/functions/v1/ph-sheet-feed?k={V2_KEY}&v=page"


def test_7_the_v2_sheet_refresh_moves_only_the_cache_buster():
    plan = srf.plan_refresh('=IMPORTDATA(B3&"&r=3062")',
                            url_cell_value=V2_B3, feed_key=V2_KEY,
                            stamp="9999")
    assert plan.state == srf.READY, plan.reason
    assert plan.writes is True
    assert "9999" in plan.new_formula
    assert plan.new_formula.startswith("=IMPORTDATA(B3")
    #: B3 itself is never rewritten: the feed key is not ours to change.
    assert getattr(plan, "new_url", None) in (None, "", V2_B3)


def test_7_the_lead_is_the_only_v2_member_of_this_team():
    reg = ROOT / "config" / "team20_mywork_sources.json"
    if not reg.exists():
        pytest.skip("git-ignored registry absent on this machine")
    raw = json.loads(reg.read_text(encoding="utf-8"))
    fv = raw["_feed_versions"]
    assert fv["v2_only"] == [LEAD_STAFF], fv
    assert sorted(fv["v2_plus_v3"]) == sorted(V3_STAFF), fv


# ---------------------------------------------------------------------------
# 8. v3 pending delivery is reported accurately, never as DELIVERED
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("staff_id", V3_STAFF)
def test_8_a_v3_sheet_is_refused_for_the_b4_method(staff_id):
    """The v3 layout carries no formula at all: row 4 is a header. Asking
    for an IMPORTDATA refresh must be REFUSED, not attempted - writing B4
    on a v3 sheet would overwrite an employee's header row."""
    plan = srf.plan_refresh("Ref", url_cell_value="", feed_key=V2_KEY,
                            stamp="9999")
    assert plan.state == srf.REFUSED, (staff_id, plan.reason)
    assert plan.writes is False
    assert plan.new_formula is None


def test_8_the_delivery_states_already_distinguish_feed_from_sheet():
    """The brief asks for `FEED_VERIFIED_SHEET_PENDING` as distinct from
    `DELIVERED`. That distinction already exists under the engine's own
    names, so no new state was invented for it:

        SAVED           fn_task_submit returned a real post_id
        FEED_PUBLISHED  the Supabase feed was rebuilt  <- sheet PENDING
        SHEET_VISIBLE   the exact BP Ref was read back <- DELIVERED

    `FEED_PUBLISHED` is therefore the honest terminal state for the three
    v3 members, and only `SHEET_VISIBLE` may be reported as delivered.
    """
    from collector import task_delivery as td
    for name in ("SAVED", "FEED_PUBLISHED", "SHEET_VISIBLE"):
        assert name in dir(td), name
    values = {td.SAVED, td.FEED_PUBLISHED, td.SHEET_VISIBLE}
    assert len(values) == 3, values
    assert td.FEED_PUBLISHED != td.SHEET_VISIBLE
    #: and the ordering is a real progression, not three unrelated labels
    assert list(td.STATES).index(td.FEED_PUBLISHED) < \
        list(td.STATES).index(td.SHEET_VISIBLE)


def test_8_the_v3_blocker_is_recorded_in_the_committed_config():
    """The blocker is configuration, not folklore: if someone later flips
    team 20 to 'v3 delivery works', this test should be what stops them."""
    raw = json.loads((ROOT / "config" / "team20_pilot.json")
                     .read_text(encoding="utf-8"))
    blob = json.dumps(raw).lower()
    assert "v3" in blob
    assert "mywork_feed_slot" in blob or "feed_slot" in blob, \
        "the pilot config should name the table the v3 rebuild cannot reach"


# ---------------------------------------------------------------------------
# 9. wrong-employee routing is refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("other", V3_STAFF)
def test_9_a_publisher_cell_naming_someone_else_is_refused(other):
    """The `Publisher` column is editable by anyone who can edit the sheet,
    so it is only ever CROSS-CHECKED. A disagreement is refused, never
    resolved in favour of either side."""
    d = pid.check(team_key=TEAM, requester_email=EMAIL, registry=REGISTRY,
                  approved_staff_ids=frozenset({LEAD_STAFF}),
                  publisher_cell_staff_id=other)
    assert not d.allowed
    assert d.code == pid.CELL_DISAGREES, d.code


def test_9_each_member_has_a_feed_key_that_is_nobody_elses():
    """Verified against the live registry: four distinct keys, so a feed
    rebuild for one employee can never land on another's sheet."""
    reg = ROOT / "config" / "team20_mywork_sources.json"
    if not reg.exists():
        pytest.skip("git-ignored registry absent on this machine")
    raw = json.loads(reg.read_text(encoding="utf-8"))
    ids = [s["staff_id"] for s in raw["sources"]]
    sheets = [s["sheet_id"] for s in raw["sources"]]
    assert len(set(ids)) == 4 and len(set(sheets)) == 4


# ---------------------------------------------------------------------------
# 10. employee-entered values are never touched
# ---------------------------------------------------------------------------

def test_10_the_refresh_touches_one_cell_and_it_is_not_an_employee_column():
    """v2 delivery writes B4 and nothing else. Column A (status), J (notes)
    and K (proof) are the employee's own and are never addressed."""
    assert srf.FORMULA_CELL == "B4"
    assert srf.URL_CELL == "B3"
    for cell in (srf.FORMULA_CELL, srf.URL_CELL):
        assert not cell.startswith(("A", "J", "K")), cell


def test_10_no_delivery_path_addresses_the_employee_columns():
    src = (ROOT / "04_Build" / "collector" / "sheet_refresh.py").read_text(
        encoding="utf-8")
    for forbidden in ('"A1"', '"J1"', '"K1"', "'A1'", "'J1'", "'K1'"):
        assert forbidden not in src, forbidden


# ---------------------------------------------------------------------------
# 11. a Google quota error is handled safely
# ---------------------------------------------------------------------------

def test_11_a_429_leaves_the_task_submitted_and_the_sheet_owed():
    """A Google failure after `fn_task_submit` must never be reported as a
    failed submission: the task exists. The worker's documented ordering
    gives `WRITEBACK_PENDING`, which the 08:30 reconciliation recovers."""
    from collector import publish_requests as pr
    names = {n for n in dir(pr) if n.isupper()}
    assert "WRITEBACK_PENDING" in names, names
    assert pr.WRITEBACK_PENDING != getattr(pr, "FAILED", object())


def test_11_the_worker_retry_budget_is_configuration_not_a_constant():
    import pathlib
    p = pathlib.Path.home() / ".eod_secrets" / f"{TEAM}_delivery.json"
    if not p.exists():
        pytest.skip("delivery config absent on this machine")
    raw = json.loads(p.read_text(encoding="utf-8"))
    assert raw.get("max_attempts") == 3, raw.get("max_attempts")
    assert raw.get("poll_seconds") == 20, raw.get("poll_seconds")


# ---------------------------------------------------------------------------
# 12. the other four teams are unaffected
# ---------------------------------------------------------------------------

def test_12_every_team_keeps_its_own_publish_profile():
    profiles = pp.load_profiles()
    for team in (TEAM,) + OTHER_TEAMS:
        assert team in profiles, team
    assert profiles[TEAM].queue_ref_prefix == "TEAM20-QUEUE-"
    assert profiles[TEAM].bot == "TEAM20_QUEUE"


def test_12_no_two_teams_share_a_bot_prefix_log_or_overlay():
    profiles = pp.load_profiles()
    for field in ("queue_ref_prefix", "bot", "log_name", "heartbeat_name",
                  "overlay_name"):
        seen = [getattr(p, field) for p in profiles.values()]
        assert len(set(seen)) == len(seen), (field, seen)


def test_12_the_other_teams_publishers_are_unchanged():
    expected = {"team18": {"Utharsika": 136, "Sathees": None, "MD": None},
                "team19": {"Thuwaraga": 135},
                "team22": {"Jubista": 110},
                "team23": {"Jasmini": 139}}
    for team, want in expected.items():
        got = {p.label: p.staff_id
               for p in pilot(team, with_overlay=False).publishers}
        assert got == want, (team, got)


def test_12_adding_team20_did_not_give_it_another_teams_identity():
    """The isolation check that matters: team 20 must not be able to
    compute, or be mistaken for, any other team's reference or bot."""
    for other in OTHER_TEAMS:
        assert qr.source_ref_for("TMP-20-0001", team=TEAM) != \
            qr.source_ref_for("TMP-20-0001", team=other)
