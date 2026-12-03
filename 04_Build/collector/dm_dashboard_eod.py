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
# ALL submitted evidence, not only the links
# --------------------------------------------------------------------------
#
# `parse_evidence` above answers "which pages were linked". It is a URL
# scanner, so everything an employee writes under `## Evidence` that is not
# a URL is dropped. Measured over every report in `eod.daily_reports` on
# 2026-11-26: 384 evidence lines carry a URL and 2,490 do not - 87% of all
# submitted evidence was being discarded.
#
# That is not an even loss. Eight of the sixteen members submit NO URLs at
# all - their evidence is Shopify product IDs, Merchant Center IDs, variant
# IDs, campaign names and measured figures - so for those people the
# pipeline recorded no evidence whatsoever and the tab said
# NO_EVIDENCE_SUBMITTED. That is a statement about our parser presented as
# a finding about a person, which is the one thing this project repeatedly
# refuses to do.
#
# So: every non-blank line of the section is kept, exactly as written, in
# the order written. The kind is a READING AID for sorting a long cell -
# never a verdict. An IDENTIFIER line means digits that look like a store
# identifier were found in it; it does NOT mean the identifier was checked,
# resolved, or that the work was done. Resolution stays where it already
# lives, in `collector.dm_evidence`.

#: A line carrying at least one http(s) URL.
EV_LINK = "LINK"
#: A line carrying at least one store-identifier-shaped number (>= 8
#: digits): Shopify product IDs, variant IDs, Merchant Center IDs.
EV_IDENTIFIER = "IDENTIFIER"
#: A line carrying money, a percentage or a named advertising ratio.
EV_METRIC = "METRIC"
#: A line naming an advertising campaign.
EV_CAMPAIGN = "CAMPAIGN"
#: A section label the employee wrote to group the lines beneath it.
EV_HEADING = "HEADING"
#: Everything else, kept verbatim rather than thrown away.
EV_NOTE = "NOTE"

EVIDENCE_KINDS = (EV_LINK, EV_IDENTIFIER, EV_METRIC, EV_CAMPAIGN,
                  EV_HEADING, EV_NOTE)

#: `## Evidence` to the next `##` heading, or to the end of the report.
_RE_EV_SECTION = re.compile(r"^\s*#{1,6}\s*Evidence\b[^\n]*\n(.*?)"
                            r"(?=^\s*#{1,6}\s+|\Z)",
                            re.S | re.M | re.I)
#: A store identifier: eight or more digits, not part of a longer word.
_RE_STORE_ID = re.compile(r"(?<![\w-])(\d{8,})(?![\w-])")
#: Money and percentages: a figure, not a word about figures.
_RE_MONEY = re.compile(r"[£$€]\s?\d|\d\s?%")
#: The ratios and counts the ads team writes by name. A line counts as
#: a measurement only when one of these sits NEXT TO AN ACTUAL NUMBER.
#: "Engagement without meaningful conversions." is a sentence about
#: performance, not a measurement of it, and filing it as evidence
#: would pad the cell with prose the activity columns already carry.
_RE_METRIC_WORD = re.compile(
    r"\b(?:ROAS|CTR|CPA|CPC|CPM|CVR|AOV|impressions?|conversions?|"
    r"clicks?|sessions?|spend|revenue)\b", re.I)
_RE_DIGIT = re.compile(r"\d")
#: A Markdown table row. The EOD task table is written this way, and
#: its rows ARE the activity list - already carried in full by the
#: report's own activity columns. Copying them into the evidence cell
#: would duplicate that column and make both unreadable.
#:
#: But a table row is NOT automatically the task table. Measured on
#: the live source: twelve reports, mostly one member's, lay their
#: evidence URLs out in a table, and skipping every table row lost 70
#: links that `parse_evidence` had always found - a regression. So a
#: table row is dropped only when it carries nothing checkable: no
#: URL and no store identifier. A task row reading
#: `| 6 | Corrected shipping from GBP 25 to GBP 30 | 0h 15m | C |`
#: has neither and goes; a row holding a product link stays.
_RE_TABLE_ROW = re.compile(r"^\s*\|")
_RE_CAMPAIGN = re.compile(r"^\s*(?:campaign|asset\s+group|audience)\b\s*:",
                          re.I)
#: `Task 3 - ...`, `1. ...`, or a short line that ends in a colon.
_RE_HEADING = re.compile(r"^\s*(?:task\s*\d+|day\s*\d+|\d+\s*[.)])\b", re.I)
#: Leading list punctuation, including the escaped `\-` seen in the source.
_RE_BULLET = re.compile(r"^\s*(?:\\?[-*\u2022]|\d+[.)])\s*")


def evidence_section(content: str) -> str | None:
    """The raw `## Evidence` section, or None when the report has none.

    Six of the reports measured carry no such section at all. That is a
    fact about the report and is reported as one - it is never the same
    thing as a section that exists and is empty.
    """
    m = _RE_EV_SECTION.search(content or "")
    return m.group(1) if m else None


