"""The `Assigned To` dropdown must offer this team's members and nobody
else - and must never offer a name the publisher would refuse.

Every name here is INVENTED. CLAUDE.md forbids committing staff names,
and the real rosters change; what is pinned is the BEHAVIOUR.

The defect being pinned, measured live on 2026-12-03: Renuha Team's queue
offered team 18's five names. All five resolved
`UNRESOLVED_NAME_NOT_ON_THIS_TEAM`, so `staff_id` was None, so
`run_queue_publisher` refused every row and the task reached nobody's My
Work sheet.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_assignee as qa                # noqa: E402
import set_queue_assignee_dropdown as sd                  # noqa: E402


OURS = {"team_id": 90, "sources": [
    {"staff_id": 501, "employee": "Mira Vale"},
    {"staff_id": 502, "employee": "Tomas Reed"},
]}
THEIRS = ["Kerrin Hale", "Dov Astra"]


def resolver(registry=OURS, key="ours"):
    return qa.Resolver(qa.members_from_sources(registry, key),
                       {}, team_key=key)


def test_another_teams_names_are_all_reported_unresolvable():
    """The exact team 20 shape: every offered option resolves to nobody."""
    assert sd.unresolvable(THEIRS, resolver()) == THEIRS


def test_our_own_roster_spellings_all_resolve():
    ours = [m.employee for m in resolver().members]
    assert ours == ["Mira Vale", "Tomas Reed"]
    assert sd.unresolvable(ours, resolver()) == []


def test_a_different_spelling_of_a_real_member_is_unresolvable():
    """`Abinaya` for `Abinayaa` is not a near miss to be papered over."""
    assert sd.unresolvable(["Mira Vail"], resolver()) == ["Mira Vail"]


def test_an_ambiguous_name_is_never_offered():
    """Two members normalising the same resolve to nobody, so the list
    they would both answer to must not be offered."""
    twins = {"team_id": 91, "sources": [
        {"staff_id": 601, "employee": "Sam Ray"},
        {"staff_id": 602, "employee": "sam  ray"},
    ]}
    r = resolver(twins, "twins")
    assert sd.unresolvable(["Sam Ray"], r) == ["Sam Ray"]


def test_a_member_with_no_staff_id_is_not_a_roster_entry():
    """`unresolved_members` is a blocker to print, not a name to offer:
    no `ph_holder_staff_map` row means no staff_id to deliver to."""
    reg = dict(OURS, unresolved_members=[
        {"reason": "no ph_holder_staff_map row for ph_staff_user_id 999"}])
    names = [m.employee for m in
             qa.members_from_sources(reg, "ours")]
    assert "999" not in " ".join(names)
    assert len(names) == 2


def test_blank_and_missing_names_are_unresolvable():
    assert sd.unresolvable(["", "   ", None], resolver()) == ["", "   ", None]


def test_input_message_says_why_a_wrong_name_costs_the_task():
    msg = sd.input_message("ours", ["Mira Vale", "Tomas Reed"])
    assert "My Work" in msg
    assert "staff_id" in msg
    # It must not name a lead or imply the list grants permission.
    assert "publisher resolves against" in msg


def test_the_alias_file_is_the_one_the_checkpoint_reads():
    """A dropdown computed against different aliases than the reader uses
    is the drift this script exists to remove."""
    import run_three_source_checkpoint as rtsc
    assert sd.ALIAS_FILE == rtsc.ALIAS_FILE
