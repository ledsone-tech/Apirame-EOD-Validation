"""Reading the third gate before spending a Task ID on it.

TMP-22-0001 is why this exists. The Team 22 worker submitted it at 14:44
on 2026-12-01; `KIND:GENERAL` had been shut at 14:40 by FailureCatch,
after a 14:38 self-test failure. The post, BP-690381, was created, closed
in the same instant, and never routed to Ilakkiya - and a held post
spends its `source_ref` permanently, so TMP-22-0001 can never be
published again under that reference.

`task_delivery.preflight` did not catch it: it mirrors MD-094 and MD-067,
and this is a third check (R-087) with a property neither of those has -
it changes every fifteen minutes. Nothing in the repository read
`send_permit` at all.
"""

from __future__ import annotations

import pytest

from collector import send_permit as sp


def permit(scope, state, **over):
    row = {"scope": scope, "state": state, "reason": "",
           "changed_by": "FailureCatch", "changed_at": "2026-12-01 14:40"}
    row.update(over)
    return row


# -- which scopes a task falls in --------------------------------------

def test_no_kind_rule_match_is_general():
    """The task kind comes from the title alone. "Create New Listing For
    Conduits" matched no enabled rule, which is why BP-690381 was held
    under KIND:GENERAL and not KIND:LISTING_CONTENT."""
    assert sp.scopes_for([]) == ["KIND:GENERAL"]
    assert sp.scopes_for(None) == ["KIND:GENERAL"]


def test_a_matched_kind_replaces_general():
    assert sp.scopes_for(["PPC"]) == ["KIND:PPC"]


def test_every_matched_kind_is_checked():
    """A title can match more than one rule, and the task is only safe if
    every door it falls under is open."""
    assert sp.scopes_for(["LISTING_CONTENT", "PPC"]) == [
        "KIND:LISTING_CONTENT", "KIND:PPC"]


def test_the_owner_bot_scope_is_added_when_given():
    assert sp.scopes_for(["PPC"], "TEAM22_QUEUE") == [
        "KIND:PPC", "BOT:TEAM22_QUEUE"]
    assert sp.scopes_for(["PPC"], "   ") == ["KIND:PPC"]


def test_blank_kind_names_are_ignored():
    assert sp.scopes_for(["", "  ", None]) == ["KIND:GENERAL"]


# -- the verdict -------------------------------------------------------

def test_an_open_scope_may_submit():
    ok, why = sp.verdict([permit("KIND:GENERAL", "OPEN")], ["KIND:GENERAL"])
    assert ok and why == ""


def test_the_real_closure_refuses_and_says_who_shut_it():
    """The exact row that held BP-690381."""
    rows = [permit("KIND:GENERAL", "CLOSED",
                   reason="SELFTEST FAIL 01 Dec 14:38 SL "
                          "(RECHECK_AFTER_FAIL): LPT-032-N1, LPT-032-V1, "
                          "LPT-043-V2.")]
    ok, why = sp.verdict(rows, ["KIND:GENERAL"])
    assert not ok
    assert "KIND:GENERAL" in why
    assert "CLOSED" in why
    assert "FailureCatch" in why
    assert "LPT-032-N1" in why


def test_one_shut_door_among_several_refuses_the_whole_task():
    rows = [permit("KIND:PPC", "OPEN"),
            permit("KIND:LISTING_CONTENT", "CLOSED")]
    ok, why = sp.verdict(rows, ["KIND:LISTING_CONTENT", "KIND:PPC"])
    assert not ok
    assert "KIND:LISTING_CONTENT" in why


def test_a_missing_kind_row_is_fail_closed():
    """The gate treats an unknown task-kind door as shut. Being cheerful
    here would put us straight back to spending ids on posts that are
    held on arrival."""
    ok, why = sp.verdict([], ["KIND:GENERAL"])
    assert not ok
    assert "no row" in why


def test_a_missing_bot_row_is_harmless():
    """Asymmetric on purpose, and taken from the gate's body: a `BOT:`
    scope is checked only when a CLOSED row exists for it. The absent
    BOT:TEAM22_QUEUE row has never held anything."""
    ok, why = sp.verdict([permit("KIND:PPC", "OPEN")],
                         ["KIND:PPC", "BOT:TEAM22_QUEUE"])
    assert ok, why


def test_a_closed_bot_row_does_refuse():
    rows = [permit("KIND:PPC", "OPEN"),
            permit("BOT:TEAM22_QUEUE", "CLOSED")]
    ok, why = sp.verdict(rows, ["KIND:PPC", "BOT:TEAM22_QUEUE"])
    assert not ok
    assert "BOT:TEAM22_QUEUE" in why


@pytest.mark.parametrize("state", ["closed", "CLOSED", "Closed", "",
                                   "PAUSED", None])
def test_anything_that_is_not_exactly_open_refuses(state):
    """Fail-closed on an unrecognised state too: a new state nobody has
    taught this module about must not read as permission."""
    ok, _ = sp.verdict([permit("KIND:GENERAL", state)], ["KIND:GENERAL"])
    assert not ok


def test_open_is_case_insensitive_but_must_be_the_word():
    ok, _ = sp.verdict([permit("KIND:GENERAL", "open")], ["KIND:GENERAL"])
    assert ok


# -- the board hand-off ------------------------------------------------

class Board:
    def __init__(self, kinds, permits):
        self._kinds, self._permits = kinds, permits
        self.asked_text = None
        self.asked_scopes = None

    def task_kinds_for(self, text):
        self.asked_text = text
        return self._kinds

    def send_permits(self, scopes):
        self.asked_scopes = list(scopes)
        return self._permits


def test_check_asks_with_the_tasks_own_text_and_scopes():
    b = Board(["PPC"], [permit("KIND:PPC", "OPEN")])
    ok, _ = sp.check(b, text="pause the ppc campaigns",
                     owner_bot="TEAM22_QUEUE")
    assert ok
    assert b.asked_text == "pause the ppc campaigns"
    assert b.asked_scopes == ["KIND:PPC", "BOT:TEAM22_QUEUE"]


def test_check_refuses_on_the_real_closure():
    b = Board([], [permit("KIND:GENERAL", "CLOSED")])
    ok, why = sp.check(b, text="Create New Listing For Conduits")
    assert not ok
    assert "KIND:GENERAL" in why


def test_a_board_that_cannot_answer_does_not_block_the_run():
    """This check exists to PREVENT a submission. A fixture board, or a
    dry run with no connection, must not have it turn into the thing
    that stops a run it cannot speak about."""
    class Mute:
        pass
    ok, why = sp.check(Mute(), text="anything")
    assert ok and why == ""
