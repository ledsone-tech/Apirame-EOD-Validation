"""Keep every work date on one tab, newest first, instead of on many tabs.

What this replaces
------------------
`run_live_checkpoint.write_block` cleared the whole grid and wrote only the
current day; `archive_if_other_date` copied the day it was about to destroy
to a new `Archive <tab> <date>` tab. That kept the history, but it scattered
it: five tabs to open to compare five days, and a tab list that grows
forever.

The lead asked for the obvious thing instead - today's block at the top,
yesterday under it, the day before under that, on one tab.

Why dates are grouped rather than rows appended
-----------------------------------------------
A checkpoint can run twice for the same work date: a recovery run, a
`--only` refresh, a retry after a 429. Appending would then show that date
twice with slightly different numbers and no way to tell which reading was
the real one. So the whole block for a date is replaced by the newer
reading, and every other date is left exactly as it was.

That makes a re-run idempotent, which is the property the archive index
already relies on and the reason `--recover-archive` is safe to run twice.

Blank rows are separators, never data. The grouping is by the value in the
work-date column, so a stray blank line a human left behind while reading
the tab cannot split a date in two or lose a row.
"""

from __future__ import annotations

#: One blank row between date blocks. Enough to read, cheap to parse, and
#: it is what the lead was already doing by hand.
SEPARATOR_ROWS = 1


def _blank(row: list) -> bool:
    return not any(str(c).strip() for c in row)


def date_of(row: list, date_col: int = 0) -> str:
    """The work date a row belongs to, or '' if it has none."""
    if date_col >= len(row):
        return ""
    return str(row[date_col]).strip()


def group_by_date(rows: list[list], date_col: int = 0) -> list[tuple[str, list[list]]]:
    """Rows grouped by work date, in the order the dates first appear.

    Blank rows are dropped: they are the separators this module writes, and
    carrying them into the grouping would create an empty date group that
    then gets its own separator, so the gaps would grow on every run.
    """
    out: list[tuple[str, list[list]]] = []
    index: dict[str, int] = {}
    for row in rows:
        if _blank(row):
            continue
        d = date_of(row, date_col)
        if d not in index:
            index[d] = len(out)
            out.append((d, []))
        out[index[d]][1].append(list(row))
    return out


def merge(existing: list[list], today: list[list], work_date: str,
          *, date_col: int = 0) -> list[list]:
    """Today's block first, then every other date, newest first.

    `existing` is the tab's data rows only - no banner, no header.
    `today` is the block just read, all of it for `work_date`.

    A date already present is REPLACED by `today` rather than joined, so a
    second run for the same date corrects it instead of duplicating it.
    """
    groups = [(d, rows) for d, rows in group_by_date(existing, date_col)
              if d != work_date]

    # Newest first. ISO dates sort correctly as strings, and reverse order
    # puts "" last by itself - an undated row is somebody's data, so it is
    # shown at the bottom rather than dropped.
    groups.sort(key=lambda g: g[0], reverse=True)

    out: list[list] = [list(r) for r in today if not _blank(r)]
    for _d, rows in groups:
        if out:
            out.extend([[]] * SEPARATOR_ROWS)
        out.extend(rows)
    return out


def dates_on(rows: list[list], date_col: int = 0) -> list[str]:
    """Which work dates a merged block covers, in display order."""
    return [d for d, _ in group_by_date(rows, date_col)]


def row_count(rows: list[list]) -> int:
    """Data rows, not counting separators."""
    return sum(1 for r in rows if not _blank(r))


def rebuild(rows: list[list], *, date_col: int = 0) -> list[list]:
    """Re-lay an existing block newest-date-first, nothing added or dropped.

    `merge` always puts its own block on top, which is right when one date
    has just been read and wrong when several are being folded in at once -
    the last one merged would end up first. `rebuild` takes the finished
    pile and orders it by date, so a bulk migration lands in the same shape
    a day-by-day accumulation would have produced.
    """
    groups = group_by_date(rows, date_col)
    groups.sort(key=lambda g: g[0], reverse=True)
    out: list[list] = []
    for _d, block in groups:
        if out:
            out.extend([[]] * SEPARATOR_ROWS)
        out.extend(block)
    return out
