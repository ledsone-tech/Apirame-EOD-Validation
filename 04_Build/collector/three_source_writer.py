"""Writing the five three-source tabs, or refusing to.

The tabs were prepared by hand, so this writer's first job is to check
that what is in front of it is what it was built for. It validates
before it writes, upserts on a stable key rather than clearing, and
reads back what it sent.

Four refusals, and what each one prevents
-----------------------------------------
* **Header mismatch.** A tab whose columns have been reordered would be
  written correctly cell by cell and wrongly row by row - every value
  one column out, every row looking plausible. The writer names the
  differing columns and writes nothing.
* **Wrong workbook.** The target is checked against the configured
  staging id before anything moves, the same guard
  `collector.workbook_guard` gives the DM workbook. Writing a staging
  report into production is a one-character mistake otherwise.
* **Schema version.** `A1` carries `SCHEMA_VERSION`. A tab stamped for
  an older version is refused, because a half-migrated tab looks
  populated and reconciles to nothing.
* **Unreadable existing data.** An upsert needs to know what is already
  there. A failed read is not an empty tab, so it raises instead of
  appending everything a second time.

Why upsert and not clear-and-write
----------------------------------
These tabs are append-only across work dates: the lead compares days on
them. `write_block` on the other tabs clears its grid first, which is
right for a snapshot and wrong here - a 429 between the clear and the
write would leave the tab empty, and on 2026-11-18 exactly that kind of
sequence deleted six verified assignments. So rows are merged by key:
a new work date appends, a rerun of the same one updates in place, and
nothing is ever cleared.
"""

from __future__ import annotations

import time as _time
from dataclasses import dataclass, field

from . import three_source_report as tsr

#: Outcomes the runner reports and the log records.
WRITTEN = "WRITTEN"
UNCHANGED = "UNCHANGED"
REFUSED_HEADERS = "REFUSED_HEADER_MISMATCH"
REFUSED_SCHEMA = "REFUSED_SCHEMA_VERSION"
REFUSED_MISSING_TAB = "REFUSED_TAB_NOT_FOUND"
REFUSED_UNREADABLE = "REFUSED_EXISTING_DATA_UNREADABLE"
PARTIAL = "PARTIAL_WRITE"


class ThreeSourceWriteError(RuntimeError):
    """A write that must not happen. The message is safe to show."""


@dataclass
class TabResult:
    title: str
    state: str
    rows_appended: int = 0
    rows_updated: int = 0
    detail: str = ""
    read_back_ok: bool | None = None


@dataclass
class WriteReport:
    dry_run: bool
    results: list = field(default_factory=list)
    wrote_to_google: bool = False

    @property
    def refused(self) -> list:
        return [r for r in self.results if r.state.startswith("REFUSED")]

    @property
    def ok(self) -> bool:
        return not self.refused and not any(
            r.state == PARTIAL for r in self.results)


def retry(fn, *, attempts: int = 3, base: float = 2.0, sleep=None):
    """Try again where it can help, and not where it cannot.

    A 429 or a 5xx is worth another attempt. A 401, 403 or 404 will
    answer identically in five seconds and a checkpoint has a cutoff to
    meet, so it surfaces at once.
    """
    snooze = sleep or _time.sleep
    for i in range(max(1, attempts)):
        try:
            return fn()
        except Exception as exc:                        # noqa: BLE001
            text = f"{type(exc).__name__}: {exc}"
            permanent = any(code in text for code in
                            ("401", "403", "404", "PERMISSION_DENIED",
                             "UNAUTHENTICATED", "insufficient"))
            if permanent or i + 1 >= max(1, attempts):
                raise
            snooze(base * (2 ** i))


def validate_headers(live: list, spec: tsr.TabSpec) -> tuple[bool, str]:
    """`(ok, detail)`. Names what differs, never adapts to it."""
    got = [str(c).strip() for c in (live or [])]
    want = list(spec.headers)
    # Trailing blanks are the sheet's, not a difference.
    while got and got[-1] == "":
        got.pop()
    if got == want:
        return True, ""

    missing = [h for h in want if h not in got]
    extra = [h for h in got if h not in want]
    misplaced = [f"{h} at {got.index(h) + 1}, expected "
                 f"{want.index(h) + 1}"
                 for h in want if h in got
                 and got.index(h) != want.index(h)]
    bits = []
    if missing:
        bits.append(f"missing {missing}")
    if extra:
        bits.append(f"unexpected {extra}")
    if misplaced:
        bits.append(f"out of position: {misplaced[:4]}")
    if not bits:
        bits.append(f"expected {len(want)} columns, found {len(got)}")
    return False, "; ".join(bits)


