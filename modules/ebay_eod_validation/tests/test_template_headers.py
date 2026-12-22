"""The mapping must match the supplied workbook's real headers, character for character.

Reads the actual template file. If the workbook changes, this test fails rather than
letting the collector write into the wrong columns.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector import field_map as fm  # noqa: E402

TEMPLATE = Path(r"C:\Users\LED 222\Downloads\eBay_Daily_Task_EOD_Validation_Template_2026-12-03.xlsx")
HEADER_ROW = 4

openpyxl = pytest.importorskip("openpyxl")


def _headers(tab: str) -> list[str]:
    wb = openpyxl.load_workbook(TEMPLATE, data_only=True)
    ws = wb[tab]
    out = []
    for col in range(1, ws.max_column + 1):
        value = ws.cell(row=HEADER_ROW, column=col).value
        if value is None:
            continue
        out.append(str(value).strip())
    return out


@pytest.mark.skipif(not TEMPLATE.exists(), reason="template not present on this machine")
@pytest.mark.parametrize("tab", sorted(fm.TABS))
def test_mapping_headers_match_the_template(tab):
    assert _headers(tab) == [h for h, _, _ in fm.TABS[tab]]


@pytest.mark.skipif(not TEMPLATE.exists(), reason="template not present on this machine")
def test_template_has_the_five_expected_tabs():
    wb = openpyxl.load_workbook(TEMPLATE, data_only=True)
    assert wb.sheetnames == [
        "Daily Overview", "Assigned Tasks", "Activity & EOD",
        "Task Reconciliation", "Rules & Access",
    ]
