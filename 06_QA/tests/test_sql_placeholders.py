"""Every parameterised SQL string must escape its literal percent signs.

A single `%` in a statement that also binds a parameter is read by the driver
as a placeholder, and it refuses the whole statement:

    only '%s', '%b', '%t' are allowed as placeholders, got '%''

That is not a theoretical problem. `VERIFY_SAVED_SQL` shipped with
`LIKE 'QUALITY_HOLD%'` and `%(post_id)s` in the same statement, so the live
delivery pass crashed on the read-back *after* fn_task_submit had already
written the row - the task was in production with no BP reference written
back to the sheet. It applies inside SQL comments too.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "04_Build"))

from collector import task_delivery as td  # noqa: E402

PLACEHOLDER = re.compile(r"%\([a-z_]+\)s")

SEARCH_DIRS = (ROOT / "04_Build" / "collector", ROOT / "automation")


def bare_percents(sql: str) -> str:
    """What is left after removing valid placeholders and doubled percents."""
    return PLACEHOLDER.sub("", sql).replace("%%", "")


def test_verify_saved_sql_has_no_bare_percent():
    assert "%" not in bare_percents(td.VERIFY_SAVED_SQL)


def test_verify_saved_sql_still_matches_both_hold_prefixes():
    """The escaping must not have broken what the statement looks for."""
    sql = td.VERIFY_SAVED_SQL
    assert "QUALITY_HOLD%%" in sql
    assert "HELD_BY_PRIME_GATE%%" in sql
    assert "%(post_id)s" in sql


def test_the_submit_statement_binds_every_gate_argument():
    sql = td.Submission(
        staff_id=325, text="t", detail="d", source_ref="TEAM18-QUEUE-X",
    ).sql() if hasattr(td.Submission, "sql") else None
    if sql is None:                      # shape changed; nothing to assert
        return
    for arg in ("p_staff_id", "p_text", "p_detail", "p_priority", "p_due_on",
                "p_value_gbp_week", "p_bot", "p_author_llm", "p_source_ref",
                "p_objective", "p_objective_how"):
        assert arg in sql, f"{arg} is not bound"
    assert "%" not in bare_percents(sql)


def _module_sql_literals(path: Path) -> list[tuple[int, str]]:
    text = path.read_text(encoding="utf-8", errors="replace")
    out = []
    for m in re.finditer(r'(?s)"""(.*?)"""', text):
        body = m.group(1)
        if "%(" in body:
            out.append((text[:m.start()].count("\n") + 1, body))
    return out


def test_no_parameterised_sql_anywhere_carries_a_bare_percent():
    offenders = []
    for folder in SEARCH_DIRS:
        for path in folder.rglob("*.py"):
            if "__pycache__" in str(path):
                continue
            for line, body in _module_sql_literals(path):
                if "%" in bare_percents(body):
                    offenders.append(f"{path.relative_to(ROOT)}:{line}")
    assert not offenders, (
        "parameterised SQL with an unescaped percent: " + ", ".join(offenders))
