"""Writing a Digital Marketing report into the DM workbook, and nowhere else.

Every write in this module passes three checks before it happens, in this
order, and none of them is optional:

1. **`workbook_guard.assert_target`** - is this workbook the one team
   `dm` is configured for? Checked once per run, before the writer
   exists, and again on construction, because the cheapest place to
   catch a cross-team write is before a single cell has moved.
2. **`is_writable`** - is this tab one a checkpoint may write? The
   `Central Task Queue` is an INPUT tab. A run that rewrote it would
   overwrite whatever the lead typed between the two checkpoints, so it
   is refused by name rather than by convention.
3. **`activated`** - has a human turned live writing on for this team?
   Implemented by a flag in the credential file outside the repo, not by
   a command-line flag alone, so that `--live` typed by accident cannot
   publish.

And one that happens after: **read-back**. What came back must be what
was sent, or the run fails. Google accepting a request has never meant
the values landed.

The rule the 2026-11-18 incident bought
---------------------------------------
`preserve()` exists because a failed login once became `posts_today = []`,
`write_block` cleared the grid before writing, and six verified
assignments were deleted and reported as five employees with no work -
with status OK and exit 0, because "OK" only ever meant "Google accepted
what we sent". A source that did not answer has no rows, and no rows is
not zero rows. So a tab whose source failed is **touched, not cleared**:
one cell carries the reason, every data row stays exactly as the last
good run left it.
"""

from __future__ import annotations

import json
import time as _time
from dataclasses import dataclass, field

from . import dm_workbook as dw
from . import history_block as hist
from . import team_profile as tp
from . import workbook_guard as wg


class DmWriteError(RuntimeError):
    """A write that must not happen. The message is safe to show."""


class NotActivated(DmWriteError):
    """Live writing has not been turned on for this team."""


#: Where the activation flag lives: the team's credential file, outside
#: the repo. A tracked file would make turning publishing on a code
#: change that a review could wave through.
ACTIVATION_KEY = "live_reporting_enabled"


def is_activated(profile: tp.TeamProfile | None = None) -> tuple[bool, str]:
    """`(activated, why_not)` for this team.

    Absent, unreadable or false all mean NOT activated. An unknown
    answer is never read as permission.
    """
    profile = profile or tp.get_profile("dm")
    path = profile.delivery_file
    import os
    override = os.environ.get(profile.delivery_env)
    if override:
        path = type(path)(override)
    if not path.is_file():
        return False, (f"no delivery file at {path}, so live reporting "
                       f"has never been turned on for team "
                       f"{profile.key!r}")
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return False, f"{path} could not be read ({type(exc).__name__})"
    if cfg.get(ACTIVATION_KEY) is True:
        return True, ""
    return False, (
        f"{path.name} does not set {ACTIVATION_KEY} true. Turning live "
        f"reporting on is a deliberate human act: edit that file, "
        f"outside the repository. Until then every run is a dry run, "
        f"whatever flags it was given.")


def retry(fn, *, attempts: int = 3, base: float = 2.0, sleep=None):
    """Try again where trying again can help, and not where it cannot.

    A 429 or a 5xx is worth a second attempt; a 401/403 will be refused
    identically in five seconds and the checkpoint has a cutoff to meet.
    """
    snooze = sleep or _time.sleep
    last = None
    for i in range(max(1, attempts)):
        try:
            return fn()
        except Exception as exc:                        # noqa: BLE001
            last = exc
            text = f"{type(exc).__name__}: {exc}"
            permanent = any(code in text for code in
                            ("401", "403", "PERMISSION_DENIED",
                             "UNAUTHENTICATED", "insufficient authentication"))
            if permanent or i + 1 >= max(1, attempts):
                raise
            snooze(base * (2 ** i))
    raise last if last else RuntimeError("retry exhausted")


