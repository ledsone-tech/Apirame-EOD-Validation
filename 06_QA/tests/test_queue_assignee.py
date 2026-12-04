"""Name-based resolution of a Central Task Queue row's assignee.

Every name here is INVENTED. CLAUDE.md forbids committing staff names,
and a test that pins a real roster would also break the moment somebody
joins or leaves. The real spellings live in the git-ignored
`config/queue_assignee_aliases.json`; what is pinned here is the
BEHAVIOUR those spellings need.

The shapes under test are the four the brief names - duplicate names,
missing names, spelling differences and cross-team assignments - plus the
three rules that make the rest safe: never fuzzy, never the first of
several, and never a fallback to the employee being processed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import queue_assignee as qa                # noqa: E402
from collector import source_reconcile as sr              # noqa: E402


# ---------------------------------------------------------------------------
# fixtures: two invented teams
# ---------------------------------------------------------------------------

def registry(entries, team_id=90):
    return {"team_id": team_id,
            "sources": [dict(e) for e in entries]}


ALPHA = registry([
    {"staff_id": 501, "employee": "Mira Vale", "alloc_employee_id": 1,
     "staff_user_id": 11, "mapping_state": "VERIFIED_3_SOURCES",
     "mapping_confirmed": False},
    {"staff_id": 502, "employee": "Ori Blake", "alloc_employee_id": 2,
     "staff_user_id": 12, "mapping_state": "VERIFIED_3_SOURCES"},
    {"staff_id": 503, "employee": "SURNAME GIVENNAME",
     "alloc_employee_id": 3, "staff_user_id": 13},
], team_id=90)

#: `Vale` is a strict substring of `Valentine`, and they are on DIFFERENT
#: teams. This mirrors a real pair in the live roster and is the reason
#: there is no substring or near-match rule anywhere in the module.
BETA = registry([
    {"staff_id": 601, "employee": "Valentine", "alloc_employee_id": 4,
     "staff_user_id": 14},
    {"staff_id": 602, "employee": "Ori Blake", "alloc_employee_id": 5,
     "staff_user_id": 15},
], team_id=91)


def alpha(aliases=None):
    return qa.Resolver(qa.members_from_sources(ALPHA, "alpha"),
                       aliases or {}, team_key="alpha")


def beta(aliases=None):
    return qa.Resolver(qa.members_from_sources(BETA, "beta"),
                       aliases or {}, team_key="beta")


# ---------------------------------------------------------------------------
# normalisation: what may differ, and what may not
# ---------------------------------------------------------------------------

def test_case_and_whitespace_are_the_same_person():
    """The live queue holds one name in two cases on the same tab."""
    assert qa.normalise("  mira   VALE ") == qa.normalise("Mira Vale")
    assert alpha().resolve("mira vale").staff_id == 501
    assert alpha().resolve("  MIRA  VALE  ").staff_id == 501


def test_exotic_spaces_and_composition_are_the_same_person():
    assert qa.normalise("Mira Vale") == qa.normalise("Mira Vale")
    assert qa.normalise("Mira​Vale") == qa.normalise("MiraVale")
    #: NFKC folds a compatibility form onto its plain equivalent.
    assert qa.normalise("ﬁn") == qa.normalise("fin")


def test_punctuation_is_NOT_stripped():
    """`X (Jaf)` and `X Jaffna` are not the same string.

    Stripping punctuation would turn an abbreviation into a bare given
    name, and a bare given name is exactly what collides across teams.
    A real abbreviation is declared as an alias by a human instead.
    """
    assert qa.normalise("Ori (Bl)") != qa.normalise("Ori Blake")
    assert alpha().resolve("Ori (Bl)").state == qa.NOT_ON_TEAM


def test_normalise_survives_none_and_junk():
    assert qa.normalise(None) == ""
    assert qa.normalise("") == ""
    assert qa.normalise("   ") == ""
    assert qa.normalise(12345) == "12345"


# ---------------------------------------------------------------------------
# the four shapes the brief names
# ---------------------------------------------------------------------------

def test_missing_name_resolves_to_NOBODY_not_to_the_current_employee():
    """Requirement 6 and 7, the defect itself."""
    found = alpha().resolve("")
    assert found.state == qa.NO_NAME
    assert found.staff_id is None
    assert found.member is None
    assert found.cell == qa.NOT_VERIFIABLE
    assert alpha().resolve(None).state == qa.NO_NAME
    assert alpha().resolve("   ").state == qa.NO_NAME


def test_duplicate_names_are_AMBIGUOUS_and_never_the_first_match():
    """Requirement 8. Two real people, one spelling, no winner."""
    twins = registry([
        {"staff_id": 701, "employee": "Sam Tern"},
        {"staff_id": 702, "employee": "sam  tern"},     # same normalised
        {"staff_id": 703, "employee": "Other Person"},
    ])
    r = qa.Resolver(qa.members_from_sources(twins, "twins"),
                    team_key="twins")
    assert len(r.duplicate_names) == 1
    found = r.resolve("Sam Tern")
    assert found.state == qa.AMBIGUOUS
    assert found.staff_id is None
    assert found.cell == qa.NOT_VERIFIABLE
    #: both candidates are reported, so a human can tell them apart
    assert {m.staff_id for m in found.candidates} == {701, 702}
    #: the unambiguous member of the same roster still resolves
    assert r.resolve("Other Person").staff_id == 703


def test_spelling_difference_needs_a_declared_alias():
    """Requirement 1-4. Unmatched is reported, never guessed."""
    assert alpha().resolve("Givenname Surname").state == qa.NOT_ON_TEAM
    r = alpha({qa.normalise("Givenname Surname"): 503})
    found = r.resolve("Givenname Surname")
    assert found.staff_id == 503
    assert found.via_alias is True
    assert "alias" in found.note()


def test_cross_team_assignment_does_not_resolve():
    """Requirement 3 and 5: name AND team together.

    The same spelling exists on both teams, so each resolver must answer
    with ITS OWN member - and a name belonging only to the other team
    must not resolve at all.
    """
    assert alpha().resolve("Ori Blake").staff_id == 502
    assert beta().resolve("Ori Blake").staff_id == 602
    #: alpha has nobody called Valentine
    found = alpha().resolve("Valentine")
    assert found.state == qa.NOT_ON_TEAM
    assert found.staff_id is None
    #: and beta has nobody called Mira Vale
    assert beta().resolve("Mira Vale").state == qa.NOT_ON_TEAM


def test_a_substring_of_another_teams_name_never_matches():
    """The reason there is no fuzzy rule, in one assertion.

    `Vale` is a strict substring of `Valentine` and they are different
    people on different teams. Any prefix, substring or edit-distance
    rule would swap them.
    """
    assert "vale" in qa.normalise("Valentine")
    assert beta().resolve("Vale").state == qa.NOT_ON_TEAM
    assert beta().resolve("Mira Vale").state == qa.NOT_ON_TEAM
    assert alpha().resolve("Valentine").state == qa.NOT_ON_TEAM


# ---------------------------------------------------------------------------
# aliases cannot be used to smuggle in a guess
# ---------------------------------------------------------------------------

def test_an_alias_pointing_off_team_is_refused_not_obeyed():
    r = alpha({qa.normalise("Someone Else"): 601})      # 601 is on beta
    assert 601 not in r.by_staff_id
    assert r.bad_aliases == {qa.normalise("Someone Else"): 601}
    found = r.resolve("Someone Else")
    assert found.state == qa.NOT_ON_TEAM
    assert found.staff_id is None
    assert "not on" in found.detail


def test_an_alias_cannot_override_a_real_roster_name():
    """The roster wins: an alias only fills a gap, never redirects."""
    r = alpha({qa.normalise("Mira Vale"): 502})
    assert r.resolve("Mira Vale").staff_id == 501
    assert r.resolve("Mira Vale").via_alias is False


def test_aliases_load_from_file_keyed_to_staff_id(tmp_path):
    blob = {"teams": {"alpha": {"aliases": {"Given Sur": 503,
                                            "Nobody": None}}}}
    path = tmp_path / "aliases.json"
    path.write_text(json.dumps(blob), encoding="utf-8")
    got = qa.load_aliases(path, "alpha")
    assert got == {qa.normalise("Given Sur"): 503}
    assert qa.load_aliases(path, "beta") == {}
    assert qa.load_aliases(tmp_path / "absent.json", "alpha") == {}
    assert qa.load_aliases(None, "alpha") == {}


def test_the_committed_example_file_names_nobody_real():
    """It is a template, so its ids must be obviously fake."""
    path = ROOT / "config" / "queue_assignee_aliases.example.json"
    blob = json.loads(path.read_text(encoding="utf-8"))
    ids = [sid for team in blob["teams"].values()
           for sid in (team.get("aliases") or {}).values()]
    assert ids, "the example should show at least one alias"
    assert all(sid >= 9000 for sid in ids), ids
    assert set(blob["teams"]) == {"team18", "team19", "team20",
                                  "team22", "team23"}


# ---------------------------------------------------------------------------
# ids are a check, never the key (requirement 10)
# ---------------------------------------------------------------------------

def test_a_matching_row_id_leaves_the_resolution_alone():
    r = alpha()
    found = r.resolve("Mira Vale")
    assert r.verify_against_roster(found, 501) is found
    assert r.verify_against_roster(found, None) is found
    assert r.verify_against_roster(found, "") is found


def test_a_conflicting_row_id_downgrades_rather_than_picking_a_side():
    r = alpha()
    found = r.verify_against_roster(r.resolve("Mira Vale"), 502)
    assert found.state == qa.ID_CONFLICT
    assert found.staff_id is None
    assert "neither is trusted" in found.detail


def test_a_nonsense_row_id_is_a_conflict_not_an_exception():
    r = alpha()
    found = r.verify_against_roster(r.resolve("Mira Vale"), "not-a-number")
    assert found.state == qa.ID_CONFLICT
    assert found.staff_id is None


def test_verification_never_rescues_an_unresolved_name():
    r = alpha()
    found = r.verify_against_roster(r.resolve(""), 501)
    assert found.state == qa.NO_NAME
    assert found.staff_id is None


# ---------------------------------------------------------------------------
# the roster itself
# ---------------------------------------------------------------------------

def test_unresolved_members_are_not_roster_entries():
    """A person with no staff id gets no staff id here either.

    Two real teams carry an `unresolved_members` entry whose `staff_id`
    is null because no bridge row exists. Giving them one by name is the
    guess this module refuses.
    """
    reg = {"team_id": 92,
           "sources": [{"staff_id": 801, "employee": "Known"},
                       {"staff_id": None, "employee": "Unmapped"},
                       {"employee": "No Id At All"},
                       {"staff_id": 802, "employee": ""}],
           "unresolved_members": [{"alloc_name": "Unmapped",
                                   "staff_id": None}]}
    members = qa.members_from_sources(reg, "t")
    assert [m.staff_id for m in members] == [801]
    r = qa.Resolver(members, team_key="t")
    assert r.resolve("Unmapped").state == qa.NOT_ON_TEAM
    assert r.resolve("No Id At All").state == qa.NOT_ON_TEAM


def test_states_are_pinned_and_resolution_is_the_only_success():
    assert qa.STATES == (qa.RESOLVED, qa.NO_NAME, qa.NOT_ON_TEAM,
                         qa.AMBIGUOUS, qa.ID_CONFLICT)
    #: with no member attached, NO state counts as resolved
    for state in qa.STATES:
        assert qa.Assignment("x", state).is_resolved is False
        assert qa.Assignment("x", state).staff_id is None
    #: RESOLVED without a member is still not resolved
    assert qa.Assignment("x", qa.RESOLVED).is_resolved is False
    assert qa.Assignment("x", qa.RESOLVED).staff_id is None


# ---------------------------------------------------------------------------
# reconcile: the fallback that caused the incident must stay gone
# ---------------------------------------------------------------------------

def test_reconcile_never_attributes_a_queue_row_to_the_passed_employee():
    """Requirement 7, pinned.

    `reconcile(staff_id=...)` is the employee being processed. A queue
    row that resolved to nobody must come back owned by nobody.
    """
    rows = [{"bp_ref": "BP-111", "task_id": "T-1", "title": "a",
             "staff_id": None}]
    tasks = sr.reconcile(board_tasks=None, queue_rows=rows,
                         register_tasks=None, staff_id=999)
    assert len(tasks) == 1
    assert tasks[0].staff_id is None, (
        "a queue row with no resolved assignee was attributed to the "
        "employee being processed - the BP-479516 defect")


def test_reconcile_keeps_a_resolved_queue_rows_own_owner():
    rows = [{"bp_ref": "BP-222", "task_id": "T-2", "title": "b",
             "staff_id": 501}]
    tasks = sr.reconcile(board_tasks=None, queue_rows=rows,
                         register_tasks=None, staff_id=999)
    assert tasks[0].staff_id == 501


def test_reconcile_draft_rows_also_lose_the_fallback():
    """The `task_id`-only branch had the same default."""
    rows = [{"bp_ref": "", "task_id": "T-3", "title": "c",
             "staff_id": None}]
    tasks = sr.reconcile(board_tasks=None, queue_rows=rows,
                         register_tasks=None, staff_id=999)
    assert tasks[0].staff_id is None


def test_the_fallback_string_is_absent_from_the_source():
    """Cheap, blunt, and it would have caught the original bug."""
    body = (ROOT / "04_Build" / "collector"
            / "source_reconcile.py").read_text(encoding="utf-8")
    assert 'row.get("staff_id", staff_id)' not in body
    assert body.count('staff_id=row.get("staff_id")') == 3


# ---------------------------------------------------------------------------
# the checkpoint wiring
# ---------------------------------------------------------------------------

def _checkpoint():
    import importlib.util
    sys.path.insert(0, str(ROOT / "automation"))
    spec = importlib.util.spec_from_file_location(
        "rtsc_test", ROOT / "automation" / "run_three_source_checkpoint.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["rtsc_test"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_the_per_employee_filter_is_by_resolved_id_not_by_non_emptiness():
    body = (ROOT / "automation"
            / "run_three_source_checkpoint.py").read_text(encoding="utf-8")
    assert 'if q.get("assigned_to", "").strip()' not in body, (
        "the fan-out filter is back: every employee would receive every "
        "queue row")
    assert 'q.get("staff_id") is not None' in body


def test_the_queue_is_read_from_the_teams_own_workbook():
    """The root cause: `rlc.DELIVERY` was never rebound."""
    body = (ROOT / "automation"
            / "run_three_source_checkpoint.py").read_text(encoding="utf-8")
    i = body.index("import run_live_checkpoint as rlc")
    j = body.index("sid = rlc.operational_sheet_id()", i)
    between = body[i:j]
    assert "rlc.set_team(TEAM_KEY)" in between, (
        "set_team must be called before operational_sheet_id, or the "
        "queue is read from team 18's workbook for every team")
    assert "_own_spreadsheet_id()" in body


def test_resolve_assignees_marks_rather_than_drops_or_reassigns():
    mod = _checkpoint()
    mod.QUEUE_RESOLVER = alpha()
    out: dict = {}
    rows = mod._resolve_assignees([
        {"assigned_to": "Mira Vale", "bp_ref": "BP-1"},
        {"assigned_to": "", "bp_ref": "BP-2"},
        {"assigned_to": "Valentine", "bp_ref": "BP-3"},
    ], out)
    assert len(rows) == 3, "a row must never be dropped"
    assert rows[0]["staff_id"] == 501
    assert rows[1]["staff_id"] is None
    assert rows[2]["staff_id"] is None
    assert rows[1]["assignee_state"] == qa.NO_NAME
    assert rows[2]["assignee_state"] == qa.NOT_ON_TEAM
    assert [r["bp_ref"] for r in out["queue_unresolved"]] == ["BP-2", "BP-3"]


def test_no_roster_means_nobody_owns_anything():
    mod = _checkpoint()
    mod.QUEUE_RESOLVER = None
    out: dict = {}
    rows = mod._resolve_assignees(
        [{"assigned_to": "Mira Vale", "bp_ref": "BP-9"}], out)
    assert rows[0]["staff_id"] is None
    assert out["queue_unresolved"] == rows


def test_duplicate_names_and_bad_aliases_reach_the_run_output():
    mod = _checkpoint()
    twins = registry([{"staff_id": 701, "employee": "Sam Tern"},
                      {"staff_id": 702, "employee": "sam tern"}])
    mod.QUEUE_RESOLVER = qa.Resolver(
        qa.members_from_sources(twins, "twins"),
        {qa.normalise("Ghost"): 999}, team_key="twins")
    out: dict = {}
    mod._resolve_assignees([{"assigned_to": "Sam Tern"}], out)
    assert out["queue_duplicate_names"]
    assert out["queue_bad_aliases"] == {qa.normalise("Ghost"): 999}


# ---------------------------------------------------------------------------
# the validation column must not judge an unattributed task
# ---------------------------------------------------------------------------

def test_an_unresolved_assignee_is_never_compared_with_anybodys_eod():
    """Two unresolved sides must not resolve to each other.

    A queue row that matched no roster name now has `staff_id = None`.
    Two real teams also carry an employee whose `staff_id` is None,
    because no identity bridge row exists for them. The card filter is
    `c.staff_id == task.staff_id`, so without a guard those two Nones
    would match and the sheet would carry a verdict about a person the
    task was never assigned to.
    """
    from collector import eod_task_validation as etv

    task = etv.AssignedTask(bp_ref="BP-555", staff_id=None,
                            work_date="2026-12-03", title="x 313160284749")
    nobody = etv.EodCard(row_id=1, staff_id=None, work_date="2026-12-03",
                         description="worked on 313160284749")
    verdict = etv.classify(task, [nobody])
    assert verdict.status == etv.REVIEW
    assert "not resolved" in verdict.reason
    assert verdict.cards == ()
    #: and it is still REVIEW when the window has closed
    assert etv.classify(task, [nobody], window_open=False).status == \
        etv.REVIEW
    #: a source failure still outranks it
    assert etv.classify(task, [nobody],
                        register_health="UNAVAILABLE").status == \
        etv.SOURCE_ERROR


def test_a_resolved_assignee_is_still_compared_normally():
    from collector import eod_task_validation as etv

    task = etv.AssignedTask(bp_ref="BP-556", staff_id=501,
                            work_date="2026-12-03", title="x")
    card = etv.EodCard(row_id=2, staff_id=501, work_date="2026-12-03",
                       description="BP-556 done")
    assert etv.classify(task, [card]).status == etv.MATCH


def test_an_employee_with_no_staff_id_receives_no_queue_rows():
    """`sid` is None for an unresolved member, and None is not a key.

    Two real teams carry such a person. The filter must not call
    `int(None)` (it did, and crashed both teams' runs) and must not
    match them against a queue row that also resolved to None.
    """
    body = (ROOT / "automation"
            / "run_three_source_checkpoint.py").read_text(encoding="utf-8")
    i = body.index("mine_queue = [q for q in")
    #: the comprehension spans several lines, and `(queue_rows or [])`
    #: contains a `]` of its own - so take a window, not the next bracket
    expr = "".join(body[i:].splitlines(True)[:5])
    assert "sid is not None" in expr, (
        "an unresolved employee would be compared with int(None)")
    #: and the two Nones must not be allowed to match each other
    assert 'q.get("staff_id") is not None' in expr


# ---------------------------------------------------------------------------
# EOD Summary column 25: a count of the task verdicts, never a score
# ---------------------------------------------------------------------------

def test_the_summary_gained_exactly_one_column_at_the_right_hand_end():
    from collector import three_source_report as tsr
    H = tsr.EOD_SUMMARY_EMPLOYEE_HEADERS
    assert len(H) == 25
    assert H[-1] == "Assigned Task Reconciliation"
    #: the twenty-four that were there keep their positions
    assert H[:24] == (
        "Employee Key", "Work Date", "Employee Name", "Canonical Staff ID",
        "EOD Submission Status", "Submitted At (Asia/Colombo)",
        "Timeliness", "Assigned Task Count", "EOD Work Card Count",
        "Claimed Done", "In Progress", "Blocked",
        "System Closed / Excluded", "Work Categories",
        "Accounts / Marketplaces", "Total Reported Hours",
        "Task IDs / SKU / Listing References", "Work Summary",
        "Proof Provided Count", "Missing Proof Count",
        "Evidence Verification", "Validation Result",
        "Exact Validation Reason", "Details Link")


def test_the_cell_is_two_way_match_or_not_match():
    from collector import eod_employee_summary as ees
    from collector import eod_task_validation as etv

    got = ees.task_reconciliation({etv.MATCH: 2, etv.REVIEW: 13})
    assert got == "MATCH 2 / NOT MATCH 13"
    #: the two numbers account for every assigned task, so a lead never
    #: has to work out what the remainder was
    assert 2 + 13 == 15
    #: no ratio, no percentage, no third word
    assert "%" not in got
    assert etv.REVIEW not in got
    assert etv.MISMATCH not in got


def test_everything_not_matched_counts_as_NOT_MATCH_including_review():
    """REVIEW folds into NOT MATCH - requested, and its cost is noted."""
    from collector import eod_employee_summary as ees
    from collector import eod_task_validation as etv

    assert ees.task_reconciliation(
        {etv.MATCH: 1, etv.MISMATCH: 1, etv.REVIEW: 3}) == (
            "MATCH 1 / NOT MATCH 4")
    #: a status this module has never seen still lands on the NOT MATCH
    #: side rather than vanishing from the total
    assert ees.task_reconciliation(
        {etv.MATCH: 1, "SOMETHING NEW": 2}) == "MATCH 1 / NOT MATCH 2"


def test_only_MATCH_is_a_positive_finding():
    from collector import eod_employee_summary as ees
    from collector import eod_task_validation as etv

    #: nobody matched: the cell says so without implying no work was done
    assert ees.task_reconciliation({etv.REVIEW: 17}) == (
        "MATCH 0 / NOT MATCH 17")
    #: and the docstring must keep saying what NOT MATCH does not mean,
    #: because that is the misreading this column can cause
    doc = ees.task_reconciliation.__doc__
    assert "never" in doc.lower() and "did no work" in doc.lower()


def test_no_assigned_tasks_is_NOT_VERIFIABLE_not_a_zero_score():
    from collector import eod_employee_summary as ees
    from collector import eod_previous_day as epd

    for empty in (None, {}):
        assert ees.task_reconciliation(empty) == epd.NOT_VERIFIABLE


def test_the_new_column_does_not_touch_the_quality_verdict():
    """Requirement: REVIEW must not become PASS because tasks matched."""
    from collector import eod_employee_summary as ees

    body = (ROOT / "04_Build" / "collector"
            / "eod_employee_summary.py").read_text(encoding="utf-8")
    i = body.index("def validation_result(")
    j = body.index("def validation_reason(", i)
    assert "reconciliation" not in body[i:j], (
        "validation_result must not see the task counts")
    assert "task_reconciliation" not in body[i:j]
    #: and PASS stays unreachable whatever the counts say
    assert ees.validation_result(source_ok=True, identity_resolved=True,
                                 timeliness="LATE") == ees.REVIEW
    assert ees.validation_result(source_ok=True, identity_resolved=True,
                                 timeliness="ON TIME") == ees.REVIEW


def test_counts_are_keyed_by_person_AND_date():
    """A swept earlier date must not borrow today's counts."""
    mod = _checkpoint()
    from collector import source_reconcile as sr
    from collector import eod_task_validation as etv

    log = [
        {"staff_id": 198, "work_date": "2026-12-02", "status": etv.MATCH,
         "source_type": sr.ASSIGNED},
        {"staff_id": 198, "work_date": "2026-12-01", "status": etv.REVIEW,
         "source_type": sr.ASSIGNED},
        {"staff_id": 110, "work_date": "2026-12-02", "status": etv.REVIEW,
         "source_type": sr.ASSIGNED},
    ]
    got = mod.reconciliation_counts(log)
    assert got[(198, "2026-12-02")] == {etv.MATCH: 1}
    assert got[(198, "2026-12-01")] == {etv.REVIEW: 1}
    assert got[(110, "2026-12-02")] == {etv.REVIEW: 1}


def test_self_reported_cards_are_not_counted_as_assigned():
    mod = _checkpoint()
    from collector import source_reconcile as sr
    from collector import eod_task_validation as etv

    log = [
        {"staff_id": 198, "work_date": "D", "status": etv.MATCH,
         "source_type": sr.ASSIGNED},
        {"staff_id": 198, "work_date": "D", "status": etv.REVIEW,
         "source_type": sr.SELF_REPORTED},
    ]
    got = mod.reconciliation_counts(log)
    assert got == {(198, "D"): {etv.MATCH: 1}}, (
        "the employee's own register cards were counted as assigned work")


def test_an_unresolved_assignee_is_counted_for_nobody():
    mod = _checkpoint()
    from collector import source_reconcile as sr
    from collector import eod_task_validation as etv

    got = mod.reconciliation_counts([
        {"staff_id": None, "work_date": "D", "status": etv.REVIEW,
         "source_type": sr.ASSIGNED}])
    assert got == {}


# ---------------------------------------------------------------------------
# The publisher's own output must survive a lead's emoji
# ---------------------------------------------------------------------------

def test_the_publisher_makes_its_output_encodable():
    """A lead typed U+1F7E1 into Current Status and the report died."""
    body = (ROOT / "automation"
            / "run_queue_publisher.py").read_text(encoding="utf-8")
    i = body.index('sys.path.insert(0, str(ROOT / "automation"))')
    j = body.index("import delivery_worker", i)
    guard = body[i:j]
    assert "reconfigure" in guard, (
        "without this the report dies on a cp1252 console AFTER printing "
        "the useful part, and a scheduled run loses the rest of its log")
    assert 'errors="replace"' in guard
    #: the sheet value itself is never rewritten to suit the console
    assert "update" not in guard.lower()


def test_the_dry_run_does_not_claim_the_send_permit_was_checked():
    """It names the two checks it ran, and send_permit is not one."""
    body = (ROOT / "automation"
            / "sync_queue_to_board.py").read_text(encoding="utf-8")
    i = body.index("if dry_run:")
    j = body.index("sub = pf.submission", i)
    dry = body[i:j]
    assert "passes the publisher check and the gate" in dry
    #: it must not grow a claim about the permit without also reading it
    assert "permit" not in dry.lower(), (
        "the dry run returns before any send_permit read, so it must not "
        "say anything about that gate")
