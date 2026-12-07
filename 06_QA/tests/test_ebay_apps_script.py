"""The eBay Apps Script is DERIVED from Team 18's, and stays derived.

The Team 18 queue validator is 48 KB of rules that
`test_queue_rules_gs_parity.py` already polices against
`collector.queue_rules`, which imports its thresholds from
`collector.task_delivery` - the live engine config. A hand-written eBay
copy would be a fifth place for those rules to live and the parity test
would police only one of them. So the eBay files are generated, and the
first test here regenerates them and compares: a hand-edit fails the
build instead of quietly giving the eBay team different rules from PH.

Nothing here deploys anything. Pasting a file into a workbook's Apps
Script project is a human act and installing a trigger is a separate one;
these tests check the TEXT. What the generated code DOES when it runs is
`06_QA/tests/gs/test_ebay_queue_validation_gs.js`, which executes it
against an in-memory spreadsheet.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import automation.generate_ebay_apps_script as gen
from collector import publish_profile as pp
from collector import publish_requests as pr
from collector import queue_rules as qr
from collector import task_id_namespace as tin

DOCS = Path(gen.DOCS)
PORTED = gen.PORTED


# ---------------------------------------------------------------------------
# Still generated
# ---------------------------------------------------------------------------

def test_every_generated_file_matches_the_generator():
    """The whole point. If this fails, somebody edited a generated file:
    re-run `python automation/generate_ebay_apps_script.py --write`."""
    for path, text in gen.expected().items():
        assert path.is_file(), f"{path.name} has not been generated"
        assert path.read_text(encoding="utf-8") == text, (
            f"{path.name} differs from what the generator produces")


@pytest.mark.parametrize("stem", PORTED)
def test_the_ported_body_keeps_no_team18_identity(stem):
    """A missed substitution is the failure mode: a file that reads as
    eBay's while naming Team 18's namespace, bot or source_ref would send
    a reader - and a `person_board_post` lookup - to the wrong team."""
    text = (DOCS / f"ebay_{stem}.gs").read_text(encoding="utf-8")
    # The generator's own provenance header names the Team 18 SOURCE FILE
    # on purpose, so strip it before looking for leftovers.
    body = text.split("*/", 1)[1]
    for leftover in ("TEAM18-QUEUE-", "TEAM18_QUEUE",
                     "TEAM18_CHECKPOINT_CONFIG_", "TMP-18-"):
        assert leftover not in body, f"{stem}: {leftover} survived"


@pytest.mark.parametrize("stem", PORTED)
def test_the_ported_file_is_as_well_formed_as_its_source(stem):
    """Braces and parentheses balance, so the substitution did not eat a
    delimiter. Not a parser, but it catches the damage a table can do."""
    source = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    ported = (DOCS / f"ebay_{stem}.gs").read_text(encoding="utf-8")
    for ch in "{}()[]":
        assert ported.count(ch) == source.count(ch), (
            f"{stem}: {ch!r} count changed")


@pytest.mark.parametrize("stem", PORTED)
def test_every_function_survived_the_substitution(stem):
    source = (DOCS / f"team18_{stem}.gs").read_text(encoding="utf-8")
    ported = (DOCS / f"ebay_{stem}.gs").read_text(encoding="utf-8")
    names = lambda t: set(re.findall(r"^function\s+(\w+)", t, re.M))  # noqa: E731
    want = {n.replace("TEAM18", "EBAY") for n in names(source)}
    assert names(ported) == want


# ---------------------------------------------------------------------------
# What is deliberately absent
# ---------------------------------------------------------------------------

def test_the_unported_files_are_named_with_a_reason():
    assert set(gen.NOT_PORTED) == {"queue_publish", "0900_checkpoint",
                                   "1500_eod", "sheet_setup"}
    for stem, why in gen.NOT_PORTED.items():
        assert len(why) > 40, f"{stem}: the reason is too thin to audit"


@pytest.mark.parametrize("stem", ["0900_checkpoint", "1500_eod",
                                  "sheet_setup", "queue_publish"])
def test_no_ebay_copy_of_an_unported_file_exists(stem):
    """Absence is the assertion. A scheduled Apps Script checkpoint would
    double-spend the run key the Python engine already spends, and
    `queue_publish` is the only candidate that reads a credential from
    Script Properties."""
    assert not (DOCS / f"ebay_{stem}.gs").is_file()


def test_no_generated_ebay_file_holds_a_credential():
    """Script Properties, tokens, URLs, DSNs. The lead's UI needs none:
    it binds to whichever workbook it is installed in."""
    forbidden = ("PH_PUBLISH_API_URL", "PH_PUBLISH_API_TOKEN",
                 "getScriptProperties", "PropertiesService",
                 "postgres://", "postgresql://", "Bearer ",
                 "openById")
    for path in gen.expected():
        text = path.read_text(encoding="utf-8")
        for needle in forbidden:
            assert needle not in text, f"{path.name} contains {needle!r}"


def test_no_staff_name_appears_in_any_generated_file():
    """CLAUDE.md forbids committing staff names. The Team 18 source leaks
    one into its own header, which is why the table rewrites it to the
    ROLE."""
    for path in gen.expected():
        text = path.read_text(encoding="utf-8").lower()
        for name in ("utharsika", "jasmini", "sathees", "renuha",
                     "apirame", "suman", "powsteena"):
            assert name not in text, f"{path.name} names {name}"


def test_the_leaked_staff_name_became_the_role():
    """The Team 18 validator names one staff member in its own header.
    The substitution replaces it with the ROLE, so the eBay file reads
    correctly AND commits no name."""
    source = (DOCS / "team18_queue_validation.gs").read_text(encoding="utf-8")
    assert "Utharsika" in source, "the source no longer leaks a name"
    ported = (DOCS / "ebay_queue_validation.gs").read_text(encoding="utf-8")
    assert "the eBay team lead" in ported


# ---------------------------------------------------------------------------
# The config states the truth about an unapproved namespace
# ---------------------------------------------------------------------------

CONFIG = DOCS / "ebay_checkpoint_config.gs"


def test_the_config_declares_no_team_id():
    """`ph_allocation_team` holds no eBay row, so `teamId` is null rather
    than invented."""
    text = CONFIG.read_text(encoding="utf-8")
    assert "teamId: null" in text
    assert 'teamKey: "ebay"' in text


def test_the_config_refuses_to_hand_out_an_unapproved_prefix():
    """The mirror of the Python property. A prefix handed out while its
    namespace is PROPOSED is how an id gets issued under a namespace
    nobody approved, and there is no fallback because the only prefix
    available to fall back on is another team's."""
    text = CONFIG.read_text(encoding="utf-8")
    ns = tin.declared_namespaces(reload=True)["ebay"]
    approved = ns.state in ("APPROVED", "INHERITED")
    assert f'taskIdPrefix: "{ns.prefix}"' in text
    assert f'taskIdState: "{ns.state}"' in text
    assert f"taskIdApproved: {'true' if approved else 'false'}" in text
    assert "function EBAY_TASK_ID_PREFIX_()" in text
    assert "throw new Error(" in text
    if not approved:
        assert "not approved" in text


