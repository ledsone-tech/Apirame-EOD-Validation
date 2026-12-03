"""The clicker must BE the approved publisher, not just name them.

Policy, decided 2026-11-30: on PH teams 19/22/23 the team LEAD publishes
tasks for any member of their own team. A member does not publish.

The hole this closes: `run_queue_publisher.publisher_check` authorises
the name in the `Publisher` COLUMN, which anyone who can edit the sheet
can change. A member could type the lead's name there and publish as her.
These tests pin the second gate - the session email Apps Script captures
at click time, which nothing on the sheet can alter.

Nothing here opens a workbook or a database.
"""

from __future__ import annotations

import pytest

from collector import publisher_identity as pid

LEAD_EMAIL = "lead@example.test"
MEMBER_EMAIL = "member@example.test"
OTHER_TEAM_LEAD = "lead22@example.test"

LEAD_ID = 135
MEMBER_ID = 329
OTHER_LEAD_ID = 110

APPROVED = frozenset({LEAD_ID})


def _registry(**overrides):
    rows = [
        {"email": LEAD_EMAIL, "staff_id": LEAD_ID, "team_key": "team19",
         "confirmed": True, "basis": "confirmed bridge row"},
        {"email": MEMBER_EMAIL, "staff_id": MEMBER_ID, "team_key": "team19",
         "confirmed": True, "basis": "confirmed bridge row"},
        {"email": OTHER_TEAM_LEAD, "staff_id": OTHER_LEAD_ID,
         "team_key": "team22", "confirmed": True, "basis": "confirmed"},
    ]
    for r in rows:
        if r["email"] in overrides:
            r.update(overrides[r["email"]])
    return pid.registry_from_rows(rows)


def _check(email, *, registry=None, approved=APPROVED, cell=None,
           team="team19"):
    return pid.check(team_key=team, requester_email=email,
                     registry=registry if registry is not None else _registry(),
                     approved_staff_ids=approved,
                     publisher_cell_staff_id=cell)


# ---------------------------------------------------------------------------
# The allowed case
# ---------------------------------------------------------------------------

def test_the_lead_publishing_is_allowed():
    d = _check(LEAD_EMAIL)
    assert d.allowed
    assert d.code == pid.OK
    assert d.publisher_staff_id == LEAD_ID


def test_the_lead_may_publish_a_task_assigned_to_a_member():
    """The whole point of the chosen policy: publisher != assignee.

    This module does not look at the assignee at all - the lead may
    publish for anyone on their team, and delivery targets the assignee's
    own staff_id. A rule requiring publisher == assignee would block
    exactly the workflow that was asked for.
    """
    d = _check(LEAD_EMAIL)
    assert d.allowed
    # Nothing in the decision is derived from who the task is for.
    assert d.publisher_staff_id == LEAD_ID != MEMBER_ID


def test_the_email_is_matched_case_and_space_insensitively():
    for variant in (f"  {LEAD_EMAIL}  ", LEAD_EMAIL.upper(),
                    LEAD_EMAIL.title()):
        assert _check(variant).allowed, variant


# ---------------------------------------------------------------------------
# Impersonation - the hole being closed
# ---------------------------------------------------------------------------

def test_a_member_cannot_publish_by_typing_the_leads_name_in_the_cell():
    """THE regression this module exists for.

    `publisher_check` alone would pass: the Publisher cell resolves to
    the lead, who is approved. The session email says a member clicked.
    """
    d = _check(MEMBER_EMAIL, cell=LEAD_ID)
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER
    assert "member clicking Publish is refused" in d.reason


def test_a_member_cannot_publish_their_own_task_either():
    """Under this policy, not a self-publishing one."""
    d = _check(MEMBER_EMAIL, cell=MEMBER_ID)
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER


def test_the_lead_is_refused_when_the_cell_names_somebody_else():
    """Approved person, disagreeing record. Refused rather than resolved:
    the click and the cell disagree about who is sending the work."""
    d = _check(LEAD_EMAIL, cell=MEMBER_ID)
    assert not d.allowed
    assert d.code == pid.CELL_DISAGREES
    assert "correct the cell rather than the click" in d.reason


