"""The PH Workspace: five teams, five tabs, and the rules that gate writing.

Two properties are worth more than the rest.

**Tabs are a URL, not a client-side toggle.** The server renders one panel,
so a tab is linkable, survives a refresh and works without JavaScript - and
cannot stack five sections vertically, which is what the brief asked to
avoid.

**Nothing borrows another team's data.** Only Team 18 has a configured
workbook. The other four show their real roster and no figures at all.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "04_Build"))

from department_eod import ph_teams, task_form, workspace  # noqa: E402


@pytest.fixture(autouse=True)
def _clear(monkeypatch, tmp_path):
    """Team 18 configured in code, nobody else - whatever this PC holds.

    These tests describe what happens to a team **with** a workbook and a
    team **without** one. They used to read that distinction from whatever
    `config/sheets.json` happened to exist on the machine, so configuring
    the other four teams for real turned three behaviour tests red without
    any behaviour changing. The file is pinned out of reach instead, which
    leaves Team 18 configured from `ph_sheet.SHEET_ID` and the rest not -
    the exact shape these tests were written against.

    `test_all_five_teams_configured.py` covers the other direction.
    """
    monkeypatch.delenv("DEPARTMENT_EOD_SHEETS_JSON", raising=False)
    monkeypatch.setenv("DEPARTMENT_EOD_SHEETS_FILE",
                       str(tmp_path / "absent.json"))
    ph_teams.all_teams.cache_clear()
    yield
    ph_teams.all_teams.cache_clear()


# --- the five teams ----------------------------------------------------------

def test_all_five_ph_teams_are_present():
    assert [t.team_id for t in ph_teams.all_teams()] == [18, 19, 20, 22, 23]


def test_each_team_carries_its_own_roster():
    sizes = {t.team_id: t.roster_size for t in ph_teams.all_teams()}
    assert all(n > 0 for n in sizes.values())
    # 24 since 2026-12-10: Neethira Bens was missing from team 23.
    # Reconciled against ph_allocation_employee, which this
    # config's own provenance names as its source.
    assert sum(sizes.values()) == 24


def test_the_teams_are_named_for_their_leads():
    names = {t.short_name for t in ph_teams.all_teams()}
    assert {"Utharsika", "Thuwaraga", "Renuha", "Jubista", "Jasmini"} == names


def test_rosters_are_distinct_between_teams():
    """One team's people appearing under another is the failure this guards."""
    seen = {}
    for team in ph_teams.all_teams():
        for member in team.members:
            assert member.name not in seen or seen[member.name] == team.team_id
            seen[member.name] = team.team_id


def test_only_a_team_with_a_workbook_can_be_opened():
    opened = [t.team_id for t in ph_teams.all_teams() if t.can_open]
    assert opened == [18], "a team without a workbook must not open"


def test_an_unconfigured_team_says_why_and_keeps_its_roster():
    team = ph_teams.team(19)
    assert not team.can_open
    assert team.roster_size == 6
    assert team.reason


def test_no_team_borrows_another_teams_workbook():
    from department_eod import ph_sheet, sheet_registry
    for team in ph_teams.all_teams():
        if team.team_id == 18:
            continue
        entry = sheet_registry.for_group(team.key)
        assert entry.sheet_id != ph_sheet.SHEET_ID
        assert entry.sheet_id == ""


def test_the_default_team_is_one_that_can_be_opened():
    assert ph_teams.default_team().can_open


def test_initials_survive_a_one_word_name():
    assert ph_teams.Member("1", "Utharsika").initials == "UT"
    assert ph_teams.Member("1", "Arul Chelvi").initials == "AC"
    assert ph_teams.Member("1", "").initials == "?"


# --- the five tabs -----------------------------------------------------------

def test_exactly_six_tabs_in_the_instructions_order():
    """Six since 2026-12-10. `Today's Tasks` was inserted SECOND, on the
    written instruction; the other five keep their order and their keys,
    so every existing link still resolves to the same panel."""
    assert [t.label for t in workspace.TABS] == [
        "Today's Assignments", "Today's Tasks", "09:00 Assignment QA",
        "Escalation History", "EOD Summary", "15:00 EOD Validation"]