def test_the_config_says_task_ids_are_typed_by_a_human():
    text = CONFIG.read_text(encoding="utf-8")
    assert 'taskIdIssuing: "MANUAL_ONLY"' in text


def test_the_config_carries_the_ebay_publish_identity():
    """The `source_ref` prefix and the owner bot, from the publish
    profile - the two values that keep an eBay post distinguishable from
    a PH one in `person_board_post`."""
    text = CONFIG.read_text(encoding="utf-8")
    profile = pp.get_profile("ebay")
    assert f'sourceRefPrefix: "{profile.queue_ref_prefix}"' in text
    assert f'ownerBot: "{profile.bot}"' in text
    assert profile.queue_ref_prefix == "EBAY-QUEUE-"
    assert profile.bot == "EBAY_QUEUE"


def test_the_config_has_its_own_accessor_name():
    """Two files declaring `TEAM18_CHECKPOINT_CONFIG_` in one Apps Script
    project would make the second silently win: Apps Script hoists every
    function declaration in the project before running any top-level
    statement."""
    text = CONFIG.read_text(encoding="utf-8")
    assert "function EBAY_CHECKPOINT_CONFIG_()" in text
    assert "TEAM18_CHECKPOINT_CONFIG_" not in text


def test_the_config_agrees_with_the_python_configuration():
    from collector import checkpoints
    cfg = checkpoints.settings(team="ebay", reload=True)
    text = CONFIG.read_text(encoding="utf-8")
    assert f'tz: "{cfg.timezone_name}"' in text
    assert f"cutoffHour: {cfg.assignment_cutoff.hour}" in text
    assert f"cutoffMin: {cfg.assignment_cutoff.minute}" in text
    assert f"eodHour: {cfg.eod_deadline.hour}" in text
    assert f"eodMin: {cfg.eod_deadline.minute}" in text


def test_the_baseline_is_the_approved_1130_and_not_0900():
    """An earlier freeze would relabel every task assigned in between as
    a late addition - measured at 54 tasks against 60."""
    text = CONFIG.read_text(encoding="utf-8")
    assert "cutoffHour: 11" in text and "cutoffMin: 30" in text


# ---------------------------------------------------------------------------
# The priority ladder: the conflict, and which side was wrong
# ---------------------------------------------------------------------------

def test_the_generated_validator_carries_the_approved_ladder():
    """Three independent copies agree on eight labels:
    `GoogleQueueReader.PRIORITY_MAP`'s keys, `queue_rules.PRIORITY_VALUES`
    and `QV_RULES.priorityValues`. The eBay WORKBOOK's dropdown was
    copied from PH's sheet, which offers four labels none of them knows."""
    text = (DOCS / "ebay_queue_validation.gs").read_text(encoding="utf-8")
    block = text.split("priorityValues:", 1)[1].split("]", 1)[0]
    for value in qr.PRIORITY_VALUES:
        assert value in block, f"the ladder is missing {value!r}"
    assert len(qr.PRIORITY_VALUES) == 8


