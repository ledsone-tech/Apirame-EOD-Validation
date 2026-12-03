"""Renuha Team (PH team 20), integrated 2026-12-02.

The brief asked for the same capabilities the four existing teams have.
Three of Renuha's four members turned out to use the **v3 one-screen My
Work layout**, whose sheets hold no formula at all, so the post-publish
sheet refresh the other teams rely on cannot reach them. These tests pin
that down in both directions:

* the refresh must keep REFUSING a v3 sheet (a "fix" that made it write
  there would be writing into a layout nobody here owns), and
* the refusal must stay a refusal and never be reported as a delivery.

Nothing here opens a database or writes a sheet. The v3 and v2 cell values
below were read from the live sheets on 2026-12-02, read-only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from collector import sheet_refresh as srf
from collector import team_profile as tp

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "automation"))

TEAM = "team20"

#: Renuha's own sheet (staff 114), v2. B3 carries the ph-sheet-feed URL and
#: B4 the cache-busted IMPORTDATA. Read 2026-12-02; the real feed key is
#: replaced by a placeholder of the same shape, because a feed key is a
#: secret and CONTRACT.md forbids putting one in a fixture.
V2_KEY = "0" * 32
V2_B3 = ("https://example.supabase.co/functions/v1/ph-sheet-feed"
         f"?k={V2_KEY}&v=page")
V2_B4 = '=IMPORTDATA(B3&"&r=3062")'

#: Shanthini (36), Tharshana (144) and Vaishnavi (324), v3. Their row 4 is
#: the v3 header, so B4 holds the literal word `Ref` - not a formula. A1:K60
#: on all three sheets contains NOT ONE cell beginning with `=`.
V3_B3 = V2_B3                      # the v3 sheets DO carry a feed URL in B3
V3_B4 = "Ref"

#: The v3 staff ids, as `engine_config.mywork_v3_staff_ids` listed them on
#: 2026-12-02 for this team. Recorded as data, not as a rule: that key says
#: which feed BUILDS run, and the LAYOUT was read from each sheet.
V3_STAFF = (36, 144, 324)
V2_STAFF = (114,)


def _profile():
    return tp.get_profile(TEAM)


def _registry():
    p = _profile().sources_file
    if not p.is_file():
        pytest.skip(f"{p.name} is not on this machine (it is git-ignored)")
    return json.loads(p.read_text(encoding="utf-8"))


def _pilot():
    return json.loads(_profile().config_file.read_text(encoding="utf-8"))


# -- the v3 sheets must stay refused --------------------------------------

@pytest.mark.parametrize("staff_id", V3_STAFF)
def test_a_v3_sheet_is_refused_and_never_rewritten(staff_id):
    """The one test that matters most for this team.

    `plan_refresh` decides whether B4 may be rewritten. On a v3 sheet B4 is
    the header word `Ref`. If this ever returns READY, the writer would
    overwrite a header cell in an employee's live sheet with an IMPORTDATA
    formula - destroying the column heading and delivering nothing.
    """
    plan = srf.plan_refresh(V3_B4, url_cell_value=V3_B3, feed_key=V2_KEY,
                            stamp="20261202120000")
    assert plan.state == srf.REFUSED
    assert plan.writes is False
    assert plan.new_formula is None
    assert "IMPORTDATA" in plan.reason


def test_an_empty_b4_is_refused_not_treated_as_a_fresh_sheet():
    """A blank cell is the absence of a formula, not a formula to update."""
    for blank in ("", "   ", None):
        plan = srf.plan_refresh(blank, url_cell_value=V3_B3,
                                feed_key=V2_KEY, stamp="20261202120000")
        assert plan.state == srf.REFUSED
        assert plan.writes is False


def test_the_v2_sheet_is_the_one_that_can_be_refreshed():
    """Renuha's own sheet is v2, so one member of four CAN be delivered to.

    The counterpart of the refusals above: this asserts the capability is
    real for staff 114 and not blocked by accident.
    """
    plan = srf.plan_refresh(V2_B4, url_cell_value=V2_B3, feed_key=V2_KEY,
                            stamp="20261202120000")
    assert plan.state == srf.READY
    assert plan.writes is True
    assert "20261202120000" in plan.new_formula
    #: The stamp is replaced, and nothing else about the formula moves.
    assert plan.new_formula == '=IMPORTDATA(B3&"&r=20261202120000")'


def test_a_refresh_is_refused_when_b3_carries_another_persons_feed_key():
    """TC08: another employee's sheet is never modified.

    The feed key in B3 must be the key `ph_sheet_link` gives for the
    employee whose task was published. This is the check that stops a task
    being 'delivered' against somebody else's sheet - the failure that
    cannot be spotted by reading the publisher's own log.
    """
    plan = srf.plan_refresh(V2_B4, url_cell_value=V2_B3,
                            feed_key="f" * 32,
                            stamp="20261202120000")
    assert plan.state == srf.REFUSED
    assert plan.writes is False
    assert "feed key" in plan.reason


def test_a_refresh_is_refused_when_b3_is_not_a_feed_url():
    plan = srf.plan_refresh(V2_B4,
                            url_cell_value="https://example.com/something",
                            feed_key=V2_KEY, stamp="20261202120000")
    assert plan.state == srf.REFUSED
    assert plan.writes is False


# -- the registry says what it can and cannot do -------------------------

def test_the_registry_resolves_all_four_members_with_no_unresolved():
    """4 of 4, measured. Team 23 has an unresolved member; team 20 has none,
    and that difference must not be quietly lost."""
    reg = _registry()
    assert reg["team_id"] == 20
    assert len(reg["sources"]) == 4
    assert reg["unresolved_members"] == []
    assert reg["_coverage"]["rows_expected_per_work_date"] == 4


def test_every_member_has_a_distinct_sheet_and_a_distinct_staff_id():
    """Two members sharing a sheet id would have one person's work read as
    the other's, in both directions, with nothing failing."""
    reg = _registry()
    sheets = [s["sheet_id"] for s in reg["sources"]]
    staff = [s["staff_id"] for s in reg["sources"]]
    allocs = [s["alloc_employee_id"] for s in reg["sources"]]
    assert len(set(sheets)) == len(sheets), "two members share a sheet id"
    assert len(set(staff)) == len(staff), "two members share a staff id"
    assert len(set(allocs)) == len(allocs)
    assert all(s for s in sheets)


