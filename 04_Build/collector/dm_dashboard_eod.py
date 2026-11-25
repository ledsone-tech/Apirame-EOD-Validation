"""Source D - the DM Dashboard EOD report, read-only.

Why this module exists
----------------------
Digital Marketing employees do not submit their EOD on a My Work sheet.
They submit it in the DM Dashboard, whose database is a SEPARATE server
(`dm_dashboard`, PostgreSQL 16) from `order_management_copy`. The copy that
reaches `order_management_copy.registry.dm_eod_reports` carries **name, date
and status only** - `registry.data_location` row 84 excludes the report text
by design - and the task-level history in `registry.eod_task_log` stopped on
**30 October 2026**. So neither warehouse table can answer "what did this
employee say they did today", and this reader exists to ask the source.

What it is, and what it is NOT
------------------------------
This is a **claim source**, the same class as source C (PH Daily Register)
in `collector.source_reconcile`: work an employee *says* they did. It is
**never an assignment source.** The only assignment authority remains
source A (`staging_ai.person_board_post`). Nothing here may raise an
assigned-task count.

Everything is read-only: the session is opened `readonly=True`, and no
statement in this module is anything but a SELECT.

The report is text, so every task field is PARSED
-------------------------------------------------
`eod.daily_reports` has no task table beside it. One row holds the whole
report as Markdown in `content`. Task descriptions, per-task durations,
tiers, the employee's own reported total and the evidence links are all
extracted from that text and are therefore **derived, not stored**. Every
caller must be able to tell the two apart, so `EodReport` keeps the stored
columns and the parsed values in separate attributes, and carries the
parser's warnings rather than resolving them quietly.

Two shape hazards, both observed live on 2026-11-24
---------------------------------------------------
1. The table header declares four columns (`# | Task | Time | Tier`) but
   each data row carries **five** cells, because the tier is written
   ``C | Operational Necessity``. A parser that trusts the header count
   silently loses either the duration or the tier description.
2. Evidence is a **flat list** under `## Evidence`, not a per-task column.
   Proof therefore cannot be attributed to an individual task without a
   heuristic, and this module does not invent one.

Credential
----------
Outside the repository::

    ~/Downloads/dm_dashboard.txt        (override: DM_DASHBOARD_CRED_FILE)

It holds one `READONLY_DB_URL=postgresql://...` line. **That URL is not
parseable as a URL**: the password contains `@`, `#`, `$` and `&`
un-encoded, so libpq swallows the real host and resolves everything after
the first `@` as the hostname, failing with "could not translate host
name". `load_params` matches greedily to the LAST `@` and returns keyword
parameters instead. Nothing here ever prints, logs or returns the password,
and no host, port or role is hard-coded in this repository.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

#: Source name, registered alongside the three in `collector.source_reconcile`.
DM_DASHBOARD_EOD = "DM_DASHBOARD_EOD"

#: A claim source contributes nothing to an assigned-task count.
CONTRIBUTES_ASSIGNED_COUNT = False

DEFAULT_CRED = Path.home() / "Downloads" / "dm_dashboard.txt"

#: The only tier codes `config_task_tiers` defines. An unrecognised code is
#: reported, never coerced to the nearest match.
TIER_CODES = ("S", "A", "B", "C", "D")

#: `eod.daily_reports.status` is CHECK-constrained to exactly these.
STATUSES = ("submitted", "leave")

#: `eod.daily_reports.source` is CHECK-constrained to exactly these.
PROVENANCES = ("dashboard", "admin_on_behalf", "github_import")

_RE_URL_IN_FILE = re.compile(
    r"postgres(?:ql)?://(?P<user>[^:/@\s]+):(?P<password>.*)@"
    r"(?P<host>[^:/@\s]+):(?P<port>\d+)/(?P<dbname>[^?\s\"']+)")

_RE_TIME = re.compile(r"^\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?\s*$", re.I)
_RE_TOTAL = re.compile(
    r"\*\*\s*Total\s+(?:reported\s+)?time\s*:?\s*\*\*\s*:?\s*([0-9hm\s]+)", re.I)
_RE_URL = re.compile(r"https?://[^\s\]\)]+")
_RE_TIER_INLINE = re.compile(r"^([SABCD])\s*[—–-]\s*(.+)$")


class DmDashboardError(RuntimeError):
    """Raised for a configuration or source fault, never for a finding
    about an employee."""


# --------------------------------------------------------------------------
# credential
# --------------------------------------------------------------------------

def cred_path(explicit: str | Path | None = None) -> Path:
    if explicit:
        return Path(explicit)
    env = os.environ.get("DM_DASHBOARD_CRED_FILE")
    return Path(env) if env else DEFAULT_CRED


def load_params(explicit: str | Path | None = None) -> dict:
    """Return psycopg2 keyword parameters. Never returns or logs the
    password anywhere a caller might print it by accident - it is one value
    in the returned mapping and nothing else."""
    path = cred_path(explicit)
    if not path.exists():
        raise DmDashboardError(
            f"no DM Dashboard credential at {path}. Set DM_DASHBOARD_CRED_FILE "
            f"or place the file there. This is a configuration gap, not a "
            f"source failure.")
    m = _RE_URL_IN_FILE.search(path.read_text(encoding="utf-8", errors="replace"))
    if not m:
        raise DmDashboardError(
            f"{path} holds no parseable postgres URL. Expected one "
            f"READONLY_DB_URL=postgresql://user:password@host:port/dbname line.")
    params = m.groupdict()
    params["port"] = int(params["port"])
    return params


def safe_target(explicit: str | Path | None = None) -> str:
    """A printable description of where we connect, with no credential in it."""
    p = load_params(explicit)
    return "%s@%s:%s/%s" % (p["user"], p["host"], p["port"], p["dbname"])


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------

def parse_minutes(text: str) -> int | None:
    """'3h 00m' -> 180. Returns None when the cell is not a duration, so a
    caller can report it rather than treat an unreadable cell as zero."""
    m = _RE_TIME.match((text or "").replace("—", "").strip())
    if not m or (m.group(1) is None and m.group(2) is None):
        return None
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def format_minutes(mins: int | None) -> str | None:
    return None if mins is None else "%dh %02dm" % (mins // 60, mins % 60)


@dataclass(frozen=True)
class EodTask:
    index: int
    description: str
    time_raw: str
    minutes: int | None
    tier_code: str | None
    tier_description: str | None

    @property
    def tier_recognised(self) -> bool:
        return self.tier_code in TIER_CODES


def parse_tasks(content: str) -> tuple[list[EodTask], list[str]]:
    """Parse the Markdown task table. Returns (tasks, warnings).

    Warnings are facts a reviewer must see - an unparseable duration, an
    unrecognised tier, a row whose cell count disagrees with the header.
    They are never resolved silently, because the quiet resolution is what
    turns a formatting change into a wrong number.
    """
    tasks: list[EodTask] = []
    warnings: list[str] = []
    for raw in (content or "").splitlines():
        line = raw.strip()
        if not (line.startswith("|") and line.endswith("|")):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or set("".join(cells)) <= set("-: "):
            continue                                   # separator row
        if cells[0].lower() in ("#", "no", "no."):
            continue                                   # header row
        if not re.fullmatch(r"\d+", cells[0]):
            warnings.append("table row with a non-numeric index: %r" % (cells[:2],))
            continue

        index = int(cells[0])
        description = cells[1] if len(cells) > 1 else ""
        time_raw = cells[2] if len(cells) > 2 else ""
        tier_code: str | None = None
        tier_description: str | None = None

        rest = cells[3:]
        if rest:
            first = rest[0].strip()
            if first.upper() in TIER_CODES:
                # The 5-cell shape: tier code and description are separate
                # cells because the author wrote 'C | Operational Necessity'.
                tier_code = first.upper()
                tier_description = rest[1].strip() if len(rest) > 1 else None
            else:
                inline = _RE_TIER_INLINE.match(first)
                if inline:
                    tier_code, tier_description = inline.group(1), inline.group(2)
                else:
                    tier_description = first
                    warnings.append(
                        "row %d: no tier code recognised in %r" % (index, first))

        minutes = parse_minutes(time_raw)
        if minutes is None and time_raw:
            warnings.append("row %d: unparseable duration %r" % (index, time_raw))
        if not description:
            warnings.append("row %d: empty task description" % index)
        if len(cells) != 4:
            warnings.append(
                "row %d: %d cells against a 4-column header" % (index, len(cells)))

        tasks.append(EodTask(index, description, time_raw, minutes,
                             tier_code, tier_description))
    return tasks, warnings


def parse_reported_total(content: str) -> tuple[str | None, int | None]:
    """The employee's OWN total, as written. This is the only reported total
    that exists anywhere - no column holds it."""
    m = _RE_TOTAL.search(content or "")
    if not m:
        return None, None
    raw = m.group(1).strip()
    return raw, parse_minutes(raw)


@dataclass(frozen=True)
class Evidence:
    url: str
    base: str
    site: str
    had_query: bool


def parse_evidence(content: str) -> list[Evidence]:
    """Distinct evidence targets. A Markdown link repeats the URL as both
    label and href, and the href often carries a tracking query, so the
    same page would otherwise be counted twice."""
    out: list[Evidence] = []
    seen: set[str] = set()
    for u in _RE_URL.findall(content or ""):
        u = u.rstrip(".,;")
        base = u.split("?")[0]
        if base in seen:
            continue
        seen.add(base)
        site = re.sub(r"^https?://", "", base).split("/")[0]
        out.append(Evidence(u, base, site, "?" in u))
    return out


# --------------------------------------------------------------------------
# the report
# --------------------------------------------------------------------------

@dataclass
class EodReport:
    """One `eod.daily_reports` row, with stored columns and parsed values
    kept apart on purpose."""

    # stored columns
    report_id: int
    member_name: str
    staff_key: str | None
    report_date: date
    status: str
    content: str
    word_count: int
    content_hash: str
    provenance: str                 # the `source` column
    submitted_by: str | None
    submitted_at: datetime          # `created_at` - the real submission time
    updated_at: datetime
    version_count: int

    # parsed values
    tasks: list[EodTask] = field(default_factory=list)
    parse_warnings: list[str] = field(default_factory=list)
    reported_total_raw: str | None = None
    reported_total_minutes: int | None = None
    evidence: list[Evidence] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: tuple, version_count: int) -> "EodReport":
        (rid, member, skey, rdate, status, content, wc, chash,
         provenance, by, created, updated) = row
        rep = cls(report_id=rid, member_name=member, staff_key=skey,
                  report_date=rdate, status=status, content=content,
                  word_count=wc, content_hash=chash, provenance=provenance,
                  submitted_by=by, submitted_at=created, updated_at=updated,
                  version_count=version_count)
        rep.tasks, rep.parse_warnings = parse_tasks(content)
        rep.reported_total_raw, rep.reported_total_minutes = \
            parse_reported_total(content)
        rep.evidence = parse_evidence(content)
        return rep

    # -- derived, all explicitly named as such ----------------------------

    @property
    def task_count(self) -> int:
        return len(self.tasks)

    @property
    def calculated_minutes(self) -> int:
        return sum(t.minutes or 0 for t in self.tasks)

    @property
    def tasks_without_duration(self) -> int:
        return sum(1 for t in self.tasks if t.minutes is None)

    @property
    def totals_agree(self) -> bool | None:
        """None when the employee stated no total - that is 'cannot be
        checked', which is not the same as 'disagrees'."""
        if self.reported_total_minutes is None:
            return None
        return self.reported_total_minutes == self.calculated_minutes

    @property
    def unrecognised_tiers(self) -> int:
        return sum(1 for t in self.tasks if not t.tier_recognised)

    @property
    def edited_after_submission(self) -> bool:
        return self.updated_at > self.submitted_at

    @property
    def is_leave(self) -> bool:
        return self.status == "leave"