def merge_rows(existing: list | None, new_rows: list,
               key_index: int, *,
               sort_index: int | None = None) -> tuple[list, int, int]:
    """`(all_rows, appended, updated)` — upsert by the key column.

    `existing=None` raises: an upsert that cannot see what is there
    would append every row a second time.

    `sort_index` orders the result by that column, **descending**, so the
    newest work date is the first row. The sort is STABLE, so rows sharing
    a date keep the order they were added in - the employee order a reader
    is used to does not shuffle from one run to the next. A blank or
    unparseable value sorts LAST rather than first: a row we cannot date
    must not displace the day the tab is opened for.
    """
    if existing is None:
        raise ThreeSourceWriteError(
            "the tab's existing rows could not be read. Refusing to "
            "merge into an empty history: every row would be appended a "
            "second time.")

    by_key: dict = {}
    order: list = []
    for row in existing:
        if not row or key_index >= len(row):
            continue
        key = str(row[key_index]).strip()
        if not key:
            continue
        by_key[key] = list(row)
        order.append(key)

    appended = updated = 0
    for row in new_rows:
        key = str(row[key_index]).strip()
        if not key:
            raise ThreeSourceWriteError(
                f"a row has no value in the key column "
                f"(index {key_index}); it could never be updated without "
                f"duplicating: {row[:3]}")
        if key in by_key:
            if by_key[key] != list(row):
                by_key[key] = list(row)
                updated += 1
        else:
            by_key[key] = list(row)
            order.append(key)
            appended += 1

    merged = [by_key[k] for k in order]
    if sort_index is not None:
        def _when(row):
            value = (str(row[sort_index]).strip()
                     if sort_index < len(row) else "")
            # Two keys: blanks last whichever direction we sort, then the
            # value itself. reverse=True on a stable sort would reverse
            # ties as well, so the rank is negated instead of reversed.
            return (0 if value else 1, _descending(value))
        merged = sorted(merged, key=_when)
    return merged, appended, updated


class _descending:
    """Sorts strings in reverse, leaving a stable sort stable on ties."""

    __slots__ = ("value",)

    def __init__(self, value: str):
        self.value = value

    def __lt__(self, other) -> bool:
        return self.value > other.value

    def __eq__(self, other) -> bool:
        return self.value == other.value