def test_the_new_tab_sits_immediately_after_todays_assignments():
    keys = [t.key for t in workspace.TABS]
    assert keys.index(workspace.TASKS) == keys.index(
        workspace.ASSIGNMENTS) + 1


def test_the_original_five_keys_are_unchanged():
    """A shared link must not land on a different panel."""
    keys = [t.key for t in workspace.TABS]
    for key in ("assignments", "qa0900", "escalations", "summary",
                "validation"):
        assert key in keys


def test_every_tab_names_exactly_one_source_worksheet():
    """So a panel cannot drift onto another worksheet, and the report can
    say where each figure came from."""
    for tab in workspace.TABS:
        assert tab.key in workspace.SOURCE_TAB, tab.key
    assert len(set(workspace.SOURCE_TAB.values())) == len(workspace.TABS)


def test_every_source_worksheet_is_on_the_readers_allow_list():
    from department_eod import ph_sheet
    for tab, sheet in workspace.SOURCE_TAB.items():
        assert sheet in ph_sheet.TABS, (tab, sheet)


def test_an_unknown_tab_falls_back_rather_than_erroring():
    assert workspace.tab_for("nonsense").key == workspace.ASSIGNMENTS
    assert workspace.tab_for(None).key == workspace.ASSIGNMENTS


def test_every_tab_key_is_unique():
    keys = [t.key for t in workspace.TABS]
    assert len(keys) == len(set(keys))


def test_an_unknown_team_falls_back_and_says_so():
    team, note = workspace.team_for("team99")
    assert team.can_open
    assert "not a PH team" in note


def test_a_known_team_produces_no_note():
    _, note = workspace.team_for("team18")
    assert note == ""


# --- what each tab refuses to imply -----------------------------------------

def test_the_qa_tab_separates_assignment_quality_from_escalation():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("qa0900")))
    assert "not escalation" in notes
    assert "no approved 09:00 escalation rule" in notes


def test_the_qa_tab_warns_that_todays_0900_job_was_killed():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("qa0900")))
    assert "0xC000013A" in notes


def test_the_escalation_tab_is_read_only():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("escalations")))
    assert "not created or sent from here" in notes


def test_the_summary_tab_keeps_sheet_and_board_counts_apart():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("summary")))
    assert "must not be added" in notes


def test_the_validation_tab_names_three_distinct_times():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("validation")))
    assert "15:00" in notes and "15:10" in notes and "cutoff" in notes


def test_the_validation_tab_excludes_system_closures():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("validation")))
    assert "QUALITY_HOLD" in notes
    assert "closed_at is not employee" in notes


def test_the_assignments_tab_separates_saving_from_publishing():
    notes = " ".join(workspace.notes_for(ph_teams.team(18),
                                         workspace.tab_for("assignments")))
    assert "PENDING_SYNC" in notes
    assert "separate states" in notes


def test_an_unconfigured_team_is_warned_about_on_every_tab():
    for tab in workspace.TABS:
        notes = " ".join(workspace.notes_for(ph_teams.team(20), tab))
        assert "no configured workbook" in notes


# --- the form's contract comes from the publisher ---------------------------

def test_the_form_has_exactly_the_twelve_mandatory_columns():
    from collector import queue_validation
    assert [f.column for f in task_form.fields()] == \
        [c for c, _ in queue_validation.REQUIRED]


def test_no_field_label_is_invented():
    """Every column must be the contract's own spelling."""
    from collector import queue_validation
    approved = {c for c, _ in queue_validation.REQUIRED}
    assert all(f.column in approved for f in task_form.fields())


def test_the_priority_ladder_is_the_publishers_own():
    from collector import queue_rules
    assert task_form.priority_choices() == tuple(queue_rules.PRIORITY_VALUES)


