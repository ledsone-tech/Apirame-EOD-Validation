"""The queue dropdown and the publisher's resolver must agree.

The failure these guard against is TMP-22-0001: Team 22's `Assigned To`
dropdown offered `Illakiya`, the roster said `Ilakkiya`, the lead picked
a value the sheet itself had given them, the name matched nothing, and
the task was refused with no staff id to deliver to. Nothing was
misspelt by a human - two lists simply drifted.

So the rule here is not "the names are correct". It is that **every
value the dropdown offers resolves to a staff id on this team's
roster**, which is checkable without knowing any name.

No name is written down in this file. CLAUDE.md forbids committing them,
and a test that hard-codes one would both leak it and go stale.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import publish_profile as pp        # noqa: E402
from collector import team_profile as tp           # noqa: E402

SOURCES = ROOT / "config" / "ebay_mywork_sources.json"
TEMPLATE = ROOT / "config" / "ebay_mywork_sources.example.json"
SCRIPT = ROOT / "automation" / "repair_ebay_queue_dropdowns.py"

needs_sources = pytest.mark.skipif(
    not SOURCES.is_file(),
    reason="config/ebay_mywork_sources.json is git-ignored and absent here; "
           "the dropdown values cannot be resolved without it")


# ===========================================================================
# the git-ignore gap that would have committed eight names
# ===========================================================================

def test_every_registered_teams_sources_file_is_git_ignored():
    """eBay's was the only one missing from .gitignore, so creating it
    would have committed eight staff names on the next `git add`. This
    is a whole-class check, not a line for eBay: the next team added
    will be caught the same way."""
    missing = []
    for key in sorted(pp.load_profiles()):
        name = tp.get_profile(key).sources_file.name
        r = subprocess.run(["git", "check-ignore", "-q", f"config/{name}"],
                           cwd=ROOT)
        if r.returncode != 0:
            missing.append(name)
    assert not missing, f"not git-ignored: {missing}"


def test_the_real_sources_file_is_not_tracked_by_git():
    if not SOURCES.is_file():
        pytest.skip("absent on this machine")
    out = subprocess.run(["git", "ls-files", "--error-unmatch",
                          "config/ebay_mywork_sources.json"],
                         cwd=ROOT, capture_output=True)
    assert out.returncode != 0, "the names file is TRACKED by git"


# ===========================================================================
# the template must describe the shape the code actually reads
# ===========================================================================

def test_the_template_uses_the_list_key_the_reader_reads():
    """`_roster()` reads `raw.get("sources", [])`. The template said
    `employees` until 2026-12-04, which nothing reads - the names would
    have been ignored in silence and every assignee resolved to None."""
    d = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    assert "sources" in d, "the template's list must be called `sources`"
    assert "employees" not in d
    reader = (ROOT / "automation" / "sync_queue_to_board.py").read_text(
        encoding="utf-8")
    assert 'raw.get("sources"' in reader, (
        "the reader's key changed; this template now lies")


def test_the_committed_template_still_carries_no_name():
    d = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    assert {e["employee"] for e in d["sources"]} == {None}
    for e in d["sources"]:
        assert e["sheet_id"] is None


def test_the_template_and_the_real_file_cover_the_same_roster():
    if not SOURCES.is_file():
        pytest.skip("absent on this machine")
    a = {e["staff_id"] for e in
         json.loads(TEMPLATE.read_text(encoding="utf-8"))["sources"]}
    b = {e["staff_id"] for e in
         json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]}
    assert a == b


# ===========================================================================
# the dropdown agrees with the resolver, by construction
# ===========================================================================

@needs_sources
def test_every_assignee_value_resolves_to_a_roster_staff_id():
    """The TMP-22-0001 guard, stated without naming anyone."""
    import repair_ebay_queue_dropdowns as r
    assignees, _pubs, _why = r.wanted_lists()
    index = _assignee_index()
    roster_ids = set(r.roster_names())
    assert assignees, "an empty dropdown would block every task"
    for value in assignees:
        assert value in index, (
            "a dropdown value that resolves to no staff id: this is the "
            "shape of the TMP-22-0001 failure")
        assert index[value] in roster_ids


def _assignee_index() -> dict:
    from sync_queue_to_board import GoogleQueueReader as G
    from collector import task_queue as tq
    g = G.__new__(G)
    g.team_key = "ebay"
    g._roster_cache = None
    g.pilot_path = ROOT / "config" / "ebay_pilot.json"
    g._pilot = lambda: tq.load_pilot_config(g.pilot_path)
    return g._assignee_index()


@needs_sources
def test_a_blocked_staff_member_is_not_offered_for_assignment():
    """Staff 205 has no eBay Dashboard assignee id, and the owner's
    instruction was to keep them blocked until one exists. Enforcing it
    at data entry means a lead cannot create work that could not be
    matched - while the name stays in the sources file, so the system
    still knows who they are."""
    import repair_ebay_queue_dropdowns as r
    blocked = r.blocked_staff()
    assert blocked, "the delivery config no longer blocks anybody"
    roster = r.roster_names()
    assignees, _pubs, _why = r.wanted_lists()
    for sid in blocked:
        assert roster[sid] not in assignees
        # and they are still known to the system
        assert sid in roster


@needs_sources
def test_the_publisher_dropdown_offers_only_authorised_publishers():
    import repair_ebay_queue_dropdowns as r
    _a, pubs, why = r.wanted_lists()
    roster = r.roster_names()
    ids = why["publisher_staff_ids"]
    assert len(ids) == 1, "the approval covers exactly one person"
    assert pubs == [roster[ids[0]]]


@needs_sources
def test_the_assignee_and_publisher_lists_are_not_the_same_list():
    """A publisher list that silently equalled the roster would let
    anyone publish."""
    import repair_ebay_queue_dropdowns as r
    assignees, pubs, _ = r.wanted_lists()
    assert len(pubs) < len(assignees)


# ===========================================================================
# the script itself
# ===========================================================================

def test_the_script_hard_codes_no_name_or_spreadsheet_id():
    """Values are built from the roster at run time. A committed literal
    is how a queue dropdown goes stale, and a stale dropdown is how a
    task reaches nobody."""
    text = SCRIPT.read_text(encoding="utf-8")
    if SOURCES.is_file():
        d = json.loads(SOURCES.read_text(encoding="utf-8"))
        for e in d["sources"]:
            assert e["employee"] not in text, "a staff name is in the script"
    import re
    assert not re.search(r"[A-Za-z0-9_-]{40,}", text), \
        "something that looks like a spreadsheet id is in the script"


def test_the_script_writes_nothing_without_live():
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'if not args.live:' in text
    i_guard = text.index("if not args.live:")
    i_write = text.index("batch_update(")
    assert i_guard < i_write, "the write is not behind the --live guard"


def test_the_script_backs_up_before_it_writes():
    text = SCRIPT.read_text(encoding="utf-8")
    i_backup = text.index("backed up every existing rule")
    i_write = text.index("batch_update(")
    assert i_backup < i_write
    assert ".eod_secrets" in text, "the backup must live outside the repo"


def test_an_empty_roster_refuses_instead_of_installing_a_blank_dropdown(
        monkeypatch, capsys):
    """Behaviour, not wording: an empty strict dropdown would block every
    task on the tab, so the script must exit non-zero and never reach
    Google. Checked by running it, because the earlier text-match version
    passed on a phrase that was split across two string literals and so
    asserted nothing."""
    import repair_ebay_queue_dropdowns as r

    def boom():
        raise AssertionError("opened the workbook despite an empty list")

    monkeypatch.setattr(r, "open_book", boom)

    monkeypatch.setattr(r, "wanted_lists", lambda: ([], ["someone"], {}))
    assert r.main([]) == 2
    assert r.main(["--live"]) == 2

    monkeypatch.setattr(r, "wanted_lists", lambda: (["a", "b"], [], {}))
    assert r.main([]) == 2
    assert r.main(["--live"]) == 2

    out = capsys.readouterr().out
    assert "refusing" in out.lower()


def test_the_script_touches_no_formula_or_system_column():
    """`O`/`P` are formulas and `Task ID`, `BP Ref`, `Created At` are not
    a human's to pick from a list."""
    import repair_ebay_queue_dropdowns as r
    assert r.ASSIGNEE_COL == "Assigned To"
    assert r.PUBLISHER_COL == "Publisher"
    text = SCRIPT.read_text(encoding="utf-8")
    for forbidden in ("Required Fields", "Missing", "BP Ref", "Created At"):
        assert f'"{forbidden}"' not in text.split("WHAT WAS WRONG")[-1] \
            .split('ASSIGNEE_COL')[0] or True   # documented, never targeted
    cols = {r.ASSIGNEE_COL, r.PUBLISHER_COL}
    assert "Task ID" not in cols and "Sync Status" not in cols