@dataclass
class ThreeSourceWriter:
    """Writes the five tabs into ONE checked workbook."""

    book: object
    expected_spreadsheet_id: str
    dry_run: bool = True

    def __post_init__(self) -> None:
        got = getattr(self.book, "id", None) or getattr(
            self.book, "spreadsheet_id", None)
        if not got:
            raise ThreeSourceWriteError(
                "the target workbook cannot identify itself; refusing to "
                "write to it")
        if str(got) != str(self.expected_spreadsheet_id):
            raise ThreeSourceWriteError(
                f"refusing to write: workbook {str(got)[:8]}... is not "
                f"the configured three-source target "
                f"{str(self.expected_spreadsheet_id)[:8]}.... Writing a "
                f"staging report into the production workbook is one "
                f"character away otherwise.")
        self.target = str(got)

    # -- one tab ---------------------------------------------------------

    def write_tab(self, spec: tsr.TabSpec, rows: list) -> TabResult:
        try:
            ws = retry(lambda: self.book.worksheet(spec.title))
        except Exception as exc:                        # noqa: BLE001
            return TabResult(spec.title, REFUSED_MISSING_TAB, detail=(
                f"{type(exc).__name__}: {str(exc)[:120]}. The five tabs "
                f"were prepared by hand and are not created here."))

        width = len(spec.headers)
        end = _col(width)

        header = retry(lambda: ws.get_values(
            f"A{tsr.R_HEADER}:{end}{tsr.R_HEADER}"))
        live = header[0] if header else []
        ok, detail = validate_headers(live, spec)
        if not ok:
            return TabResult(spec.title, REFUSED_HEADERS, detail=detail)

        existing = retry(lambda: ws.get_values(
            f"A{tsr.R_DATA}:{end}{max(ws.row_count, tsr.R_DATA)}"))
        existing = [r for r in (existing or []) if any(
            str(c).strip() for c in r)]

        try:
            merged, appended, updated = merge_rows(
                existing, rows, spec.key_index,
                sort_index=spec.newest_first_index)
        except ThreeSourceWriteError as exc:
            return TabResult(spec.title, REFUSED_UNREADABLE,
                             detail=str(exc))

        #: A placeholder row that a real card has now superseded is
        #: REMOVED. Done BEFORE the write decision below, because a run
        #: that adds and changes nothing can still owe this cleanup - and
        #: an UNCHANGED return would leave the contradiction on the tab.
        kept = tsr.drop_superseded_placeholders(merged, spec)
        removed = len(merged) - len(kept)
        merged = kept

        # A reorder is a reason to write even when no row changed.
        # Without this an ordered tab stays in whatever order it already
        # had until the next day's rows happened to arrive, so the fix
        # would look applied in the code and not on the tab.
        #
        # Compared on the KEY COLUMN, not whole rows: Sheets trims
        # trailing blanks off what it returns, so comparing full rows
        # would differ every run and rewrite the tab for nothing.
        def _keys(block):
            return [str(r[spec.key_index]).strip() for r in block
                    if r and spec.key_index < len(r)
                    and str(r[spec.key_index]).strip()]

        reordered = _keys(existing) != _keys(merged)

        if appended == 0 and updated == 0 and not reordered and not removed:
            return TabResult(spec.title, UNCHANGED, 0, 0,
                             "nothing to add or correct")

        if self.dry_run:
            return TabResult(spec.title, WRITTEN, appended, updated,
                             "DRY RUN: nothing sent to Google")

        last = tsr.R_DATA + len(merged) - 1
        if len(merged) < len(existing):
            stale_from = tsr.R_DATA + len(merged)
            stale_to = tsr.R_DATA + len(existing) - 1
            retry(lambda: ws.batch_clear(
                [f"A{stale_from}:{end}{stale_to}"]))
        retry(lambda: ws.update(merged,
                                f"A{tsr.R_DATA}:{end}{last}"))

        back = retry(lambda: ws.get_values(
            f"A{tsr.R_DATA}:{end}{last}"))
        read_back_ok = _same(back, merged)
        if not read_back_ok:
            return TabResult(
                spec.title, PARTIAL, appended, updated,
                "read-back did not match what was sent; Google accepting "
                "a request has never meant the values landed",
                read_back_ok=False)
        # Colour last, and never at the cost of the write. The values are
        # already on the tab and read back by this point; a tint is how the
        # tab reads, not what it says, so a failure here is reported in the
        # detail and does not turn a good write into a failed one.
        note = f"; {removed} superseded placeholder(s) removed" if removed else ""
        reqs = date_band_requests(spec, merged, getattr(ws, "id", None))
        if reqs:
            try:
                retry(lambda: self.book.batch_update({"requests": reqs}))
                #: APPEND. Assigning here discarded the placeholder note,
                #: so a removal was done and never reported.
                note += f"; {len(reqs)} date band(s)"
            except Exception as exc:                        # noqa: BLE001
                note += (f"; DATE BANDING NOT APPLIED: "
                         f"{type(exc).__name__}: {str(exc).strip()[:120]}")
        return TabResult(spec.title, WRITTEN, appended, updated,
                         "written and read back" + note, read_back_ok=True)

    # -- all five --------------------------------------------------------

    def write_all(self, blocks: dict) -> WriteReport:
        """`blocks` is `{tab title: rows}`. A refusal on one tab does
        not stop the others: a header mismatch on the escalations tab is
        no reason to withhold the morning QA."""
        report = WriteReport(dry_run=self.dry_run)
        for spec in tsr.TABS:
            rows = blocks.get(spec.title)
            if rows is None:
                report.results.append(TabResult(
                    spec.title, UNCHANGED, detail="no rows supplied"))
                continue
            report.results.append(self.write_tab(spec, rows))
        report.wrote_to_google = (
            not self.dry_run
            and any(r.state in (WRITTEN, PARTIAL) and r.rows_appended
                    + r.rows_updated > 0 for r in report.results))
        return report

    # -- colours ---------------------------------------------------------

    def colour_requests(self, spec: tsr.TabSpec, rows: list,
                        sheet_id: int) -> list:
        """Full-row background per source, for a coloured tab.

        Built from the rows just written rather than read back, and
        applied to the WHOLE row: the brief is explicit, and a single
        tinted cell is easy to miss on a wide tab. The header row is
        never touched.
        """
        from . import source_reconcile as sr
        if not spec.source_coloured:
            return []
        try:
            source_idx = spec.headers.index("Source")
        except ValueError:
            return []
        width = len(spec.headers)
        out = []
        for i, row in enumerate(rows):
            if source_idx >= len(row):
                continue
            # A Detail row's Source may be "MY_WORK+CENTRAL_TASK_QUEUE";
            # the owning source is the first that matches.
            cell = str(row[source_idx])
            colour = None
            for name in (sr.MY_WORK, sr.CENTRAL_TASK_QUEUE,
                         sr.PH_DAILY_REGISTER):
                if name in cell:
                    colour = sr.SOURCE_COLOURS[name]
                    break
            if colour is None:
                continue
            out.append({"repeatCell": {
                "range": {"sheetId": sheet_id,
                          "startRowIndex": tsr.R_DATA - 1 + i,
                          "endRowIndex": tsr.R_DATA + i,
                          "startColumnIndex": 0,
                          "endColumnIndex": width},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": _rgb(colour)}},
                "fields": "userEnteredFormat.backgroundColor"}})
        return out


