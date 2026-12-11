"""Paging, column choice and CSV for a worksheet table.

These three belong together because they share one hazard: each of them
can silently drop data and still render a page that looks right.

* **Paging** shows 25 of 300 rows. If the surrounding text still says
  "300 rows", a reader believes they are looking at all of them. So
  `Page` carries `start`, `end` and `total` and the template states all
  three.
* **Column choice** hides columns. The 23 columns of this worksheet are
  its record; hiding one in the table must never put it out of reach, so
  a hidden column stays in each row's detail and in the CSV.
* **CSV** is the one output that leaves the page, so it is the one most
  likely to be quoted later with no context. It therefore exports the
  rows the reader is authorised to see and nothing else, and it always
  writes every column - a filtered export with hidden columns silently
  dropped is how a partial file gets mistaken for the record.

Nothing here reads Google. It slices and formats what was already read
and already narrowed by role.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from .ph_tabs import OK, Table

#: Rows per page. Small enough to render fast on a phone, large enough
#: that a team's day fits on one page.
PER_PAGE = 25

#: The most a caller may ask for, so `?per=100000` cannot be used to
#: make the server render an enormous page.
MAX_PER_PAGE = 200


@dataclass(frozen=True)
class Page:
    """Which slice of the rows is on screen, stated plainly."""

    number: int = 1
    per_page: int = PER_PAGE
    total: int = 0
    pages: int = 1

    @property
    def needed(self) -> bool:
        """Whether paging changes anything. One page needs no controls."""
        return self.pages > 1

    @property
    def start(self) -> int:
        return 0 if not self.total else (self.number - 1) * self.per_page + 1

    @property
    def end(self) -> int:
        return min(self.number * self.per_page, self.total)

    @property
    def has_prev(self) -> bool:
        return self.number > 1

    @property
    def has_next(self) -> bool:
        return self.number < self.pages

    @property
    def prev(self) -> int:
        return max(1, self.number - 1)

    @property
    def next(self) -> int:
        return min(self.pages, self.number + 1)

    @property
    def window(self) -> tuple:
        """Page numbers worth showing: never more than seven."""
        if self.pages <= 7:
            return tuple(range(1, self.pages + 1))
        first, last = 1, self.pages
        lo = max(first, self.number - 2)
        hi = min(last, self.number + 2)
        got = list(range(lo, hi + 1))
        if first not in got:
            got = [first] + got
        if last not in got:
            got = got + [last]
        return tuple(got)


def read_page_number(raw, pages: int) -> int:
    """A page number from a query string, clamped into range.

    Anything unparseable is page 1. A number past the end is the last
    page rather than an empty table, because an out-of-range page that
    renders nothing reads as "no rows match", which is a different and
    wrong answer.
    """
    try:
        number = int(str(raw or "1").strip())
    except (TypeError, ValueError):
        return 1
    return max(1, min(number, max(1, pages)))


def read_per_page(raw) -> int:
    try:
        value = int(str(raw or PER_PAGE).strip())
    except (TypeError, ValueError):
        return PER_PAGE
    return max(5, min(value, MAX_PER_PAGE))


def paginate(item: Table, *, page=1, per_page=PER_PAGE):
    """One page of rows, plus what the reader must be told about it."""
    if item is None or not getattr(item, "ok", False):
        return item, Page(total=0, pages=1)

    rows = tuple(item.rows or ())
    per_page = read_per_page(per_page)
    total = len(rows)
    pages = max(1, (total + per_page - 1) // per_page)
    number = read_page_number(page, pages)
    start = (number - 1) * per_page
    kept = rows[start:start + per_page]

    sliced = Table(
        item.tab, state=item.state, header_row=item.header_row,
        columns=item.columns, rows=kept,
        # total_rows stays the worksheet's own total: it is what the
        # panel quotes as "N of M", and paging must not rewrite M.
        total_rows=item.total_rows,
        missing=item.missing, unexpected=item.unexpected,
        work_dates=item.work_dates, people=item.people,
        statuses=item.statuses, note=item.note)
    return sliced, Page(number=number, per_page=per_page,
                        total=total, pages=pages)


def chosen_columns(item: Table, raw: str) -> tuple:
    """The columns a reader asked to see, as real column names.

    An unknown name is dropped rather than erroring: a stale bookmark
    naming a column the worksheet has since renamed should still render
    the page. If nothing survives, the answer is empty and the caller
    falls back to the lead columns, never to "no columns at all".
    """
    if not raw or not item or not getattr(item, "columns", ()):
        return ()
    # Either a list (one ?cols= per checkbox) or one comma-separated
    # value. Both are real: the picker form produces the first, a
    # hand-written or bookmarked URL the second.
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    else:
        parts = [str(raw)]
    wanted = [piece.strip()
              for part in parts for piece in part.split(",")
              if piece.strip()]
    if not wanted:
        return ()
    # `?cols=all` predates the picker and is still a documented link on
    # this page. It means every column, not a column named "all".
    if len(wanted) == 1 and wanted[0].casefold() == "all":
        return tuple(item.columns)
    folded = {c.casefold(): c for c in item.columns}
    kept, seen = [], set()
    for name in wanted:
        real = folded.get(name.casefold())
        if real and real not in seen:
            seen.add(real)
            kept.append(real)
    # Keep the worksheet's own order, not the order they were typed.
    return tuple(c for c in item.columns if c in seen)


def column_choices(item: Table, shown: tuple) -> tuple:
    """Every column with whether it is currently on screen."""
    if not item or not getattr(item, "columns", ()):
        return ()
    on = {c for c in (shown or ())}
    return tuple({"name": c, "shown": c in on} for c in item.columns)


def to_csv(item: Table) -> str:
    """Every column of every row given, as CSV text.

    `item` must already be filtered and role-narrowed; this adds no
    rows and removes none. Columns are always all of them: the point of
    an export is the record, and a column hidden on screen for reading
    comfort is not a column the reader was denied.
    """
    buffer = io.StringIO()
    if item is None or not getattr(item, "columns", ()):
        return ""
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(list(item.columns))
    for row in (item.rows or ()):
        writer.writerow([str(row.get(c, "") or "") for c in item.columns])
    return buffer.getvalue()


def csv_filename(team_slug: str, tab_key: str, date: str = "") -> str:
    """A name that says what the file holds, with no spaces."""
    parts = [p for p in ("ph", team_slug or "team", tab_key or "tab",
                         (date or "").strip() or "all-dates") if p]
    safe = ["".join(ch for ch in p if ch.isalnum() or ch in "-_")
            for p in parts]
    return "-".join(s for s in safe if s) + ".csv"


def is_ok(item) -> bool:
    return bool(item is not None and getattr(item, "state", "") == OK)


def rows_for(item: Table, shown: tuple) -> tuple:
    """Each row as the cells on screen, plus every cell for the detail.

    `shown` falling back to every column is deliberate: a column list
    that filtered down to nothing must render the whole record, never an
    empty row. The detail always carries all 23, whatever is on screen,
    which is what keeps column choice a reading comfort rather than a
    way to lose data.
    """
    columns = tuple(getattr(item, "columns", ()) or ())
    if not columns:
        return ()
    on = tuple(c for c in (shown or ()) if c in columns) or columns
    return tuple({
        "cells": tuple((c, row.get(c, "")) for c in on),
        "all": tuple((c, row.get(c, "")) for c in columns),
    } for row in (getattr(item, "rows", ()) or ()))
