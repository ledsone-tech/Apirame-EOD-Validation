"""Make the workbook readable at a glance.

Everything here is generated, never hand-applied, so a rebuild keeps the formatting.
The rule: a reader should know what needs their attention without scrolling, and a
cell should be short enough to read in the grid. Long explanations live in the
READ ME FIRST tab and in Rules & Access, not repeated down 37 rows.
"""
from __future__ import annotations

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

NAVY = "1F3864"
SLATE = "44546A"
RULE = Side(style="thin", color="D9D9D9")

#: value -> (fill, font colour, bold)
STATUS = {
    "PASS": ("C6EFCE", "006100", True),
    "VERIFIED": ("C6EFCE", "006100", False),
    "MATCH": ("C6EFCE", "006100", False),
    "YES": ("E2EFDA", "375623", False),

    "REVIEW": ("FFE699", "843C0C", True),
    "PARTIAL": ("FFE699", "843C0C", False),
    "NOT_AUTOMATICALLY_VERIFIABLE": ("FFE699", "843C0C", False),

    "MISMATCH": ("FFC7CE", "9C0006", True),
    "MISSING": ("FFC7CE", "9C0006", False),
    "INSUFFICIENT": ("FFC7CE", "9C0006", False),
    "LATE": ("FFC7CE", "9C0006", True),
    "OVERDUE_NO_REASON": ("FFC7CE", "9C0006", True),

    "PENDING": ("DDEBF7", "1F4E79", False),
    "ON_TIME": ("E2EFDA", "375623", False),

    "NOT_ASSESSED": ("F2F2F2", "7F7F7F", False),
    "NOT_DUE": ("F2F2F2", "7F7F7F", False),
    "NO SOURCE": ("EDEDED", "808080", False),
    "NO_INSTRUCTION": ("EDEDED", "808080", False),
    "NOT_PARSEABLE": ("EDEDED", "808080", False),
    "NO_DIFF": ("EDEDED", "808080", False),
}


def style_header(ws, header_row: int, last_col: int) -> None:
    for col in range(1, last_col + 1):
        cell = ws.cell(header_row, col)
        cell.font = Font(bold=True, color="FFFFFF", size=10)
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    ws.row_dimensions[header_row].height = 34


def style_title(ws, banner_row: int = 2) -> None:
    ws.cell(1, 1).font = Font(bold=True, size=13, color=NAVY)
    ws.row_dimensions[1].height = 22
    cell = ws.cell(banner_row, 1)
    cell.font = Font(size=9, italic=True, color=SLATE)
    ws.row_dimensions[banner_row].height = 15


def set_widths(ws, widths: dict, default: int = 14) -> None:
    for col, width in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = width


def body(ws, header_row: int, last_col: int, last_row: int, wrap_cols=()) -> None:
    for row in range(header_row + 1, last_row + 1):
        ws.row_dimensions[row].height = 15
        for col in range(1, last_col + 1):
            cell = ws.cell(row, col)
            cell.font = Font(size=10)
            cell.border = Border(bottom=RULE)
            cell.alignment = Alignment(
                wrap_text=col in wrap_cols,
                vertical="top" if col in wrap_cols else "center",
            )


def freeze_and_filter(ws, freeze: str, header_row: int, last_col: int, last_row: int) -> None:
    ws.freeze_panes = freeze
    if last_row > header_row:
        ws.auto_filter.ref = "A%d:%s%d" % (header_row, get_column_letter(last_col), last_row)


def colour(ws, header_row: int, last_row: int, columns: list[int]) -> None:
    """Paint a status cell by its own value. Unknown values are left plain."""
    for col in columns:
        for row in range(header_row + 1, last_row + 1):
            cell = ws.cell(row, col)
            key = str(cell.value or "").strip()
            style = STATUS.get(key)
            if style is None and key.startswith("NO SOURCE"):
                style = STATUS["NO SOURCE"]
            if style is None:
                continue
            fill, font_colour, bold = style
            cell.fill = PatternFill("solid", fgColor=fill)
            cell.font = Font(size=10, color=font_colour, bold=bold)
            cell.alignment = Alignment(horizontal="center", vertical="center")


def heat(ws, header_row: int, last_row: int, col: int,
         amber: int = 5, red: int = 20) -> None:
    """Colour a number by how bad it is. Used for days a task has been carried."""
    for row in range(header_row + 1, last_row + 1):
        cell = ws.cell(row, col)
        text = str(cell.value or "")
        digits = "".join(c for c in text if c.isdigit())
        if not digits:
            continue
        n = int(digits)
        if n >= red:
            fill, colour_, bold = "FFC7CE", "9C0006", True
        elif n >= amber:
            fill, colour_, bold = "FFE699", "843C0C", False
        elif n > 0:
            fill, colour_, bold = "FFF2CC", "7F6000", False
        else:
            fill, colour_, bold = "E2EFDA", "375623", False
        cell.fill = PatternFill("solid", fgColor=fill)
        cell.font = Font(size=10, color=colour_, bold=bold)
        cell.alignment = Alignment(horizontal="center", vertical="center")


def hide(ws, columns) -> None:
    """Hide a column whose value is identical on every row.

    The column stays in the sheet, so the template's header order is intact and
    nothing is lost; it is simply not shown, because 37 copies of one value tell
    the reader nothing and crowd out the columns that differ.
    """
    for col in columns:
        ws.column_dimensions[get_column_letter(col)].hidden = True


def headline(ws, row: int, text: str) -> int:
    ws.cell(row, 1).value = text
    ws.cell(row, 1).font = Font(bold=True, size=11, color="FFFFFF")
    ws.cell(row, 1).fill = PatternFill("solid", fgColor=NAVY)
    for col in range(2, 7):
        ws.cell(row, col).fill = PatternFill("solid", fgColor=NAVY)
    ws.row_dimensions[row].height = 20
    return row + 1


def kv(ws, row: int, label: str, value, note: str = "", flag: str = "") -> int:
    ws.cell(row, 1).value = label
    ws.cell(row, 1).font = Font(bold=True, size=10)
    ws.cell(row, 2).value = value
    ws.cell(row, 2).font = Font(size=11, bold=True, color=NAVY)
    ws.cell(row, 2).alignment = Alignment(horizontal="center")
    ws.cell(row, 3).value = note
    ws.cell(row, 3).font = Font(size=10, color=SLATE)
    if flag:
        style = STATUS.get(flag)
        if style:
            ws.cell(row, 2).fill = PatternFill("solid", fgColor=style[0])
            ws.cell(row, 2).font = Font(size=11, bold=True, color=style[1])
    return row + 1
