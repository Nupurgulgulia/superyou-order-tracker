"""Baseline kit: the template is empty and its formulas point at the right columns.
(Formulas are checked structurally; no spreadsheet engine runs in CI.)"""
from pathlib import Path

import openpyxl

KIT = Path(__file__).resolve().parents[2] / "docs" / "baseline-kit"


def test_kit_files_exist():
    for f in ("baseline_template.xlsx", "GUIDE.md", "COLUMNS_CHECKLIST.md"):
        assert (KIT / f).is_file(), f


def test_template_formulas_and_no_data():
    wb = openpyxl.load_workbook(KIT / "baseline_template.xlsx")
    assert wb.sheetnames == ["Read me", "Lines", "By week", "By channel", "By SuperYou warehouse", "By buyer warehouse"]
    ws = wb["Lines"]
    assert ws["J5"].value == '=IF(OR(H5="",I5=""),"",H5*I5)'                      # ordered = qty x price
    assert ws["M5"].value == '=IF(J5="","",IF(L5="Y",0,J5-N(K5)))'               # pending only while open
    assert ws["N5"].value == '=IF(J5="","",IF(L5="Y",J5-N(K5),0))'               # lost only once closed
    assert ws["O5"].value == '=IF(J5="","",J5-(N(K5)+M5+N5))'                     # row check
    assert ws["C5"].value == '=IF(B5="","",B5-WEEKDAY(B5,3))'                     # Monday week start
    inputs = [ws.cell(r, c).value for r in range(2, 50) for c in (1, 2, 4, 5, 6, 7, 8, 9, 11, 12)]
    assert all(v is None for v in inputs), "template must ship without data"
    wk = wb["By week"]
    assert "SUMIFS(Lines!$N$2:$N$2001,Lines!$C$2:$C$2001,$A2)" in wk["E2"].value
    assert 'ROUND(B2-(C2+D2+E2),2)=0' in wk["F2"].value
