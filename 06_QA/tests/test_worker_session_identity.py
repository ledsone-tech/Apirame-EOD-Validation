"""The publish worker refuses a click it cannot attribute.

`publisher_identity` decides; this file checks the WORKER actually asks
it, because a gate nothing calls is not a gate. It covers
`publish_request_worker.session_identity_check` and the registry loader
behind it.

Policy, decided 2026-11-30: on PH teams 19/22/23 the team LEAD publishes
tasks for any member of their own team. The lead's identity is the Google
session email Apps Script captures at click time - never the editable
`Publisher` or `Assigned To` cell.

Nothing here opens a workbook or a database, and nothing publishes.
"""

from __future__ import annotations

import json

import pytest

import automation.publish_request_worker as worker
from collector import publish_requests as pr
from collector import publisher_identity as pid
from collector import publisher_registry as preg
from collector import task_queue as tq

LEAD_EMAIL = "lead19@example.test"
MEMBER_EMAIL = "member19@example.test"
LEAD_ID = 135
MEMBER_ID = 329


def _request(requested_by: str | None) -> pr.Request:
    return pr.Request(
        request_id="2026-11-30:REQ:TMP-19-0001:1",
        temp_ref="TMP-19-0001",
        requested_by=requested_by,
        requested_at="2026-11-30T09:00:00+05:30",
        state=pr.PUBLISH_REQUESTED,
        attempts=0, bp_ref=None, processed_at=None,
        worker_run=None, detail=None, row_hint=5,
    )


class _Pilot:
    """Just enough of a PilotConfig for `authorised_publishers`."""

    def __init__(self, publishers):
        self.publishers = publishers


def _publisher(staff_id, *, approved=True):
    return tq.Publisher(
        label="Team 19 lead",
        staff_id=staff_id,
        candidate_staff_id=None,
        resolution="test",
        approved_by="tester" if approved else None,
        approved_at="2026-11-30" if approved else None,
    )


@pytest.fixture()
def registry_file(tmp_path, monkeypatch):
    """A registry holding the lead and a member, both confirmed."""
    path = tmp_path / "ids.json"
    path.write_text(json.dumps({"entries": [
        {"email": LEAD_EMAIL, "staff_id": LEAD_ID, "team_key": "team19",
         "confirmed": True, "basis": "test"},
        {"email": MEMBER_EMAIL, "staff_id": MEMBER_ID,
         "team_key": "team19", "confirmed": True, "basis": "test"},
    ]}), encoding="utf-8")
    monkeypatch.setenv(preg.REGISTRY_ENV, str(path))
    return path


# ---------------------------------------------------------------------------
# The worker asks the question
# ---------------------------------------------------------------------------

def test_the_lead_is_allowed_through(registry_file):
    pilot = _Pilot([_publisher(LEAD_ID)])
    assert worker.session_identity_check(
        _request(LEAD_EMAIL), pilot=pilot, team="team19") is None


def test_a_member_is_refused_even_though_the_lead_is_approved(registry_file):
    """The impersonation case, at the worker.

    `rqp.publisher_check` would pass if the Publisher cell named the
    lead. The session email says a member clicked, so nothing publishes.
    """
    pilot = _Pilot([_publisher(LEAD_ID)])
    out = worker.session_identity_check(
        _request(MEMBER_EMAIL), pilot=pilot, team="team19")
    assert out is not None
    assert out.state == pr.REJECTED
    assert pid.NOT_APPROVED_PUBLISHER in out.detail


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_a_click_with_no_session_identity_is_refused(registry_file, missing):
    pilot = _Pilot([_publisher(LEAD_ID)])
    out = worker.session_identity_check(
        _request(missing), pilot=pilot, team="team19")
    assert out is not None
    assert out.state == pr.REJECTED
    assert pid.NO_SESSION_IDENTITY in out.detail


def test_an_unregistered_email_is_refused(registry_file):
    pilot = _Pilot([_publisher(LEAD_ID)])
    out = worker.session_identity_check(
        _request("stranger@example.test"), pilot=pilot, team="team19")
    assert out is not None
    assert pid.EMAIL_NOT_REGISTERED in out.detail


def test_no_registry_at_all_refuses_the_lead(tmp_path, monkeypatch):
    """Today's state for teams 22 and 23. A missing registry is not an
    error, and it is not permission either."""
    monkeypatch.setenv(preg.REGISTRY_ENV, str(tmp_path / "absent.json"))
    pilot = _Pilot([_publisher(LEAD_ID)])
    out = worker.session_identity_check(
        _request(LEAD_EMAIL), pilot=pilot, team="team19")
    assert out is not None
    assert pid.EMAIL_NOT_REGISTERED in out.detail