def test_a_matching_cell_is_accepted_and_a_missing_one_is_not_required():
    assert _check(LEAD_EMAIL, cell=LEAD_ID).allowed
    assert _check(LEAD_EMAIL, cell=None).allowed


# ---------------------------------------------------------------------------
# Identity failures - all refusals, each naming what is missing
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("empty", [None, "", "   "])
def test_no_session_identity_is_refused_never_defaulted(empty):
    """`Session.getActiveUser().getEmail()` returns '' when Apps Script
    cannot see the user. That must never read as 'allow'."""
    d = _check(empty)
    assert not d.allowed
    assert d.code == pid.NO_SESSION_IDENTITY
    assert d.publisher_staff_id is None


def test_an_unregistered_email_is_refused():
    """The state of every one of these teams today: no authoritative
    source links any of these emails to a staff_id."""
    d = _check("someone.else@example.test")
    assert not d.allowed
    assert d.code == pid.EMAIL_NOT_REGISTERED


def test_an_unconfirmed_identity_is_refused():
    """A NAME_EXACT match with `confirmed_by NULL` is a CANDIDATE. B-07:
    a name match does not authorise publishing."""
    reg = _registry(**{LEAD_EMAIL: {"confirmed": False,
                                    "basis": "NAME_EXACT, confirmed_by NULL"}})
    d = _check(LEAD_EMAIL, registry=reg)
    assert not d.allowed
    assert d.code == pid.IDENTITY_NOT_CONFIRMED
    assert "confirm the mapping first" in d.reason


def test_an_empty_registry_refuses_everybody():
    """Today's reality, and why nothing here activates anything."""
    for email in (LEAD_EMAIL, MEMBER_EMAIL, OTHER_TEAM_LEAD):
        d = _check(email, registry={})
        assert not d.allowed
        assert d.code == pid.EMAIL_NOT_REGISTERED


def test_no_approved_publisher_refuses_even_a_confirmed_lead():
    """`publishers.entries` is [] for all three teams right now."""
    d = _check(LEAD_EMAIL, approved=frozenset())
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER


# ---------------------------------------------------------------------------
# Cross-team isolation
# ---------------------------------------------------------------------------

def test_another_teams_lead_cannot_publish_into_this_queue():
    d = _check(OTHER_TEAM_LEAD)
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER
    assert "not to team19" in d.reason


def test_a_lead_approved_elsewhere_is_still_refused_here():
    """Being approved on team22 must not carry into team19 even if the
    id happens to appear in this team's approved set by mistake."""
    d = _check(OTHER_TEAM_LEAD, approved=frozenset({OTHER_LEAD_ID}))
    assert not d.allowed
    assert d.code == pid.NOT_APPROVED_PUBLISHER


# ---------------------------------------------------------------------------
# The registry builder
# ---------------------------------------------------------------------------

def test_a_duplicate_email_with_two_staff_ids_is_dropped():
    """Two people behind one login is an identity defect. Picking either
    would attribute somebody's work to the wrong person."""
    reg = pid.registry_from_rows([
        {"email": "shared@example.test", "staff_id": 1, "confirmed": True},
        {"email": "shared@example.test", "staff_id": 2, "confirmed": True},
    ])
    assert "shared@example.test" not in reg


def test_a_repeated_identical_row_is_kept():
    reg = pid.registry_from_rows([
        {"email": "a@example.test", "staff_id": 7, "confirmed": True},
        {"email": "A@EXAMPLE.TEST", "staff_id": 7, "confirmed": True},
    ])
    assert reg["a@example.test"].staff_id == 7


def test_rows_without_an_email_or_a_staff_id_are_skipped():
    reg = pid.registry_from_rows([
        {"email": "", "staff_id": 1, "confirmed": True},
        {"email": "b@example.test", "staff_id": None, "confirmed": True},
        {"staff_id": 3, "confirmed": True},
    ])
    assert reg == {}


def test_a_refusal_never_carries_a_staff_id():
    """A caller that ignored `allowed` must not find an id to use."""
    for d in (_check(None), _check("nobody@example.test"),
              _check(MEMBER_EMAIL), _check(LEAD_EMAIL, approved=frozenset())):
        assert not d.allowed
        assert d.publisher_staff_id is None
