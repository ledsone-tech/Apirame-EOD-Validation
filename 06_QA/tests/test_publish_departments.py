"""The gates that decide which departments may enrol a saved task.

The instruction was to extend automatic enrolment to all five PH teams
and every other supported department, and to leave a department DISABLED
with its exact blocker where its contract is not verified. These tests
pin that a department cannot be enabled by editing code, and that the
blocker reported is the real one.
"""

import sys
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import task_id_namespace as tn           # noqa: E402
from department_eod import publish_departments as pd     # noqa: E402


@pytest.fixture(autouse=True)
def disarmed(monkeypatch):
    """Every test starts with nothing armed, whatever the host has set."""
    for key in pd.known_departments():
        monkeypatch.delenv(pd.switch_for(key), raising=False)
    monkeypatch.delenv(pd.GLOBAL_SWITCH, raising=False)


# --- the seven departments ---------------------------------------------------

def test_every_publishing_contract_is_judged():
    """All five PH teams plus Digital Marketing and eBay. If a profile
    is added, it is judged - not silently ignored."""
    assert set(pd.known_departments()) == {
        "team18", "team19", "team20", "team22", "team23", "dm", "ebay"}


def test_the_ph_teams_come_first_and_in_team_order():
    """The page reads as the organisation does, not as ASCII does."""
    keys = pd.known_departments()
    assert keys[:5] == ("team18", "team19", "team20", "team22", "team23")


def test_every_department_has_a_label_and_a_reason():
    for key, r in pd.all_readiness().items():
        assert r.label and r.label != key, f"{key} has no human label"
        assert r.reason, f"{key} reports no reason"
        assert r.switch.startswith(pd.SWITCH_PREFIX)


# --- gate 2: the Task ID namespace ------------------------------------------

def test_a_manual_only_namespace_blocks_the_department():
    """This is the gate that actually stops six of the seven, and it is
    not a technicality: under MANUAL_ONLY the issuer writes no cell, so
    a dashboard save never gets the Task ID a request is keyed on."""
    for key in pd.known_departments():
        ns = tn.namespace(key)
        r = pd.readiness(key)
        if ns.issuing != tn.AUTOMATIC:
            assert r.state == pd.NAMESPACE_MANUAL, key
            assert r.enrollable is False
            assert ns.issuing in r.reason
            assert ns.prefix in r.reason


def test_the_blocker_names_the_namespace_and_its_approver():
    """'Not enabled' is not an answer a lead can act on. The reason has
    to say which approval is missing."""
    r = pd.readiness("team19")
    assert r.state == pd.NAMESPACE_MANUAL
    assert "TMP-19-" in r.reason
    assert "MANUAL_ONLY" in r.reason
    assert "AUTOMATIC" in r.reason


def test_only_team18_issues_automatically_today():
    """Pinned so that a namespace flipped to AUTOMATIC is a deliberate,
    reviewed change and not a quiet side effect."""
    automatic = [k for k in pd.known_departments()
                 if tn.namespace(k).issuing == tn.AUTOMATIC]
    assert automatic == ["team18"]


# --- gate 3: the department's own switch ------------------------------------

def test_an_unarmed_department_is_blocked_but_not_broken():
    r = pd.readiness("team18")
    assert r.state == pd.NOT_ARMED
    assert r.enrollable is False
    assert r.has_contract is True
    assert r.issuing == tn.AUTOMATIC
    assert pd.switch_for("team18") in r.reason


def test_arming_the_ready_department_makes_it_enrollable(monkeypatch):
    monkeypatch.setenv(pd.switch_for("team18"), "1")
    r = pd.readiness("team18")
    assert r.state == pd.READY
    assert r.enrollable is True
    assert r.blocker == ""
    assert r.bot == "TEAM18_QUEUE"
    assert r.queue_ref_prefix == "TEAM18-QUEUE-"


def test_arming_a_blocked_department_changes_nothing(monkeypatch):
    """The switch is the LAST gate. It cannot buy a capability the
    namespace approval does not give."""
    for key in ("team19", "team20", "team22", "team23", "dm", "ebay"):
        monkeypatch.setenv(pd.switch_for(key), "1")
        r = pd.readiness(key)
        assert r.armed is True, key
        assert r.enrollable is False, key
        assert r.state == pd.NAMESPACE_MANUAL, key


def test_one_departments_switch_does_not_arm_another(monkeypatch):
    monkeypatch.setenv(pd.switch_for("team18"), "1")
    assert pd.is_armed("team18") is True
    for other in ("team19", "team20", "team22", "team23", "dm", "ebay"):
        assert pd.is_armed(other) is False, other


def test_the_global_switch_arms_team18_only(monkeypatch):
    """The flag already set in production was introduced for Team 18."""
    monkeypatch.setenv(pd.GLOBAL_SWITCH, "1")
    assert pd.is_armed("team18") is True
    for other in ("team19", "team20", "team22", "team23", "dm", "ebay"):
        assert pd.is_armed(other) is False, other


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on", "On"])
def test_the_on_values(monkeypatch, value):
    monkeypatch.setenv(pd.switch_for("team18"), value)
    assert pd.is_armed("team18") is True


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "maybe",
                                   "2", " ", "none", "null"])
def test_anything_else_is_off(monkeypatch, value):
    """A flag that is ambiguous must read as off. The cost of a wrong
    'on' is a real task published without anyone approving it."""
    monkeypatch.setenv(pd.switch_for("team18"), value)
    assert pd.is_armed("team18") is False


# --- the report ---------------------------------------------------------------

def test_blockers_covers_every_department_that_is_not_ready():
    blocked = pd.blockers()
    ready = pd.enrolled_departments()
    assert set(blocked) | set(ready) == set(pd.known_departments())
    assert not (set(blocked) & set(ready)), "a department cannot be both"


def test_nothing_is_enrollable_with_nothing_armed():
    assert pd.enrolled_departments() == ()


def test_the_switch_name_is_derived_not_typed():
    assert pd.switch_for("team20") == "DEPARTMENT_EOD_ENROL_PUBLISH_TEAM20"
    assert pd.switch_for("dm") == "DEPARTMENT_EOD_ENROL_PUBLISH_DM"
    assert pd.switch_for(" Ebay ") == "DEPARTMENT_EOD_ENROL_PUBLISH_EBAY"


# --- unknown is never permission --------------------------------------------

def test_an_unknown_department_has_no_contract():
    r = pd.readiness("marketing-of-mars")
    assert r.state == pd.NO_CONTRACT
    assert r.enrollable is False
    assert "no entry" in r.reason


def test_a_namespace_that_cannot_be_read_is_not_permission(monkeypatch):
    """An unreadable namespace must not be optimistically treated as
    AUTOMATIC. Unknown is a refusal, and says so."""
    def boom(*a, **k):
        raise RuntimeError("config unreachable")
    monkeypatch.setattr(pd.tn, "namespace", boom)
    monkeypatch.setenv(pd.switch_for("team18"), "1")
    r = pd.readiness("team18")
    assert r.state == pd.UNKNOWN
    assert r.enrollable is False
    assert "not treated as permission" in r.reason


def test_a_missing_profile_module_blocks_everything(monkeypatch):
    """If the contract source is unavailable, no department is ready -
    rather than every department looking unconfigured and open."""
    monkeypatch.setattr(pd, "pp", None)
    assert pd.known_departments() == ()
    assert pd.readiness("team18").state == pd.NO_CONTRACT
