"""
Read-only data-source access for the Yarl PH EOD Validation System.

Hard guarantees:
  * Every connection is opened with session READ ONLY.
  * Every statement is screened for mutating tokens before execution.
  * Credentials are read from files at runtime and are never logged,
    echoed, serialised into any snapshot, or returned to the browser.

Sources
  SRC-A  PH Dashboard ('ph_dashboard')        - MCP only, see data/ph_dashboard_slice.json
  SRC-B  order_management_copy (staging_ai)   - direct DSN, task + event system of record
  SRC-C  Employee My Work Sheets              - NOT ACCESSIBLE (see 11_Closure/BLOCKERS.md B-01)
  SRC-D  Listing change log                   - part of SRC-A
  SRC-E  Ramakrishnan CA Tool                 - NOT ACCESSIBLE (B-02)
  SRC-L  ledsone warehouse                    - direct DSN, live listing state for outcome checks
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import psycopg2
import psycopg2.extras

# --- credential locations (values are never printed) -----------------------

#: Kept outside the repo. Each file can be pointed at with its own variable;
#: the default folder is under the user's profile, never inside the project.
_SECRETS_DIR = Path(os.environ.get("EOD_SECRETS_DIR",
                                   Path.home() / ".eod_secrets"))
OMC_SCRIPT = Path(os.environ.get("EOD_OMC_CRED_FILE",
                                 _SECRETS_DIR / "omc_connection.py"))
LEDSONE_CRED = Path(os.environ.get("EOD_LEDSONE_CRED_FILE",
                                   _SECRETS_DIR / "ledsone_credentials.txt"))


def _read_credential_file(path: Path, env_var: str) -> str:
    """Read a credential file, naming the variable (never a value) on failure."""
    if not path.is_file():
        raise RuntimeError(
            f"credential file not found: {path}. Create it, or set "
            f"{env_var} to its location (see SETUP_AND_DEPLOYMENT.md).")
    return path.read_text(encoding="utf-8", errors="replace")

#: Mutating keywords, matched as whole words so that identifiers such as
#: created_at, updated_at or close_note are not false positives.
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
    """Reject anything that is not a single read-only statement.

    Two independent checks: the statement must START with a read verb, and
    it must contain no mutating keyword as a standalone word. String
    literals are blanked first so that data values cannot trip the guard.
    """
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


def _omc_config() -> dict:
    """Parse the DB_CONFIG literal defaults out of the supplied script.

    Environment variables are deliberately ignored so that a pilot run is
    reproducible and always targets the server the operator pointed us at.
    """
    src = _read_credential_file(OMC_SCRIPT, "EOD_OMC_CRED_FILE")
    block = re.search(r"DB_CONFIG\s*=\s*\{(.*?)\n\}", src, re.S)
    if not block:
        raise RuntimeError(f"DB_CONFIG not found in {OMC_SCRIPT}")
    cfg = {}
    for key, default in re.findall(
            r'"(\w+)":\s*os\.getenv\(\s*"[^"]+"\s*,\s*"([^"]*)"\s*\)',
            block.group(1)):
        cfg[key] = default
    missing = {"host", "port", "dbname", "user", "password"} - set(cfg)
    if missing:
        raise RuntimeError(f"incomplete DB_CONFIG, missing {sorted(missing)}")
    return cfg


def _ledsone_config() -> dict:
    cfg = {}
    wanted = {"host", "port", "database", "user", "password", "sslmode"}
    text = _read_credential_file(LEDSONE_CRED, "EOD_LEDSONE_CRED_FILE")
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].lower() in wanted:
            key = parts[0].lower()
            cfg["dbname" if key == "database" else key] = parts[1]
    missing = {"host", "port", "dbname", "user", "password"} - set(cfg)
    if missing:
        raise RuntimeError(
            f"incomplete ledsone credentials, missing {sorted(missing)}")
    return cfg


class Source:
    """A read-only cursor factory with provenance tracking."""

    def __init__(self, source_id: str, name: str, config_fn):
        self.source_id = source_id
        self.name = name
        self._config_fn = config_fn
        self._conn = None
        self.status = "NOT_CONNECTED"
        self.blocker = None
        self.queries_run = 0

    def connect(self, timeout: int = 30) -> bool:
        try:
            self._conn = psycopg2.connect(**self._config_fn(),
                                          connect_timeout=timeout)
            self._conn.set_session(readonly=True, autocommit=True)
            self.status = "CONNECTED"
            return True
        except Exception as exc:                      # noqa: BLE001
            # Message only - never the DSN, which would carry the password.
            self.status = "UNAVAILABLE"
            self.blocker = f"{type(exc).__name__}: {str(exc).strip()[:200]}"
            return False

    def query(self, sql: str, params=None) -> list[dict]:
        assert_read_only(sql)
        if self._conn is None:
            raise RuntimeError(f"{self.source_id} is not connected")
        with self._conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            self.queries_run += 1
            return [dict(r) for r in cur.fetchall()]

    def scalar(self, sql: str, params=None):
        rows = self.query(sql, params)
        if not rows:
            return None
        return next(iter(rows[0].values()))

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def provenance(self) -> dict:
        return {"source_id": self.source_id, "name": self.name,
                "status": self.status, "blocker": self.blocker,
                "queries_run": self.queries_run}

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *_exc):
        self.close()
        return False


def order_management_copy() -> Source:
    return Source("SRC-B", "order_management_copy (staging_ai)", _omc_config)


def ledsone() -> Source:
    return Source("SRC-L", "ledsone warehouse (listings, inventory)",
                  _ledsone_config)


# --- sources that are known-unavailable ------------------------------------

UNAVAILABLE_SOURCES = [
    {
        "source_id": "SRC-C",
        "name": "Employee My Work Google Sheets (column A / J / K)",
        "status": "NOT_ACCESSIBLE",
        "blocker": (
            "The operating Google account cannot open the five sheets via "
            "Drive. BUT (corrected 2026-11-05): the Sheet->Postgres Supabase "
            "feed DOES read all five - mywork_sheet_state shows read_state=OK "
            "for every member, last read 11:20 SL. So the data reaches the "
            "database even without Drive access. The four members' absent "
            "person_board_event rows mean no column-A update was entered, not "
            "that the sheet is unread: v_mywork_day_record shows 0 EOD "
            "submissions for all five on 04-05 Nov while 19 other staff "
            "submitted on 04 Nov."),
        "needed": (
            "Drive viewer access is now only a spot-audit convenience (reading "
            "a member's A/J/K verbatim at an arbitrary moment). Not required "
            "for the counts, which are sourced from the synced feed."),
        "consequence": (
            "Downgraded from CRITICAL to convenience. The near-zero updates "
            "are now a positively-evidenced submission finding confirmed by "
            "three independent systems, not an access gap."),
    },
    {
        "source_id": "SRC-E",
        "name": "Ramakrishnan CA Tool (correction quality assessments)",
        "status": "NOT_ACCESSIBLE",
        "blocker": (
            "staging_ai.ca_result_push exists but holds 0 rows. "
            "staging_ai.ca_link_watch logs 8 consecutive failures, the last "
            "on 2026-10-28, all with step=SERVER_MISSING and next=\"Prime "
            "creates server ca_dashboard once Ramakrishnan replies with host, "
            "port, database (task BOT-20261027-PRIME-CA-MCP-01)\"."),
        "needed": (
            "Host, port and database for the ca_dashboard server, plus the "
            "approved correction categories and grading rules."),
        "consequence": (
            "No correction quality result can be produced. Note also that "
            "ca_result_push has no employee column, so even once populated an "
            "agreed attribution rule is required before results can be "
            "assigned to a person."),
    },
    {
        "source_id": "SRC-F",
        "name": "Discord / EOD bot submission records",
        "status": "EXCLUDED_PENDING_POLICY",
        "blocker": (
            "Reporting policy is unresolved: the current My Work instruction "
            "says EOD is completed in the Sheet and nothing is sent to "
            "Discord, while earlier management messages referred to personal "
            "Discord updates."),
        "needed": "A written management decision on the authoritative channel.",
        "consequence": (
            "Discord is excluded from timeliness. Timeliness is computed from "
            "the Sheet poll trail only."),
    },
]