def classify_evidence_line(line: str) -> str:
    """Which reading-aid bucket a line falls in. Never a verdict.

    Order is deliberate. A Google Ads link carries a sixteen-digit
    `productId`, so LINK must be decided before IDENTIFIER or every ads
    URL would be filed as a product id. A line reading `Campaign data
    (9-22 Nov): Cost GBP 287.85, ROAS 2.25` is a measurement and is filed
    as METRIC, while `Campaign: PMax UK | ...` names one and is not.
    """
    text = (line or "").strip()
    if not text:
        return EV_NOTE
    if _RE_URL.search(text):
        return EV_LINK
    if _RE_MONEY.search(text) or (_RE_METRIC_WORD.search(text)
                                  and _RE_DIGIT.search(text)):
        return EV_METRIC
    if _RE_STORE_ID.search(text):
        return EV_IDENTIFIER
    if _RE_CAMPAIGN.search(text):
        return EV_CAMPAIGN
    if _RE_HEADING.search(text) or (len(text) <= 80 and text.endswith(":")):
        return EV_HEADING
    return EV_NOTE


@dataclass(frozen=True)
class EvidenceItem:
    """One evidence-bearing line of the report, kept verbatim."""

    #: 1-based position in the report, so the order she wrote them in
    #: survives into the sheet and can be checked back against the report.
    index: int
    kind: str
    #: Exactly as written, with only the list bullet removed.
    text: str
    #: The `## heading` this line sat under, lower-cased, or "" at the top
    #: of the report. A reader needs to know whether an identifier came
    #: from `## Evidence` or from `## What failed and why`.
    section: str = ""
    #: Store identifiers found in the line. Found, NOT resolved.
    #: Scanned with the URLs blanked out first, so the sixteen-digit
    #: `productId` inside a Google Ads link is not mistaken for a
    #: Shopify product id the employee typed.
    identifiers: tuple = ()
    #: EVERY URL on the line. One line routinely carries several -
    #: `**Evidence:** [A](url-a), [B](url-b)` is how three of the
    #: measured reports write it, and keeping only the first lost
    #: four links that `parse_evidence` had always found.
    urls: tuple = ()
    #: The first URL on the line, for callers that want just one.
    url: str = ""
    #: True when the employee herself filed this under `## Evidence`.
    declared: bool = False

    @property
    def is_link(self) -> bool:
        return self.kind == EV_LINK


#: The kinds that count as evidence wherever in the report they appear.
#: A line of reflective prose under `## Lessons learned` is commentary,
#: not evidence, and is already carried by the activity columns.
CHECKABLE_KINDS = (EV_LINK, EV_IDENTIFIER, EV_METRIC, EV_CAMPAIGN)

_RE_HEADING_LINE = re.compile(r"^\s*#{1,6}\s*(.+?)\s*$")


def parse_all_evidence(content: str) -> list[EvidenceItem]:
    """EVERY evidence-bearing line of the report, in the order written.

    Why this reads the WHOLE report and not the `## Evidence` section
    ----------------------------------------------------------------
    Measured over all 2,154 rows of `eod.daily_reports` on 2026-11-26:
    only **69** carry a `## Evidence` section at all. 2,085 do not, and
    526 of those carry URLs anyway. 5,100 distinct URLs live OUTSIDE any
    such section, under the headings the team actually uses - `## Work
    completed`, `## Task name`, `## What was tried`. Restricting to the
    section would have thrown away more than it kept, and would have been
    a regression against `parse_evidence`, which has always scanned the
    whole report.

    What counts as evidence, stated rather than implied
    ---------------------------------------------------
    * Every non-blank line inside a `## Evidence` section, because the
      employee labelled it evidence. `declared=True` on those.
    * Anywhere else: lines carrying a URL, a store identifier, a named
      campaign/asset group/audience, or a measured figure - the things a
      lead can go and check. Reflective prose is commentary, not
      evidence, and the activity columns already carry it.

    Nothing is deduplicated and nothing is truncated here. `parse_evidence`
    deduplicates URLs because it answers "which distinct pages"; this
    answers "what did the employee actually submit", and a repeated line
    is part of the submission.

    The kind is a READING AID, never a verdict. IDENTIFIER means digits
    that look like a store identifier were found - not that anything was
    resolved, checked, or done. Resolution lives in `collector.dm_evidence`.
    """
    out: list[EvidenceItem] = []
    section = ""
    in_evidence = False
    for raw in (content or "").splitlines():
        head = _RE_HEADING_LINE.match(raw)
        if head:
            section = head.group(1).strip().lower()
            in_evidence = bool(re.match(r"evidence\b", section))
            continue
        if (not in_evidence and _RE_TABLE_ROW.match(raw)
                and not _RE_URL.search(raw)
                and not _RE_STORE_ID.search(raw)):
            continue              # the activity table, not evidence
        text = _RE_BULLET.sub("", raw).strip()
        if not text:
            continue
        kind = classify_evidence_line(text)
        if not in_evidence and kind not in CHECKABLE_KINDS:
            continue
        found = tuple(u.rstrip(".,;") for u in _RE_URL.findall(text))
        bare = _RE_URL.sub(" ", text)
        out.append(EvidenceItem(
            index=len(out) + 1,
            kind=kind,
            text=text,
            section=section,
            identifiers=tuple(_RE_STORE_ID.findall(bare)),
            urls=found,
            url=found[0] if found else "",
            declared=in_evidence))
    return out


def evidence_counts(items: list) -> dict:
    """How many of each kind, for the sheet's own summary cell."""
    out: dict = {}
    for it in items:
        out[it.kind] = out.get(it.kind, 0) + 1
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
    #: EVERY line of the `## Evidence` section, not only the links.
    #: `evidence` is the deduplicated URL list the resolver consumes;
    #: this is the whole submission as the employee wrote it.
    evidence_items: list[EvidenceItem] = field(default_factory=list)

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
        rep.evidence_items = parse_all_evidence(content)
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