def test_the_priority_ladder_matches_what_the_publisher_can_map():
    """A label outside PRIORITY_MAP publishes as TASK, demoting URGENT."""
    import importlib.util
    path = (Path(__file__).resolve().parents[2] / "automation" /
            "sync_queue_to_board.py")
    spec = importlib.util.spec_from_file_location("_sync", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["_sync"] = module
    try:
        spec.loader.exec_module(module)
    except Exception:                                  # noqa: BLE001
        pytest.skip("the publisher module needs dependencies not present")
    found = next(getattr(v, "PRIORITY_MAP") for v in vars(module).values()
                 if hasattr(v, "PRIORITY_MAP"))
    assert set(task_form.priority_choices()) == set(found)


def test_the_objectives_are_the_engine_configs_own():
    from collector import task_delivery
    objective = next(f for f in task_form.fields()
                     if f.column == "Objective")
    assert objective.choices == tuple(task_delivery.VALID_OBJECTIVES)


def test_the_verdict_constants_match_the_publishers():
    """These are spelled out in task_form because the rules import is lazy,
    so they are the one thing that could drift. READY is
    'READY_TO_PUBLISH', not 'OK' - comparing against the wrong spelling
    would refuse every valid task while reporting no problem."""
    from collector import queue_rules
    assert task_form.READY == queue_rules.READY
    assert task_form.INCOMPLETE == queue_rules.INCOMPLETE
    assert task_form.INVALID == queue_rules.INVALID
    assert task_form.BLANK == queue_rules.BLANK


DETAIL_COLUMNS = ("Instructions", "Deliverable", "Acceptance Criteria")


def test_no_per_field_minimum_is_invented():
    """CLAUDE.md records that no per-field minimum has been approved for
    these three: the gate measures their COMBINED text, so claiming each
    needs 80 characters would be the form enforcing a rule the publisher
    does not."""
    for item in task_form.fields():
        if item.column in DETAIL_COLUMNS:
            assert item.min_chars == 0


def test_the_combined_rule_is_explained_once_not_three_times():
    """Repeating the same hint under every box is noise, and noise is what
    stops help being read at all."""
    saying_it = [f.column for f in task_form.fields()
                 if "all three together" in f.help_text]
    assert saying_it == ["Instructions"]


def test_assignee_and_publisher_become_roster_dropdowns():
    roster = [m.name for m in ph_teams.team(18).members]
    found = {f.column: f for f in task_form.fields(roster)}
    assert found["Assigned To"].choices == tuple(roster)
    assert found["Publisher"].choices == tuple(roster)


def test_a_field_id_survives_a_pound_sign_in_the_column_name():
    bound = {b.column: b for b in task_form.bind(task_form.blank_row())}
    value = bound["Value \u00a3/week"]
    assert value.slug.replace("-", "").isalnum()


def test_a_problem_is_attached_to_the_field_it_names():
    row = task_form.blank_row()
    row["Priority"] = "HIGH"
    check = task_form.validate(row)
    bound = {b.column: b for b in task_form.bind(row, check)}
    assert bound["Priority"].problems
    assert bound["Priority"].has_error


def test_no_template_carries_a_multiline_django_comment():
    """`{# ... #}` is SINGLE-LINE only. Spread over two lines it is not a
    comment at all and renders as visible text on the page - which is
    exactly what the Add Task form was doing, printing a note about
    idempotency keys above the form.
    """
    import re
    folder = (Path(__file__).resolve().parents[2] / "04_Build" /
              "department_eod" / "templates")
    bad = []
    for path in folder.rglob("*.html"):
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\{#", text):
            rest = text[match.start():]
            close = rest.find("#}")
            if close == -1 or "\n" in rest[:close]:
                bad.append(path.name)
                break
    assert not bad, f"multi-line {{# #}} comments render as text in: {bad}"


def test_the_detail_total_is_shown_once_not_under_every_box():
    bound = task_form.bind(task_form.blank_row())
    counted = [b.column for b in bound if b.counts_toward_detail]
    showing = [b.column for b in bound if b.shows_detail_total]
    assert counted == list(DETAIL_COLUMNS)
    assert showing == [DETAIL_COLUMNS[-1]]


def test_the_counters_threshold_is_the_gates_own():
    """A counter promising a number the gate does not use is worse than no
    counter, because it is believed."""
    from collector import queue_rules
    assert task_form.min_detail_chars() == queue_rules.MIN_DETAIL_CHARS


# --- the vendored host, where `collector` does not exist ---------------------

def test_the_module_imports_with_no_collector_package():
    """Tamilselvan's host vendors `department_eod` without `collector`. A
    module-scope `from collector import ...` makes `manage.py check` fail
    there, which takes the whole site down, not just this feature."""
    import ast
    source = Path(task_form.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in tree.body:                       # module scope only
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            name = getattr(node, "module", "") or ""
            assert not name.startswith("collector"), \
                f"line {node.lineno} imports collector at module scope"


def test_task_creation_reports_unavailable_rather_than_crashing(monkeypatch):
    """Where the rules cannot be imported the form must say so. The
    alternative - copying the twelve columns and the gate thresholds into
    this module so it works everywhere - would put two copies of one rule
    set in two repositories with no test able to compare them."""
    def boom():
        raise ModuleNotFoundError("No module named 'collector'")
    monkeypatch.setattr(task_form, "_rules", boom)
    assert task_form.rules_available() is False


def test_there_is_no_fallback_copy_of_the_contract(monkeypatch):
    """The form must have no second source for the twelve columns.

    A fallback list would let it keep rendering where `collector` is absent
    - and silently accept tasks the real publisher then refuses, closing
    them the same instant with QUALITY_HOLD. Better to offer nothing than a
    form judged by a copy of the rules.
    """
    def boom():
        raise ModuleNotFoundError("No module named 'collector'")
    monkeypatch.setattr(task_form, "_rules", boom)
    for call in (task_form.fields, task_form.priority_choices,
                 task_form.min_detail_chars):
        with pytest.raises(ModuleNotFoundError):
            call()


def test_the_detail_parts_are_defined_once():
    """Two definitions of the same set drift apart."""
    source = Path(task_form.__file__).read_text(encoding="utf-8")
    assert source.count("DETAIL_PARTS = (") == 1


# --- a SELF scope must not read the whole team -------------------------------

class _Row:
    def __init__(self, staff_id, name):
        self.staff_id = staff_id
        self.name = name


def test_a_self_scope_sees_only_its_own_row():
    """The Department EOD page narrows rows by scope. The workspace shows
    the same figures and must narrow them the same way: a page that renders
    perfectly while showing every colleague's numbers fails silently."""
    from department_eod import access
    rows = (_Row("122", "A"), _Row("85", "B"), _Row("325", "C"))
    scope = access.Scope(kind=access.SELF, departments=(),
                         staff_id="85", reason="test")
    assert [r.name for r in access.filter_rows(scope, rows)] == ["B"]


def test_a_department_scope_still_sees_the_team():
    from department_eod import access
    rows = (_Row("122", "A"), _Row("85", "B"))
    scope = access.Scope(kind=access.DEPARTMENT,
                         departments=("ph-utharsika",),
                         staff_id=None, reason="test")
    assert len(access.filter_rows(scope, rows)) == 2


def test_no_workspace_template_reads_the_unfiltered_rows():
    """`panel.report.rows` is the whole team. The templates must read
    `panel.rows`, which the view has already narrowed."""
    folder = (Path(__file__).resolve().parents[2] / "04_Build" /
              "department_eod" / "templates" / "department_eod")
    offenders = [p.name for p in folder.glob("_ph_*.html")
                 if "panel.report.rows" in p.read_text(encoding="utf-8")
                 or "panel.report.reconciliation" in p.read_text(
                     encoding="utf-8")]
    assert not offenders, f"unfiltered rows read in: {offenders}"