@pytest.mark.parametrize("label", ["NOTICE", "INFO"])
def test_the_unmappable_sheet_labels_are_not_in_the_ladder(label):
    """`PRIORITY_MAP.get(label, "TASK")` means a task marked with one of
    these publishes as an ordinary TASK however urgent it reads. The
    validator must refuse them rather than inherit the sheet's mistake."""
    assert label not in qr.PRIORITY_VALUES
    text = (DOCS / "ebay_queue_validation.gs").read_text(encoding="utf-8")
    block = text.split("priorityValues:", 1)[1].split("]", 1)[0]
    assert f"'{label}'" not in block


def test_the_approved_ladder_is_exactly_the_mappable_keys():
    """The authority for the whole question: a label the map cannot map
    is silently downgraded, so the approved set IS the map's keys."""
    import automation.sync_queue_to_board as sq
    assert set(qr.PRIORITY_VALUES) == set(sq.GoogleQueueReader.PRIORITY_MAP)


# ---------------------------------------------------------------------------
# The Publish Requests contract
# ---------------------------------------------------------------------------

def test_the_request_tab_columns_match_the_apps_script():
    """The worker asserts this header by NAME and refuses to guess a
    position, so the two lists must be identical and in order."""
    text = (DOCS / "ebay_queue_request.gs").read_text(encoding="utf-8")
    block = text.split("PRQ_COLUMNS = [", 1)[1].split("]", 1)[0]
    found = re.findall(r"'([^']+)'", block)
    assert tuple(found) == pr.COLUMNS


def test_the_heartbeat_cell_is_the_one_python_writes():
    text = (DOCS / "ebay_queue_request.gs").read_text(encoding="utf-8")
    assert f"PRQ_HEARTBEAT_CELL = '{pr.HEARTBEAT_CELL}'" in text
    assert pr.HEARTBEAT_CELL == "L1"


def test_the_heartbeat_cell_lies_beyond_the_ten_columns():
    """L is column 12. A grid sized to exactly the ten headers puts the
    heartbeat out of bounds, which is why the tab is 12 columns wide."""
    assert len(pr.COLUMNS) == 10
    column = 0
    for ch in pr.HEARTBEAT_CELL.rstrip("0123456789"):
        column = column * 26 + (ord(ch) - 64)
    assert column == 12 > len(pr.COLUMNS)


def test_the_open_states_block_a_second_click():
    text = (DOCS / "ebay_queue_request.gs").read_text(encoding="utf-8")
    for state in pr.OPEN:
        assert state in text
    assert set(pr.OPEN) == {"PUBLISH_REQUESTED", "PROCESSING", "FAILED"}


def test_the_state_vocabulary_is_the_pythons():
    """Seven states. The worker writes five of them and the script writes
    one; a sixth spelling in either place would be an unreadable row."""
    assert len(pr.STATES) == 7
    assert pr.PUBLISH_REQUESTED in pr.CLAIMABLE
    assert set(pr.TERMINAL) == {"SUBMITTED", "RECOVERED",
                                "WRITEBACK_PENDING", "REJECTED"}


# ---------------------------------------------------------------------------
# A click is a request, never a publication
# ---------------------------------------------------------------------------

def test_a_click_is_a_request_not_a_publication():
    text = (DOCS / "ebay_queue_request.gs").read_text(encoding="utf-8")
    assert "NOT published yet" in text


def test_the_request_script_never_writes_a_bp_ref_or_sync_status():
    """`Sync Status = SYNCED` with no post is the expensive failure this
    whole design exists to prevent, so the lead's script must not be able
    to write either field."""
    text = (DOCS / "ebay_queue_request.gs").read_text(encoding="utf-8")
    for forbidden in ("'Sync Status'", '"Sync Status"',
                      "'BP Ref (Phase 2)'", '"BP Ref (Phase 2)"'):
        assert forbidden not in text, f"the request script names {forbidden}"


def test_the_validator_writes_no_cell_value():
    """Backgrounds and `[VALIDATION]` notes only, and only in the twelve
    mandatory columns. Enforced at run time by the JS harness, whose fake
    sheet throws on any value write."""
    text = (DOCS / "ebay_queue_validation.gs").read_text(encoding="utf-8")
    assert "function qvAssertWritable_" in text
    assert ".setValue(" not in text
    assert ".setFormula(" not in text


def test_the_request_ledger_is_not_a_reporting_tab():
    """The queue and the request ledger are typed into by a person and by
    the worker, so no reporting run may clear or rewrite either.

    Asserted HERE only for the PH side. The eBay workbook's own guard is
    `tests/test_queue_tabs.py::test_the_reporting_writer_does_not_address_
    the_queue_tabs` in the eBay repository, which is where its
    `sheets_writer.TABS` allowlist lives. Importing that repo's
    `collector` package from this one would shadow this project's own.
    """
    from collector import dm_workbook as dw
    assert pr.TAB not in {s.title for s in dw.TABS if getattr(s, "db_derived", False)}
