"""Build the manual-baseline spreadsheet template (docs/baseline-kit/baseline_template.xlsx).

The template is empty: no real or synthetic figures. People paste one row per
PO line into the "Lines" sheet; formulas compute ordered, accepted, pending
and lost, and summary sheets roll them up by week, channel and warehouse with
SUMIFS. A "Bridge balances" cell checks Ordered = Accepted + Pending + Lost.

    python scripts/build_baseline_kit.py
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

OUT = Path(__file__).resolve().parents[2] / "docs" / "baseline-kit" / "baseline_template.xlsx"
ROWS = 2000            # formula rows prepared on the Lines sheet
BOLD = Font(bold=True)
INPUT = PatternFill("solid", fgColor="FFF2CC")    # pale yellow = type here
CALC = PatternFill("solid", fgColor="E7EEFA")     # pale blue = formula, do not type

LINES = [  # (header, input?, formula template using {r})
    ("PO number", True, None),
    ("PO date", True, None),
    ("Week start (Mon, IST)", False, '=IF(B{r}="","",B{r}-WEEKDAY(B{r},3))'),
    ("Channel", True, None),
    ("SuperYou warehouse", True, None),
    ("Buyer warehouse", True, None),
    ("SKU", True, None),
    ("Ordered qty", True, None),
    ("Unit price (Rs)", True, None),
    ("Ordered value (Rs)", False, '=IF(OR(H{r}="",I{r}=""),"",H{r}*I{r})'),
    ("Accepted value on GRNs (Rs)", True, None),
    ("Closed? (Y/N)", True, None),
    ("Pending (Rs)", False, '=IF(J{r}="","",IF(L{r}="Y",0,J{r}-N(K{r})))'),
    ("Lost (Rs)", False, '=IF(J{r}="","",IF(L{r}="Y",J{r}-N(K{r}),0))'),
    ("Row check (should be 0)", False, '=IF(J{r}="","",J{r}-(N(K{r})+M{r}+N{r}))'),
    ("Source file / sheet / row", True, None),
    ("Notes", True, None),
]


def lines_sheet(ws):
    for c, (h, is_input, _) in enumerate(LINES, start=1):
        cell = ws.cell(1, c, h)
        cell.font, cell.fill = BOLD, INPUT if is_input else CALC
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.column_dimensions[cell.column_letter].width = 16
    for r in range(2, ROWS + 2):
        for c, (_, _, tmpl) in enumerate(LINES, start=1):
            if tmpl:
                ws.cell(r, c, tmpl.format(r=r))
        ws.cell(r, 2).number_format = "yyyy-mm-dd"
        ws.cell(r, 3).number_format = "yyyy-mm-dd"
    yn = DataValidation(type="list", formula1='"Y,N"', allow_blank=True)
    ws.add_data_validation(yn)
    yn.add(f"L2:L{ROWS + 1}")
    ws.freeze_panes = "A2"


def summary_sheet(wb, title, key_col, label, n=12, date_keys=False):
    ws = wb.create_sheet(title)
    rng = lambda col: f"Lines!${col}$2:${col}${ROWS + 1}"  # noqa: E731
    heads = [label, "Ordered (Rs)", "Accepted (Rs)", "Pending (Rs)", "Lost (Rs)", "Balances?", "Lost % of closed"]
    for c, h in enumerate(heads, start=1):
        ws.cell(1, c, h).font = BOLD
        ws.column_dimensions[ws.cell(1, c).column_letter].width = 20
    ws.cell(1, 9, "Type the keys in column A (copy them from the Lines sheet).").font = Font(italic=True)
    for r in range(2, n + 2):
        ws.cell(r, 1).fill = INPUT
        if date_keys:
            ws.cell(r, 1).number_format = "yyyy-mm-dd"
        k = f"$A{r}"
        ws.cell(r, 2, f'=IF({k}="","",SUMIFS({rng("J")},{rng(key_col)},{k}))')
        ws.cell(r, 3, f'=IF({k}="","",SUMIFS({rng("K")},{rng(key_col)},{k}))')
        ws.cell(r, 4, f'=IF({k}="","",SUMIFS({rng("M")},{rng(key_col)},{k}))')
        ws.cell(r, 5, f'=IF({k}="","",SUMIFS({rng("N")},{rng(key_col)},{k}))')
        ws.cell(r, 6, f'=IF({k}="","",IF(ROUND(B{r}-(C{r}+D{r}+E{r}),2)=0,"yes","NO"))')
        ws.cell(r, 7, f'=IF(OR({k}="",N(C{r})+N(E{r})=0),"",E{r}/(C{r}+E{r}))')
        ws.cell(r, 7).number_format = "0.0%"
    t = n + 2
    ws.cell(t, 1, "Total of listed keys").font = BOLD
    for c, col in zip(range(2, 6), "BCDE"):
        ws.cell(t, c, f"=SUM({col}2:{col}{n + 1})").font = BOLD
    ws.cell(t + 1, 1, "Total on Lines sheet").font = BOLD
    for c, src in zip(range(2, 6), "JKMN"):
        ws.cell(t + 1, c, f"=SUM({rng(src)})")
    ws.cell(t + 2, 1, "All keys listed? (totals match)").font = BOLD
    ws.cell(t + 2, 2, f'=IF(ROUND(B{t}-B{t + 1},2)=0,"yes","NO: a key is missing from column A")')


def readme_sheet(ws):
    rows = [
        "MANUAL BASELINE TEMPLATE (no data). See docs/baseline-kit/GUIDE.md for the full steps.",
        "",
        "Yellow cells: type or paste. Blue cells: formulas, do not type over them.",
        "Lines sheet: one row per PO line for the four baseline weeks.",
        "Accepted value = value on GRNs (a GRN covers the accepted part only). Several GRNs for one line: add them up.",
        "Closed? = Y once a GRN is issued, the PO is cancelled, the whole line was refused (no GRN), or the PO is past validity.",
        "Pending = ordered - accepted while open. Lost = ordered - accepted once closed. Never both on one row.",
        "Week start = Monday of the PO date's week (IST). Change the date column if the agreed basis is appointment or GRN date.",
        "Row check must be 0 on every row; each summary sheet shows 'Balances? yes' and 'All keys listed? yes'.",
        "Compare the summary sheets with the tracker's Week screen for the same period. Any difference is a bug to explain.",
    ]
    for i, t in enumerate(rows, start=1):
        ws.cell(i, 1, t).font = BOLD if i == 1 else Font()
    ws.column_dimensions["A"].width = 120


def main():
    wb = Workbook()
    readme_sheet(wb.active)
    wb.active.title = "Read me"
    lines_sheet(wb.create_sheet("Lines"))
    summary_sheet(wb, "By week", "C", "Week start (Mon)", n=6, date_keys=True)
    summary_sheet(wb, "By channel", "D", "Channel")
    summary_sheet(wb, "By SuperYou warehouse", "E", "SuperYou warehouse")
    summary_sheet(wb, "By buyer warehouse", "F", "Buyer warehouse", n=20)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"Baseline template written: {OUT}")


if __name__ == "__main__":
    main()