def test_a_staff_id_is_never_confused_with_an_allocation_id():
    """staff_id 144 is Tharshana; allocation id 144 is team 19's LEAD.

    The two number spaces overlap, and this team is where they collide.
    Nothing may equate them.
    """
    reg = _registry()
    by_staff = {s["staff_id"]: s for s in reg["sources"]}
    tharshana = by_staff[144]
    assert tharshana["alloc_employee_id"] == 156
    assert tharshana["staff_user_id"] == 170
    #: and none of this team's own allocation ids is reused as a staff id
    allocs = {s["alloc_employee_id"] for s in reg["sources"]}
    assert allocs == {154, 155, 156, 157}


def test_the_registry_records_which_layout_each_member_uses():
    """The v2/v3 split is the integration's main finding, so it has to be
    written down where the next person configuring a team will see it."""
    reg = _registry()
    by_staff = {s["staff_id"]: s for s in reg["sources"]}
    for staff_id in V3_STAFF:
        assert by_staff[staff_id]["mywork_layout"] == "v3_one_screen_written"
    for staff_id in V2_STAFF:
        assert by_staff[staff_id]["mywork_layout"] == "v2_importdata"


def test_the_pilot_config_agrees_with_the_registry_about_the_blocker():
    """Two files, one answer. A disagreement here is how a blocker gets
    reported as fixed in one place and open in another."""
    pilot = _pilot()
    state = pilot["_delivery_state"]
    assert sorted(state["v3_no_formula_not_refreshable"]) == sorted(V3_STAFF)
    assert sorted(state["v2_importdata_refreshable"]) == sorted(V2_STAFF)

    reg = _registry()
    reg_v3 = sorted(s["staff_id"] for s in reg["sources"]
                    if s["mywork_layout"] == "v3_one_screen_written")
    assert reg_v3 == sorted(state["v3_no_formula_not_refreshable"])


def test_the_roster_in_the_committed_config_carries_no_employee_name():
    """CLAUDE.md forbids committing staff names. The names live only in the
    git-ignored registry; the tracked pilot config carries ids."""
    pilot = _pilot()
    for member in pilot["roster"]["members"]:
        assert "label" not in member, (
            "a staff name reached the committed pilot config")
    ids = [m["staff_id"] for m in pilot["roster"]["members"]]
    assert sorted(ids) == sorted(V3_STAFF + V2_STAFF)


# -- the team joined the ONE existing 09:00 run ---------------------------

def test_team20_is_in_the_approved_morning_run_and_adds_no_scheduler():
    """The 2026-12-02 instruction forbids a duplicate EOD scheduler.

    Renuha had to join the single approved 09:00 team list, not get a
    trigger of its own.
    """
    cfg = json.loads((ROOT / "config" / "ph_morning_run.json")
                     .read_text(encoding="utf-8"))
    keys = [t["key"] for t in cfg["teams"]]
    assert "team20" in keys
    assert len(keys) == len(set(keys))
    #: team18 stays first: its lead reads the 09:00 report every morning.
    assert keys[0] == "team18"
    #: and the exclusion that used to name team20 is gone
    assert "team20" not in (cfg.get("_excluded") or {})


def test_the_morning_run_still_states_the_quota_cost_of_a_fifth_team():
    """Five teams cannot be read inside one 60-request minute, and the
    config must keep saying so rather than implying the run is free."""
    cfg = json.loads((ROOT / "config" / "ph_morning_run.json")
                     .read_text(encoding="utf-8"))
    assert cfg.get("_fifth_team_cost")
    assert cfg.get("pacing")


def test_the_0900_installer_no_longer_refuses_team20():
    """It refused team20 by name until 2026-12-02. A leftover refusal would
    make the team un-installable for no reason anyone could find."""
    text = (ROOT / "automation" / "install_team_0900_validation_task.ps1"
            ).read_text(encoding="utf-8", errors="replace")
    assert "OUT OF SCOPE" not in text
    #: team18 is still refused: it has its own registered launcher.
    assert "team18" in text
