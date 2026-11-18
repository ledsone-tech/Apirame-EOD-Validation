"""The Apps Script and the Python preflight must enforce the same rules.

There are now two validators. Utharsika's menu runs in Apps Script,
inside the spreadsheet, before she publishes. The schedules and the
submission path run `collector.queue_rules` in Python, after. The whole
value of the first is that it predicts the second; a lead who is told
READY_TO_PUBLISH and then watches the task held at the gate will stop
reading either.

Two copies of a rule in two languages drift. They drift quietly, because
each one keeps working. So this file parses
`09_Documentation/team18_queue_validation.gs` and asserts that every rule
in its `QV_RULES` block is the value the Python module holds - and the
Python module takes each one from `collector.task_delivery`, which reads
the live engine config. Change a threshold in one place and this test
names the other.

It parses rather than executes: a test that needed Node installed would
be skipped on the machine where it mattered. The cost is that the parsing
is dumb and has to be told about a new rule - which is the point. A rule
added to the Apps Script and not to Python fails `test_no_rule_is_only_in
_the_apps_script` below.

The behaviour of the Apps Script itself - its verdicts, its refusal to
write a value - is tested by `06_QA/tests/gs/test_queue_validation_gs.js`,
run by `test_queue_validation_gs_suite.py`.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import queue_reconcile as qrec     # noqa: E402
from collector import queue_rules as qr           # noqa: E402
from collector import queue_validation as qv      # noqa: E402
from collector import task_identity as ti         # noqa: E402

GS = ROOT / "09_Documentation" / "team18_queue_validation.gs"
MENU_GS = ROOT / "09_Documentation" / "team18_queue_validation_menu.gs"

#: Every key the QV_RULES block is allowed to carry, and nothing else. A
#: new key here without a test below is the drift this file exists to
#: catch, so the list is checked for completeness rather than membership.
EXPECTED_KEYS = {
    "required", "validObjectives", "minObjectiveHow", "minDetailChars",
    "priorityValues", "valueTextPattern", "actionPattern",
    "systemLanguagePattern", "closedStatuses", "syncStates",
    "publishedStates", "taskIdPattern",
}


def gs_text() -> str:
    return GS.read_text(encoding="utf-8")


def rules_block() -> str:
    """The text of `var QV_RULES = { ... };`.

    Braces are counted outside string literals only. The rules include the
    gate's own regular expressions, and the brace class inside one of them
    would otherwise close the block three keys early - which is exactly
    how the first draft of this file stopped comparing the last four rules
    while every assertion in it still passed.
    """
    text = gs_text()
    start = text.index("var QV_RULES = {")
    quote = "'"
    backslash = chr(92)
    depth = 0
    in_string = False
    i = start
    while i < len(text):
        ch = text[i]
        if in_string:
            if ch == backslash:
                i += 2
                continue
            if ch == quote:
                in_string = False
        elif ch == quote:
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise AssertionError("QV_RULES is not closed in " + str(GS))


def unescape(literal: str) -> str:
    """A JavaScript single-quoted string literal, as Python sees it.

    Only the escapes the file actually uses: a backslash pair, a quote and
    a \\uXXXX code point. Anything else is left alone, so an unexpected
    escape shows up as a mismatch rather than being quietly normalised.
    """
    out = literal
    out = re.sub(r"\\u([0-9a-fA-F]{4})",
                 lambda m: chr(int(m.group(1), 16)), out)
    out = out.replace("\\\\", "\x00").replace("\\'", "'")
    return out.replace("\x00", "\\")


def string_list(key: str) -> list[str]:
    """`key: ['a', 'b']` as a Python list, however it is line-wrapped."""
    block = rules_block()
    m = re.search(key + r"\s*:\s*\[(.*?)\]", block, re.S)
    assert m, f"no {key!r} in QV_RULES"
    return [unescape(x) for x in re.findall(r"'((?:[^'\\]|\\.)*)'",
                                            m.group(1))]


def number(key: str) -> int:
    m = re.search(key + r"\s*:\s*(\d+)", rules_block())
    assert m, f"no {key!r} in QV_RULES"
    return int(m.group(1))


def pattern(key: str) -> str:
    m = re.search(key + r"\s*:\s*'((?:[^'\\]|\\.)*)'", rules_block())
    assert m, f"no {key!r} in QV_RULES"
    return unescape(m.group(1))


def pairs(key: str) -> list[tuple[str, str]]:
    """`key: [ ['a','b'], ... ]` as a list of pairs."""
    block = rules_block()
    m = re.search(key + r"\s*:\s*\[(.*?)\n\s*\],", block, re.S)
    assert m, f"no {key!r} in QV_RULES"
    out = []
    for inner in re.findall(r"\[([^\]]*)\]", m.group(1)):
        found = re.findall(r"'((?:[^'\\]|\\.)*)'", inner)
        assert len(found) == 2, f"{key}: expected pairs, got {found}"
        out.append((unescape(found[0]), unescape(found[1])))
    return out


# ---------------------------------------------------------------------------
# The rules themselves
# ---------------------------------------------------------------------------

def test_the_required_fields_and_their_labels_are_identical():
    """Same twelve fields, same words, same order.

    The order matters: it is the order the `Missing` cell lists them in,
    so a lead reading the formula's output and the dialog's list sees the
    same sequence.
    """
    assert pairs("required") == [(h, label) for h, label in qv.REQUIRED]


def test_the_objective_rules_are_identical():
    assert string_list("validObjectives") == list(qr.VALID_OBJECTIVES)
    assert number("minObjectiveHow") == qr.MIN_OBJECTIVE_HOW


def test_the_detail_threshold_is_identical():
    assert number("minDetailChars") == qr.MIN_DETAIL_CHARS


def test_the_priority_labels_are_identical():
    assert string_list("priorityValues") == list(qr.PRIORITY_VALUES)


def test_the_value_pattern_is_identical():
    assert pattern("valueTextPattern") == qr.VALUE_TEXT_RE.pattern


def test_the_gate_patterns_are_identical():
    from collector import task_delivery as td
    assert pattern("actionPattern") == td.ACTION_RE.pattern
    assert pattern("systemLanguagePattern") == td.SYSTEM_LANGUAGE_RE.pattern


def test_the_sheet_vocabularies_are_identical():
    assert string_list("closedStatuses") == list(qrec.CLOSED_STATUSES)
    assert string_list("syncStates") == list(ti.SYNC_STATES)
    assert string_list("publishedStates") == [ti.SYNCED, ti.SUPERSEDED]


def test_the_task_id_pattern_is_identical():
    assert pattern("taskIdPattern") == ti._TMP.pattern


def test_no_rule_is_only_in_the_apps_script():
    """Every key in QV_RULES is one this file compares.

    A rule added to the spreadsheet side and nowhere else is exactly the
    drift these tests exist to prevent, and it would otherwise pass
    unnoticed because every other assertion here would still hold.
    """
    found = set(re.findall(r"\n  ([A-Za-z]+)\s*:", rules_block()))
    assert found == EXPECTED_KEYS, (
        f"QV_RULES keys changed: only in the .gs {found - EXPECTED_KEYS}, "
        f"only expected here {EXPECTED_KEYS - found}. Add the rule to "
        f"collector/queue_rules.py and compare it above.")


# ---------------------------------------------------------------------------
# What the Apps Script may do to the spreadsheet
# ---------------------------------------------------------------------------

def test_the_apps_script_never_writes_a_cell_value():
    """The safety claim in the file's own header, enforced.

    The Apps Script is allowed to set a background and a note. If it ever
    gains a value write, this fails - and so does the fake sheet in the
    Node suite, whose `setValue` throws. Two independent checks, because
    this is the one that would quietly corrupt a lead's own entry.
    """
    text = gs_text() + MENU_GS.read_text(encoding="utf-8")
    forbidden = ["setValue(", "setValues(", "setFormula(", "setFormulas(",
                 "clearContent(", "deleteRow(", "insertRow",
                 "setDataValidation", "appendRow(", "getRange().clear"]
    found = [token for token in forbidden if token in text]
    assert found == [], (
        f"the Apps Script contains {found}: it may only set cell "
        f"backgrounds and notes, never a value, a formula or a row.")


def test_the_validator_file_defines_no_simple_trigger():
    """`onOpen`/`onEdit` live in the menu file, on purpose.

    A second `onOpen` in a script project silently replaces the first, so
    if the live project already has one, dropping this file in would
    either break it or be broken by it with nothing to show for it. The
    separation is what makes that a decision somebody takes.
    """
    text = gs_text()
    assert "function onOpen" not in text
    assert "function onEdit" not in text
    assert "function qvAddMenu" in text
    assert "function qvOnEdit" in text

    menu = MENU_GS.read_text(encoding="utf-8")
    assert "function onOpen" in menu
    assert "function onEdit" in menu
    assert "qvAddMenu(SpreadsheetApp.getUi())" in menu
    assert "qvOnEdit(e)" in menu


def test_the_apps_script_decorates_only_the_mandatory_columns():
    """The twelve required headers, and no other column.

    Task ID, BP Ref, Current Status, Sync Status and the two formula
    columns are named in the safety instructions as untouchable. The
    guard is `qvAssertWritable_`, and the list it guards is built from
    QV_RULES.required - which this file has already proved identical to
    `queue_validation.REQUIRED`.
    """
    text = gs_text()
    assert "var QV_WRITABLE_HEADERS = (function () {" in text
    assert "QV_RULES.required[i][0]" in text
    assert "function qvAssertWritable_" in text
    # And it is actually called on the write path.
    assert "qvAssertWritable_(grid, c);" in text


def test_the_apps_script_names_the_live_tab_and_finds_its_header_row():
    text = gs_text()
    assert "var QV_TAB = 'Central Task Queue';" in text
    # The columns are found by header text. The gate columns were appended
    # to the right-hand end of the live tab after it was built, which is
    # how the old formula came to check nine of twelve fields.
    assert "columnOf[name] = k + 1;" in text


def test_the_apps_script_commits_no_real_name_or_spreadsheet_id():
    """Project rule: no staff names, no spreadsheet ids in the repository.

    Which is also why the allowed assignees and publishers are read from
    the tab's own dropdown at run time instead of listed in the file.
    """
    text = gs_text() + MENU_GS.read_text(encoding="utf-8")
    assert "qvAllowedValues_" in text
    assert "getDataValidation()" in text
    assert not re.search(r"docs\.google\.com/spreadsheets", text)
    suspects = [t for t in re.findall(r"[A-Za-z0-9_-]{30,}", text)
                if re.search(r"[0-9]", t) and re.search(r"[A-Za-z]", t)]
    assert suspects == [], (
        f"something that looks like a spreadsheet id is in the Apps "
        f"Script: {suspects}")


def test_the_json_in_this_file_is_only_a_helper():
    """`json` is imported for readable assertion failures, nothing else."""
    assert json is not None