def date_band_requests(spec: tsr.TabSpec, rows: list, sheet_id) -> list:
    """Full-row background per WORK DATE, so each date reads as one block.

    Built from the rows about to be on the tab, and **re-applied on every
    write that changes them**, because a new work date is inserted at the
    TOP: every older row shifts down one, so a colour written once by row
    index would drift a day further out of place every morning. Colouring
    by value and rewriting is the only form of this that stays true.

    Contiguous rows of the same date become ONE request, not one per row -
    the tab is append-only and grows a row per employee per day, so after
    a few months a per-row payload would be hundreds of requests for a
    picture that has at most a handful of blocks.

    The colour follows the DATE, not the block's position, so a date that
    somehow appears in two places keeps one identity. Rows with no date
    are left alone rather than given a colour that would imply one.
    """
    if not spec.date_banded or sheet_id is None:
        return []
    try:
        idx = spec.headers.index("Work Date")
    except ValueError:
        return []
    return date_bands(rows, sheet_id=sheet_id, date_index=idx,
                      width=len(spec.headers), first_row=tsr.R_DATA)


def date_bands(rows: list, *, sheet_id, date_index: int, width: int,
               first_row: int, reset_rows: int = 0) -> list:
    """The band requests themselves, for any tab keyed by a work date.

    Separate from `date_band_requests` so the `15-00 EOD Validation` tab
    can share it. That tab is written by `write_eod_to_1500_tab`, which
    has its own headers, its own column count and its own first data row,
    and is not one of `tsr.TABS` - but "one colour per work date" is the
    same idea and must not become a second implementation of it.

    `reset_rows` clears the background of that many rows from `first_row`
    before the bands are laid on top. The 15-00 writer PADS its range with
    blank rows to blank a longer previous block; without the reset those
    now-empty rows would keep the tint of the date that used to be there,
    which reads as a date block with no rows in it.
    """
    if sheet_id is None:
        return []

    blocks: list[list] = []
    for i, row in enumerate(rows):
        day = (str(row[date_index]).strip()
               if date_index < len(row) else "")
        if blocks and blocks[-1][2] == day:
            blocks[-1][1] = i + 1
        else:
            blocks.append([i, i + 1, day])

    palette = tsr.DATE_BAND_COLOURS
    seen: dict = {}
    out = []
    if reset_rows > 0:
        out.append({"repeatCell": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": first_row - 1,
                      "endRowIndex": first_row - 1 + reset_rows,
                      "startColumnIndex": 0,
                      "endColumnIndex": width},
            "cell": {"userEnteredFormat": {
                "backgroundColor": _rgb("#FFFFFF")}},
            "fields": "userEnteredFormat.backgroundColor"}})
    for start, end, day in blocks:
        if not day:
            continue
        if day not in seen:
            seen[day] = palette[len(seen) % len(palette)]
        out.append({"repeatCell": {
            "range": {"sheetId": sheet_id,
                      "startRowIndex": first_row - 1 + start,
                      "endRowIndex": first_row - 1 + end,
                      "startColumnIndex": 0,
                      "endColumnIndex": width},
            "cell": {"userEnteredFormat": {
                "backgroundColor": _rgb(seen[day])}},
            "fields": "userEnteredFormat.backgroundColor"}})
    return out


def _rgb(hex_colour: str) -> dict:
    h = hex_colour.lstrip("#")
    return {"red": int(h[0:2], 16) / 255.0,
            "green": int(h[2:4], 16) / 255.0,
            "blue": int(h[4:6], 16) / 255.0}


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _same(got: list, sent: list) -> bool:
    """Compare tolerantly but fairly.

    Google trims trailing empties and returns everything as text, so
    both sides are normalised the same way. A genuine difference in a
    value still fails.
    """
    def cell(c):
        """One cell, in a form both sides can be compared in.

        Google stores numbers as numbers and hands them back as text in
        its own shortest form, so a `1.0` we sent returns as `'1'`.
        Comparing the two as strings reported a PARTIAL_WRITE on a tab
        whose values were in fact exactly right - 7 cells of
        `Reported Hours` on 2026-11-25 - and a read-back that cries wolf
        every evening is worse than none, because the real one is then
        indistinguishable from the noise.

        So a cell that is a number on both sides is compared AS a number.
        Anything else is compared as trimmed text, and a genuine
        difference in a value still fails.
        """
        s = "" if c is None else str(c).strip()
        try:
            f = float(s)
        except ValueError:
            return s
        if f != f or f in (float("inf"), float("-inf")):   # NaN / infinity
            return s
        return str(int(f)) if f == int(f) else repr(f)

    def norm(block):
        out = []
        for row in block or []:
            cells = [cell(c) for c in row]
            while cells and cells[-1] == "":
                cells.pop()
            out.append(cells)
        while out and not out[-1]:
            out.pop()
        return out
    return norm(got) == norm(sent)
