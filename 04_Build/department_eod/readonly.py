"""The statement guard, mirrored from `collector.sources`.

Why a mirror and not an import
------------------------------
This package is vendored into a different repository - Tamilselvan's
`digitweb-eod` Django application - where `collector` does not exist. A
module that imported it would not start there, and the alternative (shipping
the whole collector package into a Django app) is far more than the one
function needed.

So the rule is the house rule already used for the Apps Script menu: mirror
it, and let a test fail the moment the two drift.
`06_QA/tests/test_department_eod_readonly_parity.py` runs both
implementations over the same corpus of statements and fails if they ever
disagree on a single one, or if `collector.sources` grows a keyword this file
does not have. **Change `collector/sources.py` first.**

The two independent checks, unchanged: a statement must START with a read
verb, and it must contain no mutating keyword as a standalone word. Quoted
literals are blanked before the keyword screen so a data value cannot trip
it; `created_at` and `close_note` are not false positives because the
keywords are matched as whole words.
"""

from __future__ import annotations

import re

#: Mutating keywords, matched as whole words. Mirrored from
#: `collector.sources._MUTATING` - keep the order, so a diff reads cleanly.
_MUTATING = (
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "grant", "revoke", "copy", "call", "merge", "reindex", "vacuum",
    "cluster", "comment", "upsert", "lock", "notify", "listen",
)

_MUTATING_RE = tuple(
    (kw, re.compile(rf"(?<![\w$]){kw}(?![\w$])", re.I)) for kw in _MUTATING)

#: A read-only statement can only begin with one of these.
_READ_VERBS = re.compile(r"^\s*(select|with|table|explain\s+select)\b", re.I)


class ReadOnlyViolation(RuntimeError):
    """Raised when a statement that could mutate data is submitted."""


def assert_read_only(sql: str) -> None:
    """Reject anything that is not a single read-only statement."""
    stripped = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    stripped = re.sub(r"--[^\n]*", " ", stripped)

    if not _READ_VERBS.match(stripped):
        raise ReadOnlyViolation(
            "a read-only statement must begin with SELECT or WITH")

    if ";" in stripped.strip().rstrip(";"):
        raise ReadOnlyViolation("multiple statements are not allowed")

    # Blank out quoted literals before keyword screening.
    scanned = re.sub(r"'(?:''|[^'])*'", "''", stripped)

    for keyword, pattern in _MUTATING_RE:
        if pattern.search(scanned):
            raise ReadOnlyViolation(
                f"refusing to run a statement containing the keyword "
                f"{keyword!r}")