# --------------------------------------------------------------------------
# the reader
# --------------------------------------------------------------------------

Q_REPORT = """
SELECT id, member_name, staff_key, report_date, status, content, word_count,
       content_hash, source, submitted_by, created_at, updated_at
FROM eod.daily_reports
WHERE member_name = %s AND report_date = %s
"""

Q_VERSIONS = "SELECT count(*) FROM eod.report_versions WHERE report_id = %s"

Q_MEMBER = """
SELECT member_name, staff_key, display_name, team, active,
       first_report_date, last_report_date
FROM eod.members WHERE member_name = %s
"""

Q_MEMBERS_ACTIVE = """
SELECT member_name, staff_key, display_name, team, active,
       first_report_date, last_report_date
FROM eod.members WHERE active ORDER BY team, member_name
"""


class DmDashboardReader:
    """Read-only reader for the DM Dashboard EOD source.

    Use as a context manager. The session is opened read-only, so a stray
    write would be refused by the server as well as absent from the code.
    """

    def __init__(self, cred_file: str | Path | None = None,
                 psycopg2_module=None, sslmode: str = "require"):
        self._cred = cred_file
        self._sslmode = sslmode
        self._pg = psycopg2_module
        self._conn = None

    def __enter__(self) -> "DmDashboardReader":
        if self._pg is None:
            import psycopg2 as _pg
            self._pg = _pg
        try:
            self._conn = self._pg.connect(
                sslmode=self._sslmode, connect_timeout=15,
                **load_params(self._cred))
        except Exception as exc:                       # source fault, not a finding
            raise DmDashboardError(
                "DM Dashboard unreachable (%s). Report SOURCE_UNAVAILABLE; never "
                "report zero work." % type(exc).__name__) from exc
        self._conn.set_session(readonly=True, autocommit=False)
        cur = self._conn.cursor()
        cur.execute("SET TIME ZONE 'Asia/Colombo'")
        cur.close()
        return self

    def __exit__(self, *exc):
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        return False

    def _one(self, sql, args):
        cur = self._conn.cursor()
        cur.execute(sql, args)
        row = cur.fetchone()
        cur.close()
        return row

    def member(self, member_name: str) -> dict | None:
        row = self._one(Q_MEMBER, (member_name,))
        if row is None:
            return None
        keys = ("member_name", "staff_key", "display_name", "team", "active",
                "first_report_date", "last_report_date")
        return dict(zip(keys, row))

    def active_members(self) -> list[dict]:
        cur = self._conn.cursor()
        cur.execute(Q_MEMBERS_ACTIVE)
        keys = ("member_name", "staff_key", "display_name", "team", "active",
                "first_report_date", "last_report_date")
        out = [dict(zip(keys, r)) for r in cur.fetchall()]
        cur.close()
        return out

    def report(self, member_name: str, work_date: str | date) -> EodReport | None:
        """The report for one member on one date, or None.

        None means NO ROW. It does not mean the employee failed to submit -
        the caller must compare the clock against the submission pattern
        before saying anything about compliance.
        """
        row = self._one(Q_REPORT, (member_name, str(work_date)))
        if row is None:
            return None
        versions = self._one(Q_VERSIONS, (row[0],))[0]
        return EodReport.from_row(row, versions)

    def submission_times(self, member_name: str, limit: int = 20) -> list[tuple]:
        """Recent (report_date, submitted_at) pairs - the evidence for when
        this person normally files, which is what makes 'not yet submitted'
        distinguishable from 'missing'."""
        cur = self._conn.cursor()
        cur.execute("""
            SELECT report_date, created_at, status
            FROM eod.daily_reports WHERE member_name = %s
            ORDER BY report_date DESC LIMIT %s
        """, (member_name, limit))
        rows = cur.fetchall()
        cur.close()
        return rows