@dataclass
class DmSheetWriter:
    """Writes value blocks into the DM workbook, and reads them back."""

    book: object
    profile: tp.TeamProfile
    dry_run: bool = True
    written: list = field(default_factory=list)
    preserved: list = field(default_factory=list)
    read_back: dict = field(default_factory=dict)
    refused: list = field(default_factory=list)

    def __post_init__(self) -> None:
        # Guard 1. Before a single cell moves.
        self.target = wg.assert_target(self.book, self.profile)

    # -- guards ----------------------------------------------------------

    @staticmethod
    def is_writable(title: str) -> bool:
        return title in dw.WRITABLE_TABS

    def _assert_writable(self, title: str) -> None:
        if title in dw.INPUT_TABS:
            raise DmWriteError(
                f"refusing to write {title!r}: it is an INPUT tab. A "
                f"checkpoint that rewrote it would overwrite whatever "
                f"the lead typed between the two checkpoints.")
        if not self.is_writable(title):
            raise DmWriteError(
                f"refusing to write {title!r}: it is not a Digital "
                f"Marketing reporting tab. Writable: "
                f"{', '.join(dw.WRITABLE_TABS)}")

    def _assert_live_allowed(self) -> None:
        if self.dry_run:
            return
        ok, why = is_activated(self.profile)
        if not ok:
            raise NotActivated(why)

    # -- writes ----------------------------------------------------------

    def write_block(self, title: str, rows: list[list],
                    *, start_row: int = dw.R_DATA,
                    work_date: str = "") -> bool:
        """Write this tab's data block. Returns True when it landed.

        For a tab in `dw.HISTORY_TABS` the block ACCUMULATES: today's rows
        go on top and every other work date is kept underneath, newest
        first, through `collector.history_block.merge`. For every other tab
        the data region is replaced, which is correct because those tabs
        say in their own `Collected At` that they are a picture of now.

        `work_date` is required for a history tab and refused if absent -
        the merge groups on it, and merging against `''` would treat the
        whole tab as one undated block and then replace it.
        """
        self._assert_writable(title)
        self._assert_live_allowed()
        if self.dry_run:
            self.written.append(title)
            return True

        if title in dw.HISTORY_TABS and not str(work_date).strip():
            raise DmWriteError(
                f"refusing to write {title!r} without a work date: it is a "
                f"history tab, and the merge that preserves the other dates "
                f"groups on that value. Writing blind would collapse every "
                f"previous business date into one block and replace it.")

        ws = retry(lambda: self.book.worksheet(title))
        width = len(dw.spec(title).headers)
        end_col = _col(width)

        if title in dw.HISTORY_TABS:
            # One extra read, and it is the thing that stops a run which
            # clears the grid from destroying the record it exists to keep.
            try:
                old = retry(lambda: ws.get_values(
                    f"A{start_row}:{end_col}"
                    f"{max(ws.row_count or 0, start_row)}"))
            except Exception:                           # noqa: BLE001
                # A tab whose history cannot be READ is a tab whose history
                # cannot be preserved. Writing today's block alone would
                # silently delete it, so the run fails instead.
                raise
            # `merge` returns separators as zero-width rows and the grid
            # pads every row out to `width`, so a ragged row would fail the
            # read-back against what was sent. Normalised here, where the
            # width is known.
            # `merge` puts the block it was just handed on TOP, which
            # is right when today's checkpoint has just read today -
            # and wrong when dates are written one after another, as
            # a backfill does. Writing 25 Nov after 26 Nov left 25 Nov
            # first, so the tab opened on the older day.
            #
            # `rebuild` orders the finished pile by date, newest
            # first. Running it after `merge` makes the result
            # independent of the order the dates happened to be
            # written in: the tab a backfill leaves is the same tab a
            # day-by-day accumulation would have produced. For the
            # scheduled run - one date, today - it changes nothing,
            # because today's date already sorts first.
            merged = hist.rebuild(
                hist.merge(old, rows, str(work_date).strip()))
            rows = [list(r) + [""] * (width - len(r))
                    for r in merged]

        # Clear only the data region, sized from the sheet's own
        # dimensions rather than from a full read: the quota counts
        # REQUESTS, and a full read of nine tabs is how the 429 happened.
        last = max(ws.row_count, start_row + len(rows))
        retry(lambda: ws.batch_clear(
            [f"A{start_row}:{end_col}{last}"]))
        if rows:
            retry(lambda: ws.update(
                rows, f"A{start_row}:{end_col}{start_row + len(rows) - 1}"))
        self.written.append(title)

        got = retry(lambda: ws.get_values(
            f"A{start_row}:{end_col}{start_row + max(len(rows), 1) - 1}"))
        ok = _same(got, rows)
        self.read_back[title] = ok
        if not ok:
            raise DmWriteError(
                f"read-back failed on {title!r}: what came back is not "
                f"what was sent. Google accepting a request has never "
                f"meant the values landed.")
        return True

    def append_rows(self, title: str, rows: list[list],
                    *, key_columns: tuple[int, ...] | None = None) -> int:
        """Append to an append-only tab, skipping keys already present.

        The duplicate guard reads only the KEY columns, not the whole tab,
        because the read quota counts requests and this runs on every tab
        that keeps history. It is still one request: the range spans
        column A to the last key column.

        The key is `dm_workbook.dedupe_key(title)` - column A for the
        three tabs that carry their own id there, and
        `(Work Date, Source)` for `Source Health`, whose column A is a
        date every row of that date shares. Passing `key_columns`
        overrides it, which only a test should need.
        """
        self._assert_writable(title)
        self._assert_live_allowed()
        if not rows:
            return 0
        if self.dry_run:
            self.written.append(title)
            return len(rows)

        ws = retry(lambda: self.book.worksheet(title))
        cols = key_columns or dw.dedupe_key(title)
        span = max(cols)
        if span == 1:
            existing = {_row_key([v], (1,))
                        for v in retry(lambda: ws.col_values(1))}
        else:
            grid = retry(lambda: ws.get_values(
                f"A1:{_col(span)}{max(ws.row_count or 1, 1)}"))
            existing = {_row_key(r, cols) for r in grid}
        fresh = [r for r in rows if _row_key(r, cols) not in existing]
        if not fresh:
            return 0
        date_col = dw.newest_first_column(title)
        if date_col is None:
            retry(lambda: ws.append_rows(fresh, value_input_option="RAW"))
            self.written.append(title)
            return len(fresh)

        # This tab is READ newest-day-first, and appending puts the
        # new day at the bottom. So the data region is re-laid
        # instead: existing rows plus the fresh ones, ordered by
        # work date descending.
        #
        # Nothing is dropped and nothing is deduplicated here beyond
        # the key check above - this re-orders the rows that were
        # already going to be on the tab. A row whose date cell is
        # blank keeps its place at the BOTTOM rather than being
        # dropped: it is somebody's data even when we cannot date it.
        first_data = dw.spec(title).header_row + 1
        width = len(dw.spec(title).headers)
        full = retry(lambda: ws.get_values(
            f"A{first_data}:{_col(width)}"
            f"{max(ws.row_count or first_data, first_data)}"))
        kept = [r for r in full if any(str(c).strip() for c in r)]
        combined = kept + [list(r) for r in fresh]
        combined = [list(r) + [""] * (width - len(r))
                    for r in combined]
        combined.sort(
            key=lambda r: (str(r[date_col - 1]).strip() != "",
                           str(r[date_col - 1]).strip()),
            reverse=True)
        last = max(ws.row_count, first_data + len(combined))
        retry(lambda: ws.batch_clear(
            [f"A{first_data}:{_col(width)}{last}"]))
        retry(lambda: ws.update(
            combined,
            f"A{first_data}:{_col(width)}"
            f"{first_data + len(combined) - 1}",
            value_input_option="RAW"))
        self.written.append(title)
        return len(fresh)

    def preserve(self, title: str, reason: str) -> None:
        """Hold a tab: touch one cell, clear nothing.

        The last verified reading stays exactly where it is. This is the
        whole of the 2026-11-18 lesson in one method.
        """
        self._assert_writable(title)
        self.preserved.append(title)
        if self.dry_run:
            return
        ws = retry(lambda: self.book.worksheet(title))
        retry(lambda: ws.update([[f"HELD: {reason}"]],
                                f"A{dw.R_NOTE}"))


#: Joins the key columns of a row. A unit separator, so a value that
#: happens to contain a comma or a colon cannot forge another row's key.
_KEY_SEP = "\x1f"


def _row_key(row: list, cols: tuple[int, ...]) -> str:
    """The duplicate-guard key for one row.

    Values are stripped on BOTH sides of the comparison, because Google
    hands back whatever a human left in a cell and a trailing space must
    not defeat the guard.
    """
    return _KEY_SEP.join(
        str(row[c - 1]).strip() if len(row) >= c else "" for c in cols)


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _same(got: list[list], sent: list[list]) -> bool:
    """Compare what came back with what was sent, tolerantly but fairly.

    Google trims trailing empties off a row and returns everything as
    text, so both sides are normalised the same way. A genuine
    difference in a value still fails.
    """
    def norm(block):
        out = []
        for row in block:
            cells = ["" if c is None else str(c).strip() for c in row]
            while cells and cells[-1] == "":
                cells.pop()
            out.append(cells)
        while out and not out[-1]:
            out.pop()
        return out
    return norm(got) == norm(sent)