def test_an_unapproved_publisher_is_refused_even_with_an_identity(
        registry_file):
    """`publishers.entries` is empty for all three teams right now, so
    this is the live case: identity confirmed, publishing still shut."""
    out = worker.session_identity_check(
        _request(LEAD_EMAIL), pilot=_Pilot([]), team="team19")
    assert out is not None
    assert pid.NOT_APPROVED_PUBLISHER in out.detail


def test_a_named_but_unapproved_publisher_is_refused(registry_file):
    """An entry with no approved_by is not authorised, however it is
    written. `Publisher.authorised` demands both."""
    out = worker.session_identity_check(
        _request(LEAD_EMAIL),
        pilot=_Pilot([_publisher(LEAD_ID, approved=False)]),
        team="team19")
    assert out is not None
    assert pid.NOT_APPROVED_PUBLISHER in out.detail


def test_team18_skips_this_gate_entirely(registry_file):
    """Team 18's authorisation is unchanged. It has no identity
    registry, and applying this gate would refuse every click."""
    pilot = _Pilot([_publisher(LEAD_ID)])
    assert worker.session_identity_check(
        _request(None), pilot=pilot, team="team18") is None
    assert worker.session_identity_check(
        _request("anyone@example.test"), pilot=pilot,
        team="team18") is None


# ---------------------------------------------------------------------------
# The registry loader
# ---------------------------------------------------------------------------

def test_the_registry_is_scoped_to_one_team(tmp_path, monkeypatch):
    """A team 19 worker must not authorise on a team 22 entry."""
    path = tmp_path / "ids.json"
    path.write_text(json.dumps({"entries": [
        {"email": LEAD_EMAIL, "staff_id": LEAD_ID, "team_key": "team19",
         "confirmed": True},
        {"email": "lead22@example.test", "staff_id": 110,
         "team_key": "team22", "confirmed": True},
    ]}), encoding="utf-8")
    monkeypatch.setenv(preg.REGISTRY_ENV, str(path))
    assert set(preg.load(team_key="team19")) == {LEAD_EMAIL}
    assert set(preg.load(team_key="team22")) == {"lead22@example.test"}
    assert len(preg.load()) == 2


def test_a_missing_registry_is_empty_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setenv(preg.REGISTRY_ENV, str(tmp_path / "nope.json"))
    assert preg.load() == {}


def test_a_corrupt_registry_raises_rather_than_reading_as_empty(
        tmp_path, monkeypatch):
    """Treating unreadable identity data as 'no identities' would turn a
    mistake into a refusal that looks like policy."""
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv(preg.REGISTRY_ENV, str(path))
    with pytest.raises(preg.PublisherRegistryError):
        preg.load()


def test_an_unconfirmed_entry_is_loaded_and_then_refused(
        tmp_path, monkeypatch):
    """Visible rather than absent, so a reviewer can see who is waiting -
    and still refused by publisher_identity."""
    path = tmp_path / "ids.json"
    path.write_text(json.dumps({"entries": [
        {"email": LEAD_EMAIL, "staff_id": LEAD_ID, "team_key": "team19",
         "confirmed": False, "basis": "NAME_EXACT, confirmed_by NULL"},
    ]}), encoding="utf-8")
    monkeypatch.setenv(preg.REGISTRY_ENV, str(path))
    assert LEAD_EMAIL in preg.load(team_key="team19")
    out = worker.session_identity_check(
        _request(LEAD_EMAIL), pilot=_Pilot([_publisher(LEAD_ID)]),
        team="team19")
    assert out is not None
    assert pid.IDENTITY_NOT_CONFIRMED in out.detail


def test_describe_never_returns_a_full_address(tmp_path, monkeypatch):
    """A status output must be safe to paste into a ticket or a log."""
    path = tmp_path / "ids.json"
    path.write_text(json.dumps({"entries": [
        {"email": "verylonglocalpart@example.test", "staff_id": 1,
         "team_key": "team19", "confirmed": True},
    ]}), encoding="utf-8")
    monkeypatch.setenv(preg.REGISTRY_ENV, str(path))
    blob = json.dumps(preg.describe())
    assert "verylonglocalpart" not in blob
    assert "ve***@example.test" in blob
    assert "staff 1" in blob


def test_describe_on_a_missing_registry_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv(preg.REGISTRY_ENV, str(tmp_path / "absent.json"))
    got = preg.describe()
    assert got["present"] is False
    assert got["entries"] == 0
