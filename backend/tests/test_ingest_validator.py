"""Ingestion validator: every problem is reported, nothing is silently dropped."""
from datetime import date

import pandas as pd
import pytest

from app import db
from app.ingest import read_workbook, validate
from app.ledger import load_workbook


def header(**over):
    row = {"PO Number": "PO-1", "Buyer": "Test buyer", "Channel": "Test channel", "Buyer Warehouse": "DC",
           "Source Warehouse": "WH", "PO Date": date(2026, 11, 2), "Requested Delivery Date": date(2026, 11, 5),
           "PO Expiry Date": date(2026, 11, 12), "PO Total Value": 1000, "PO Status": "Open", "Cancelled On": None}
    row.update(over)
    return row


def line(po="PO-1", sku="A", qty=10, price=50, value=None):
    return {"PO Number": po, "SKU": sku, "SKU Description": "x", "Ordered Qty": qty, "Unit Price": price,
            "Line Value": value if value is not None else (qty * price if isinstance(qty, (int, float)) and isinstance(price, (int, float)) else None)}


def write_wb(path, headers, lines, grns=(), extra_cols=None):
    h = pd.DataFrame(headers)
    if extra_cols:
        for c in extra_cols:
            h[c] = "x"
    sheets = {
        "PO Header": h, "PO Lines": pd.DataFrame(lines),
        "GRN": pd.DataFrame(list(grns), columns=["GRN Number", "PO Number", "SKU", "GRN Date", "Accepted Qty",
                                                 "Accepted Value", "Rejected Qty", "Rejection Code"]),
    }
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        for n, df in sheets.items():
            df.to_excel(xw, sheet_name=n, index=False)
    return path


def run(path):
    wb = read_workbook(path)
    tables = validate(wb)
    return wb, tables, {i.check_name for i in wb.issues}


@pytest.fixture
def wbdir(tmp_path):
    return tmp_path


def test_clean_workbook_has_only_missing_optional_sheets(wbdir):
    wb, t, checks = run(write_wb(wbdir / "a.xlsx", [header(**{"PO Total Value": 500})], [line()]))
    assert len(t["po_line"]) == 1
    assert checks <= {"missing_sheet"}
    assert all(i.severity == "warning" for i in wb.issues)  # optional sheets only


def test_duplicate_po_lines_reported_and_excluded(wbdir):
    wb, t, checks = run(write_wb(wbdir / "b.xlsx", [header()], [line(), line(), line(sku="B")]))
    assert "duplicate_po_line" in checks
    assert len(t["po_line"]) == 2
    dup = [i for i in wb.issues if i.check_name == "duplicate_po_line"][0]
    assert dup.src_row == 3 and "excluded" in dup.action


def test_missing_dates(wbdir):
    wb, t, checks = run(write_wb(wbdir / "c.xlsx", [header(**{"PO Date": None, "Requested Delivery Date": None})], [line()]))
    issues = [i for i in wb.issues if i.check_name == "missing_date"]
    assert {i.severity for i in issues} == {"error", "warning"}
    assert len(t["purchase_order"]) == 1  # kept, not dropped


@pytest.mark.parametrize("qty,problem", [(-5, "negative"), ("ten", "non-numeric"), (2.5, "not a whole number")])
def test_bad_quantities(wbdir, qty, problem):
    wb, t, checks = run(write_wb(wbdir / "d.xlsx", [header()], [line(qty=qty), line(sku="B")]))
    bad = [i for i in wb.issues if i.check_name == "bad_quantity"]
    assert bad and problem in bad[0].message and bad[0].src_row == 2
    assert [l["sku"] for l in t["po_line"]] == ["B"]


def test_total_not_matching_line_sum(wbdir):
    wb, _, checks = run(write_wb(wbdir / "e.xlsx", [header(**{"PO Total Value": 999})], [line(), line(sku="B")]))
    assert "total_mismatch" in checks


def test_line_value_not_matching_qty_times_price(wbdir):
    _, t, checks = run(write_wb(wbdir / "f.xlsx", [header()], [line(value=123)]))
    assert "line_value_mismatch" in checks and t["po_line"][0]["value_ordered_paise"] == 500_00


def test_grn_above_ordered(wbdir):
    g = [("G1", "PO-1", "A", date(2026, 11, 6), 10, 900, None, None)]
    _, t, checks = run(write_wb(wbdir / "g.xlsx", [header()], [line()], grns=g))
    assert "grn_above_ordered" in checks and len(t["grn"]) == 1  # kept and flagged


def test_unmapped_columns_reported(wbdir):
    wb, _, checks = run(write_wb(wbdir / "h.xlsx", [header()], [line()], extra_cols=["Mystery Column"]))
    assert "unmapped_column" in checks
    assert any("Mystery Column" in i.message for i in wb.issues)


def test_orphan_line_and_unknown_grn(wbdir):
    g = [("G1", "PO-9", "Z", date(2026, 11, 6), 1, 1, None, None)]
    _, t, checks = run(write_wb(wbdir / "i.xlsx", [header()], [line(), line(po="PO-404")], grns=g))
    assert {"orphan_line", "unknown_line"} <= checks and len(t["po_line"]) == 1


def test_issues_are_stored_for_the_data_quality_view(wbdir):
    path = write_wb(wbdir / "j.xlsx", [header()], [line(), line(qty=-1, sku="B")])
    conn = db.connect(wbdir / "j.db")
    load_workbook(path, conn, as_of="2026-11-27")
    rows = conn.execute("SELECT check_name, src_sheet, src_row FROM dq_issue WHERE severity = 'error'").fetchall()
    assert ("bad_quantity", "PO Lines", 3) in [tuple(r) for r in rows]
    assert conn.execute("SELECT value FROM dataset_meta WHERE key = 'dataset_kind'").fetchone()[0] == "real"
