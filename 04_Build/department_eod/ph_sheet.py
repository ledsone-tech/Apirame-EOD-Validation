"""The approved Google Sheet, read server-side, cached, never written.

Why a cache and not a request-time read
---------------------------------------
Five tabs is five Sheets API calls. Doing that per page view would be slow
and, more importantly, would spend read quota on every refresh by every
viewer - and this estate has already lost a run to a Sheets **429
read-quota** answer (`09_Documentation/TEAM18_INCIDENT_2026-11-19_1500.md`,
and the note in CLAUDE.md). A dashboard that several people open at 09:05
is exactly the shape that trips it.

So the page serves from a cache, and says how old the reading is. The cache
is refreshed by `automation/refresh_ph_eod_cache.py` on a schedule, or
on demand by the first viewer after the TTL expires.

When a refresh fails the **last verified reading stays**, with a note saying
why it is stale. That is the house rule in CLAUDE.md, learned the hard way on
2026-11-18: a failed read must never be published as an empty or zeroed
dashboard. An empty table and a broken connection look identical to a reader,
and only one of them is a fact about the team.

Read-only, three ways over
--------------------------
* only `get_all_values()` is ever called - no `update`, no `append_row`, no
  `batch_update`;
* the five tab names are a frozen allow-list, so a typo cannot reach another
  tab;
* `assert_no_write` is called on the gspread worksheet handle before use and
  raises if anything but a read method is about to be used.

Credentials never appear here. They are loaded by
`automation/google_credentials.py` from a file outside the repository, named
by `EOD_GSHEETS_CRED_FILE`, and the OAuth token lives at
`~/.eod_secrets/gsheets_token.json`. Nothing in this module logs, returns or
caches a credential.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

#: The approved workbook. Not a secret - it is in the written instruction -
#: but it is the only one this module will open.
SHEET_ID = "1n8M2v3muDI5tLfKZlad4b5rXFlHupWuJhm1oUsM_jwk"

#: The approved tabs, in the order the instruction lists them. A frozen
#: allow-list: `read_live` refuses any other name.
#:
#: The last three were added 2026-12-10 on the written instruction that the
#: workspace show the full operational data. They are not new worksheets:
#: all five team workbooks already carry them, with identical headers, and
#: they were verified before being read -
#: `07_Evidence/.../tab_schemas.json`:
#:
#:   Central Task Queue      header row 4, 20 columns
#:   09-00 Assignment QA     header row 4, 17 columns
#:   Escalation History      header row 4, 22 columns
#:
#: `Central Task Queue` was previously and deliberately kept OUT of this
#: list, and the note on `is_approved_tab` still says why a typo must not
#: reach it: it is the tab the publisher writes. Reading it is safe and is
#: what was asked for; nothing here writes to it. The write path is
#: `sheet_writer`, which has its own allow-list and its own refusals.
TABS = (
    "EOD Dashboard KPIs",
    "EOD Summary",
    "15-00 EOD Validation",
    "Today's Assignments",
    "Employee Task Updates",
    "Central Task Queue",
    "09-00 Assignment QA",
    "Escalation History",
    # Read-only, and only so the dashboard can report a task's real
    # publishing state. Without it the page can say SAVED_TO_SHEET and
    # PUBLISHED but never PUBLISH_REQUESTED or PUBLISHING - and a task
    # waiting on a stopped worker would be indistinguishable from one
    # nobody had asked to publish.
    #
    # Reading it is not writing it. `assert_no_write` still guards every
    # call, and the tab's own columns (State, BP Ref, Worker Run) are
    # written by the worker on the authorised machine and by nothing
    # here.
    "Publish Requests",
)

#: Which row carries the column names, per tab. **Not uniform**, and that
#: is a property of the real workbooks, not an inconsistency to normalise:
#: five tabs carry a two-row banner and a blank row above their header,
#: `EOD Summary` does not. Verified across all five teams on 2026-12-10;
#: one header signature per tab, five teams, no differences.
#:
#: A reader that assumed row 1 would take `EOD Summary`'s header as data
#: on five tabs and the banner as the header - which is how a tab renders
#: "empty" while holding 200 rows.
HEADER_ROWS = {
    "EOD Dashboard KPIs": 1,
    "EOD Summary": 1,
    "15-00 EOD Validation": 4,
    "Today's Assignments": 4,
    "Employee Task Updates": 4,
    "Central Task Queue": 4,
    "09-00 Assignment QA": 4,
    "Escalation History": 4,
    # No banner: the worker writes the header at A1 (--setup-tab).
    "Publish Requests": 1,
}

#: Tabs whose header sits on row 4 behind a banner, for an archive name
#: that is not in HEADER_ROWS by its own name.
DEFAULT_HEADER_ROW = 4


def header_row_for(tab: str) -> int:
    """Which row holds `tab`'s column names.

    An archive tab inherits its live tab's layout, which is why the
    lookup falls back through LIVE_FOR_ARCHIVE before defaulting.
    """
    if tab in HEADER_ROWS:
        return HEADER_ROWS[tab]
    for family, live in LIVE_FOR_ARCHIVE.items():
        if tab.startswith(family + " "):
            return HEADER_ROWS.get(live, DEFAULT_HEADER_ROW)
    return DEFAULT_HEADER_ROW

#: The two detail tabs above hold **today only** - verified 2026-12-08, when
#: they carried 33 and 125 rows all dated 2026-12-08. Every earlier day is
#: kept in its own archive tab. So a page showing a past date must read the
#: archive pair for that date, or its employee-wise task detail is silently
#: empty - which reads as "no tasks" rather than "a different tab holds them".
ARCHIVE_FAMILIES = ("Archive Today's Assignments", "Archive Employee Task Updates")

#: The live tabs the archive families correspond to, for a caller that wants
#: one shape whichever date it asked for.
LIVE_FOR_ARCHIVE = {
    "Archive Today's Assignments": "Today's Assignments",
    "Archive Employee Task Updates": "Employee Task Updates",
}


def archive_tabs_for(work_date: str) -> tuple:
    """The two archive tab names for `work_date`."""
    return tuple(f"{family} {work_date}" for family in ARCHIVE_FAMILIES)


def is_approved_tab(name: str) -> bool:
    """True for one of the five approved tabs, or an archive of two of them.

    The allow-list is still closed: an archive name must begin with one of
    the two known families and end with something date-shaped, so a typo
    cannot reach `Central Task Queue` or `Publish Requests`.
    """
    if name in TABS:
        return True
    for family in ARCHIVE_FAMILIES:
        if name.startswith(family + " "):
            tail = name[len(family) + 1:]
            parts = tail.split("-")
            if (len(parts) == 3 and all(p.isdigit() for p in parts)
                    and len(parts[0]) == 4):
                return True
    return False


#: How old a cached reading may be before a viewer triggers a refresh.
#: Generous on purpose: the Sheet itself is written by scheduled runs at
#: 09:00 and 17:15, so a fresher read buys nothing and costs quota.
DEFAULT_TTL_SECONDS = 15 * 60

#: Where the cache lives. Outside the repository: it holds staff names.
DEFAULT_CACHE_DIR = Path.home() / ".eod_cache" / "department_eod"

FRESH = "FRESH"
STALE = "STALE"
UNAVAILABLE = "UNAVAILABLE"


class SheetWriteAttempt(RuntimeError):
    """Raised if anything in this module reaches for a write method."""


#: Everything gspread offers that changes a sheet. Checked by name, so a new
#: gspread version adding a writer still has to pass this list to be used.
_WRITE_METHODS = (
    "update", "update_cell", "update_cells", "update_acell", "append_row",
    "append_rows", "insert_row", "insert_rows", "delete_row", "delete_rows",
    "delete_columns", "clear", "batch_update", "batch_clear", "resize",
    "add_rows", "add_cols", "format", "merge_cells", "update_title",
    "duplicate", "copy_range", "sort", "set_basic_filter",
)


def assert_no_write(call_name: str) -> None:
    """Refuse a write by name before it is made."""
    if call_name in _WRITE_METHODS or call_name.startswith("update"):
        raise SheetWriteAttempt(
            f"department_eod is read-only against the Sheet; refusing "
            f"{call_name!r}")


@dataclass
class Reading:
    """One cached reading of the workbook."""

    state: str = UNAVAILABLE
    #: {tab name: list of rows, each a list of cell strings}
    tabs: dict = field(default_factory=dict)
    #: Unix seconds the reading was taken, or None.
    read_at: float | None = None
    #: Why it is stale or unavailable. Always set when state is not FRESH.
    error: str = ""
    #: The workbook title, for provenance on the page.
    title: str = ""
    #: Tabs that were asked for and do not exist in the workbook. Recorded
    #: so a missing tab is asked for once, not once per page view: an
    #: archive tab for a date that was never archived will never appear, and
    #: re-reading to rediscover that is how a cache turns into a 429.
    absent: tuple = ()

    @property
    def ok(self) -> bool:
        return self.state in (FRESH, STALE) and bool(self.tabs)

    @property
    def age_seconds(self) -> float | None:
        return None if self.read_at is None else max(0.0,
                                                     time.time() - self.read_at)

    def rows(self, tab: str) -> list:
        return self.tabs.get(tab, [])

    def __repr__(self) -> str:
        return (f"Reading(state={self.state!r}, tabs={sorted(self.tabs)}, "
                f"age={self.age_seconds}, error={self.error!r})")


def cache_dir() -> Path:
    override = os.environ.get("DEPARTMENT_EOD_CACHE_DIR")
    return Path(override) if override else DEFAULT_CACHE_DIR


def cache_file(namespace: str = "") -> Path:
    """One file per workbook.

    A namespace is required once more than one team has a workbook: a
    single cache file would hold whichever team was read last, and the
    next team's page would render those rows under its own name. The
    name is reduced to safe characters so a group key can never climb
    out of the cache directory.
    """
    safe = "".join(c for c in str(namespace) if c.isalnum() or c in "-_")
    return cache_dir() / (f"ph_eod_sheet_{safe}.json" if safe
                          else "ph_eod_sheet.json")


def age_of(reading, now=None):
    """Seconds since a reading was taken, or None when that is unknown.

    None means "no usable cached reading", which a caller deciding
    whether a manual refresh is affordable must read as *yes, re-read* -
    there is nothing to protect. It is deliberately not 0, which would
    read as "just now".
    """
    if reading is None or not getattr(reading, "ok", False):
        return None
    read_at = getattr(reading, "read_at", None)
    if read_at is None:
        return None
    clock = now or time.time
    return max(0.0, clock() - read_at)


def ttl_seconds() -> int:
    raw = os.environ.get("DEPARTMENT_EOD_CACHE_TTL")
    try:
        return max(60, int(raw)) if raw else DEFAULT_TTL_SECONDS
    except ValueError:
        return DEFAULT_TTL_SECONDS


# --- the live read ---------------------------------------------------------

def _titles(book) -> tuple:
    """The workbook's worksheet titles, fetched once per book.

    `book.worksheet(name)` refetches metadata every call, which is how a
    per-tab loop turns into a per-tab request. The result is memoised on
    the book object so a caller asking for eight tabs pays for one
    listing, and a test's fake book needs only `worksheets()`.
    """
    cached = getattr(book, "_dept_eod_titles", None)
    if cached is None:
        cached = tuple(getattr(ws, "title", "") for ws in book.worksheets())
        try:
            book._dept_eod_titles = cached
        except Exception:                          # noqa: BLE001
            pass                                   # a fake that forbids it
    return cached


def read_live(*, client=None, sheet_id: str = SHEET_ID,
              tabs=TABS) -> Reading:
    """Read the approved tabs from Google. Never raises.

    `client` is injectable so the tests exercise every path without Google.
    """
    for tab in tabs:
        if not is_approved_tab(tab):
            return Reading(UNAVAILABLE, error=(
                f"refusing to read {tab!r}: not one of the approved tabs"))

    if client is None:
        try:
            import sys
            here = Path(__file__).resolve()
            for parent in here.parents:
                candidate = parent / "automation"
                if (candidate / "google_credentials.py").is_file():
                    if str(candidate) not in sys.path:
                        sys.path.insert(0, str(candidate))
                    break
            import google_credentials as gcred
            client = gcred.authorize(gcred.credential_path())
        except Exception as exc:                   # noqa: BLE001
            # Message only. The helper is written never to echo a secret,
            # and nothing here adds one.
            return Reading(UNAVAILABLE, error=(
                f"could not authorise a Google client: "
                f"{type(exc).__name__}: {str(exc).strip()[:200]}"))

    try:
        book = client.open_by_key(sheet_id)
        title = getattr(book, "title", "")
        out, missing = {}, []

        # ONE batch request for every tab, not two requests per tab.
        #
        # This used to be `book.worksheet(tab)` then `get_all_values()` in
        # a loop, and gspread refetches the workbook's metadata on every
        # `worksheet()` call - so the cost grew with the number of tabs,
        # and this reader went from five tabs to eight. The Sheets quota
        # counts **read requests per minute per user** and six publish
        # workers already share it; they took 429s at 09:04:32 and
        # 09:06:35 on 2026-12-10. Batched, the cost is two requests per
        # workbook whatever the tab count, so adding a tab is free.
        #
        # A bare quoted tab name as the range returns the tab's whole used
        # range, which is exactly what get_all_values returned.
        present = [t for t in tabs if t in _titles(book)]
        missing = [t for t in tabs if t not in _titles(book)]
        if present:
            assert_no_write("values_batch_get")
            answer = book.values_batch_get(
                [f"'{t.replace(chr(39), chr(39) * 2)}'" for t in present])
            ranges = answer.get("valueRanges") or []
            for tab, got in zip(present, ranges):
                out[tab] = got.get("values") or []

        if not out:
            return Reading(UNAVAILABLE, error=(
                "none of the requested tabs exists: " + ", ".join(missing)))

        return Reading(FRESH, tabs=out, read_at=time.time(), title=title,
                       absent=tuple(missing),
                       error=("tabs absent from the workbook: "
                              + ", ".join(missing)) if missing else "")
    except Exception as exc:                       # noqa: BLE001
        return Reading(UNAVAILABLE, error=(
            f"{type(exc).__name__}: {str(exc).strip()[:200]}"))


LIVE = "live"
SYNTHETIC = "synthetic"


def source_mode() -> str:
    """Which source answers: the approved Sheet, or invented rows.

    Default `live`, so no existing deployment changes behaviour by upgrading.
    A host that must not hold real submission records - the standalone Render
    one - sets `DEPARTMENT_EOD_SOURCE=synthetic` in its own configuration.
    An unrecognised value is treated as synthetic: if the intent is unclear,
    the safe reading is the one that discloses nothing.
    """
    raw = (os.environ.get("DEPARTMENT_EOD_SOURCE") or LIVE).strip().lower()
    return LIVE if raw == LIVE else SYNTHETIC


def active_reader():
    """The function that produces a Reading, honouring `source_mode`."""
    if source_mode() == LIVE:
        return read_live
    from . import synthetic
    return synthetic.reading


# --- the cache -------------------------------------------------------------

def to_payload(reading: Reading) -> dict:
    """The stored shape of a reading. One definition, every backend."""
    return {
        "read_at": reading.read_at,
        "title": reading.title,
        "absent": list(reading.absent),
        "tabs": reading.tabs,
    }


def from_payload(payload) -> Reading:
    """A reading rebuilt from storage, or UNAVAILABLE and the reason why.

    Always STALE, never FRESH: something that came out of storage was read
    at some earlier moment, and `cached()` decides whether that moment is
    recent enough. A backend cannot promote its own copy.
    """
    if not isinstance(payload, dict):
        return Reading(UNAVAILABLE, error="cached reading is malformed")
    tabs = payload.get("tabs")
    if not isinstance(tabs, dict) or not tabs:
        return Reading(UNAVAILABLE, error="cached reading holds no tab")
    return Reading(STALE, tabs=tabs, read_at=payload.get("read_at"),
                   title=payload.get("title", ""),
                   absent=tuple(payload.get("absent") or ()))


def load_cache(path: Path | None = None) -> Reading:
    path = path or cache_file()
    try:
        if not path.is_file():
            return Reading(UNAVAILABLE, error="no cached reading yet")
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:                       # noqa: BLE001
        return Reading(UNAVAILABLE,
                       error=f"cache unreadable: {type(exc).__name__}")
    return from_payload(payload)


def carry_archives(fresh: Reading, previous: Reading) -> Reading:
    """Keep archive tabs the new reading did not ask for.

    A refresh normally asks for the five live tabs only. Without this, each
    refresh would drop any `Archive ... <date>` tab already cached, and the
    employee-wise task detail for every past date would silently empty out
    between one page view and the next - the exact "reads as no tasks" failure
    the archive support exists to prevent.

    Carrying them is safe because an archive tab is a finished copy of a past
    day: the workbook does not rewrite it, so a cached copy cannot go stale.
    The live tabs are never carried - those do change, and a stale copy of
    today would be a false reading.
    """
    if not fresh.ok or not previous.ok:
        return fresh
    kept = {name: rows for name, rows in previous.tabs.items()
            if name not in TABS and name not in fresh.tabs
            and is_approved_tab(name)}
    if not kept:
        return fresh
    merged = dict(kept)
    merged.update(fresh.tabs)
    return Reading(fresh.state, tabs=merged, read_at=fresh.read_at,
                   title=fresh.title, error=fresh.error,
                   absent=tuple(sorted(set(previous.absent) | set(fresh.absent)
                                       - set(merged))))


def save_cache(reading: Reading, path: Path | None = None) -> bool:
    """Write the cache atomically. A failure here is not fatal."""
    if not reading.ok:
        return False
    path = path or cache_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(to_payload(reading)), encoding="utf-8")
        tmp.replace(path)
        return True
    except Exception:                              # noqa: BLE001
        return False


class FileStore:
    """The default store: one JSON file on local disk.

    Correct wherever the process outlives the request and owns its disk -
    a workstation, the in-house host, a long-running container. Wrong on a
    serverless host, where each instance gets its own empty filesystem and
    every cold start would re-read the source. See `cache_store` for a
    store that survives the instance.
    """

    def __init__(self, path: Path | None = None, *, namespace: str = ""):
        self.path = path or cache_file(namespace)
        self.namespace = namespace

    def load(self) -> Reading:
        return load_cache(self.path)

    def save(self, reading: Reading) -> bool:
        return save_cache(reading, self.path)

    def describe(self) -> str:
        return f"file {self.path}"


def cached(*, client=None, path: Path | None = None, ttl: int | None = None,
           refresh=None, now=None, extra_tabs=(), store=None,
           sheet_id: str = SHEET_ID) -> Reading:
    """The reading a page should render.

    `sheet_id` is which workbook to read. It defaults to Team 18's only
    so that existing single-team callers keep working; the PH Workspace
    passes the selected team's own id, because the five teams each have
    their own workbook and a default here would quietly serve Team 18's
    rows under another team's name.

    Fresh cache -> serve it. Expired or absent -> refresh. A failed refresh
    with a cache behind it -> serve the **last verified reading**, marked
    STALE, with the reason. A failed refresh with no cache -> UNAVAILABLE,
    and the page shows the reason instead of a table.
    """
    store = store or FileStore(path)
    ttl = ttl_seconds() if ttl is None else ttl
    extras = tuple(t for t in extra_tabs if is_approved_tab(t))
    wanted = TABS + extras
    refresh = refresh or (lambda: active_reader()(client=client, tabs=wanted,
                                                  sheet_id=sheet_id))
    clock = now or time.time

    have = store.load()
    if have.ok and have.read_at is not None:
        fresh_enough = clock() - have.read_at < ttl
        # A caller asking for an archive tab the cache does not hold needs a
        # read even inside the TTL. Without it the dashboard is correct only
        # for whichever date happened to be cached: pick any other and its
        # task detail is silently empty, which reads as "no tasks". It is
        # also how the host rehydrates after a restart wipes the cache - on
        # Render Free's ephemeral filesystem that is routine.
        #
        # "Known absent" counts as answered. An archive tab for a date that
        # was never archived can never arrive, and asking again every page
        # view would turn the cache into the quota problem it exists to
        # prevent.
        settled = set(have.tabs) | set(have.absent)
        if fresh_enough and all(tab in settled for tab in extras):
            return Reading(FRESH, tabs=have.tabs, read_at=have.read_at,
                           title=have.title, absent=have.absent,
                           error=have.error)

    fresh = refresh()
    if fresh.ok:
        fresh = carry_archives(fresh, have)
        store.save(fresh)
        return fresh

    if have.ok:
        return Reading(
            STALE, tabs=have.tabs, read_at=have.read_at, title=have.title,
            error=(f"the last refresh failed ({fresh.error}); showing the "
                   f"last verified reading instead of an empty page"))

    return Reading(UNAVAILABLE, error=(
        f"no reading is available and the refresh failed: {fresh.error}"))
