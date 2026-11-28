"""Part C: messy flat workbook stress test and the configurable GRN closure."""
import re
from datetime import date

import openpyxl
import pytest

from app import db
from app.ledger import load_workbook
from app.status_engine import GRN_ALL_IN_VALIDITY, GRN_FIRST, Grn, LineFacts, evaluate
from scripts import generate_messy
from scripts.reconcile import reconcile

AS_OF = generate_messy.AS_OF
P = 100_00


@pytest.fixture(scope="module")
def messy_wb(tmp_path_factory):
    return generate_messy.write(tmp_path_factory.mktemp("messy") / "messy_flat.xlsx")


def load(wb, tmp_path, mode):
    c = db.connect(tmp_path / f"{mode}.db")
    load_workbook(wb, c, as_of=AS_OF, mapping_file="mapping_flat.yaml", grn_closure=mode)
    return c


@pytest.fixture
def first(messy_wb, tmp_path):
    c = load(messy_wb, tmp_path, GRN_FIRST)
    yield c
    c.close()


def test_every_planted_problem_is_reported(first):
    checks = {r[0] for r in first.execute("SELECT check_name FROM dq_issue")}
    assert {"duplicate_po_line", "duplicate_po", "bad_date", "missing_date", "bad_quantity", "bad_value",
            "multiple_grns", "rejection_without_grn", "unmapped_column", "merged_repeats"} <= checks
    msgs = " ".join(r[0] for r in first.execute("SELECT message FROM dq_issue"))
    assert "'12 cs' is non-numeric" in msgs and "'ten' is non-numeric" in msgs and "'-5' is negative" in msgs
    assert "Exported By" in msgs and "31/02/2026" in msgs and "tbd" in msgs


def test_no_row_is_silently_dropped(messy_wb, first):
    """Every data row is either stored in some table or named by a Data Quality issue."""
    ws = openpyxl.load_workbook(messy_wb, read_only=True)["Orders Export"]
    all_rows = set(range(2, ws.max_row + 1))
    used = set()
    for t in ("purchase_order", "po_line", "fulfilment", "shipment", "appointment", "grn", "rejection", "remark"):
        used |= {r[0] for r in first.execute(f"SELECT src_row FROM {t} WHERE src_sheet = 'Orders Export'")}
    reported = {r[0] for r in first.execute("SELECT src_row FROM dq_issue WHERE src_row IS NOT NULL")}
    for (msg,) in first.execute("SELECT message FROM dq_issue WHERE check_name = 'merged_repeats'"):
        reported |= {int(a) for a, _ in re.findall(r"(\d+)->(\d+)", msg)}
    assert all_rows <= used | reported, sorted(all_rows - used - reported)


def test_several_grns_are_summed_and_rejection_without_grn_is_lost(first):
    m2 = first.execute("SELECT accepted_paise, raised_paise, lost_paise FROM ledger WHERE po_id = 'SYN-MX-002'").fetchone()
    assert m2[0] == m2[1] and m2[2] == 0
    m8 = first.execute("SELECT close_reason, lost_paise, raised_paise FROM ledger WHERE po_id = 'SYN-MX-008'").fetchone()
    assert m8[0] == "fully rejected" and m8[1] == m8[2]


def test_duplicate_line_and_conflicting_header_keep_the_first(first):
    assert first.execute("SELECT qty_ordered FROM ledger WHERE po_id = 'SYN-MX-004'").fetchone()[0] == 50
    assert first.execute("SELECT buyer FROM purchase_order WHERE po_id = 'SYN-MX-011'").fetchone()[0] == "Synthetic QC Buyer 1"
    assert first.execute("SELECT week_po FROM ledger WHERE po_id = 'SYN-MX-005'").fetchone()[0] == "Unassigned"


@pytest.mark.parametrize("mode", [GRN_FIRST, GRN_ALL_IN_VALIDITY])
def test_messy_workbook_reconciles_in_both_closure_modes(messy_wb, tmp_path, mode):
    c = load(messy_wb, tmp_path, mode)
    assert reconcile(c, messy_wb, AS_OF.isoformat()) == []
    m3 = c.execute("SELECT pending_paise, lost_paise FROM ledger WHERE po_id = 'SYN-MX-003'").fetchone()
    assert (m3[0] == 0 and m3[1] > 0) if mode == GRN_FIRST else (m3[0] > 0 and m3[1] == 0)
    c.close()


# --- closure rule, unit level ---------------------------------------------------

def f(**kw):
    base = dict(qty_ordered=10, unit_price_paise=P, value_ordered_paise=10 * P, po_date=date(2026, 11, 1),
                validity_date=date(2026, 11, 20), grns=[Grn(date(2026, 11, 5), 6, 6 * P)])
    base.update(kw)
    return LineFacts(**base)


def test_first_grn_closes_at_the_first_grn():
    r = evaluate(f(grn_closure=GRN_FIRST), date(2026, 11, 10))
    assert r.closed and r.lost_paise == 4 * P and r.pending_paise == 0


def test_all_grns_waits_inside_validity_then_closes():
    inside = evaluate(f(grn_closure=GRN_ALL_IN_VALIDITY), date(2026, 11, 10))
    assert not inside.closed and inside.pending_paise == 4 * P and inside.lost_paise == 0
    second = f(grn_closure=GRN_ALL_IN_VALIDITY, grns=[Grn(date(2026, 11, 5), 6, 6 * P), Grn(date(2026, 11, 8), 4, 4 * P)])
    done = evaluate(second, date(2026, 11, 10))
    assert done.closed and done.accepted_paise == 10 * P and done.lost_paise == 0
    after = evaluate(f(grn_closure=GRN_ALL_IN_VALIDITY), date(2026, 11, 25))
    assert after.closed and after.lost_paise == 4 * P
    closed_on = [e.when for e in after.events if e.status == "Closed"][0]
    assert closed_on == date(2026, 11, 21)
    for r in (inside, done, after):
        assert r.raised_paise == r.accepted_paise + r.pending_paise + r.lost_paise
