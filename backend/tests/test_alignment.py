"""Part B: manufacturer -> warehouse leg, warehouse meaning switch, read-only
warehouse adapter."""
import hashlib
import inspect
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import bridge as B
from app import db, risk_rules as R
from app.ledger import load_workbook
from app.status_engine import (IN_TRANSIT_TO_WH, MANUFACTURER_DISPATCHED, RECEIVED_AT_WH, Booking, LineFacts, evaluate)
from app.warehouse_source import FileWarehouseSource, WarehouseSource
from scripts.generate_synthetic import AS_OF

D = date(2026, 11, 20)
P = 50_00


def facts(**kw):
    base = dict(qty_ordered=100, unit_price_paise=P, value_ordered_paise=100 * P, po_date=date(2026, 11, 15),
                validity_date=date(2026, 11, 30), bookings=[Booking(date(2026, 11, 16), D + timedelta(days=2))])
    base.update(kw)
    return LineFacts(**base)


def ctx(f):
    return R.LineContext("L1", "PO1", "Buyer X", "WH A", "DC 1", D + timedelta(days=2), f)


def inbound_flags(f):
    return R.evaluate_line(ctx(f), D, {"inbound_late": R.load_rules()["inbound_late"]}, {}).flags


# --- manufacturer leg -----------------------------------------------------------

def test_inbound_events_precede_the_outbound_path():
    f = facts(inbound_dispatch_date=date(2026, 11, 13), inbound_expected_date=date(2026, 11, 15),
              inbound_received_date=date(2026, 11, 15), qty_inbound=100)
    st = [e.status for e in evaluate(f, D).events]
    assert st[:4] == [MANUFACTURER_DISPATCHED, IN_TRANSIT_TO_WH, RECEIVED_AT_WH, "PO received"]


def test_inbound_late_fires_when_overdue_or_appointment_close():
    overdue = facts(inbound_dispatch_date=date(2026, 11, 16), inbound_expected_date=D - timedelta(days=1), qty_inbound=100)
    assert inbound_flags(overdue) and "Not yet received" in inbound_flags(overdue)[0].evidence
    close = facts(inbound_dispatch_date=date(2026, 11, 18), inbound_expected_date=D + timedelta(days=1), qty_inbound=100)
    assert inbound_flags(close) and "in transit from the manufacturer" in inbound_flags(close)[0].evidence


def test_inbound_late_quiet_when_received_dispatched_or_from_stock():
    received = facts(inbound_dispatch_date=date(2026, 11, 16), inbound_expected_date=D - timedelta(days=1),
                     inbound_received_date=D - timedelta(days=1), qty_inbound=100)
    assert not inbound_flags(received)
    assert not inbound_flags(facts())  # served from stock: no inbound leg
    receipt_after_as_of = facts(inbound_dispatch_date=date(2026, 11, 16), inbound_expected_date=D - timedelta(days=1),
                                inbound_received_date=D + timedelta(days=1), qty_inbound=100)
    assert inbound_flags(receipt_after_as_of)  # a receipt dated after the as-of date is not yet known


def test_synthetic_inbound_shows_on_order_screen(loaded, monkeypatch):
    conn, path, _ = loaded
    po = conn.execute("SELECT po_id FROM inbound LIMIT 1").fetchone()[0]
    monkeypatch.setenv("SUPERYOU_DB", str(path))
    from app.api import app
    d = TestClient(app).get(f"/api/pos/{po}").json()
    names = [s["status"] for s in d["stages"]]
    assert names[:4] == [MANUFACTURER_DISPATCHED, IN_TRANSIT_TO_WH, RECEIVED_AT_WH, "PO received"]
    assert d["inbound"] and d["stages"][0]["applicable_lines"] >= 1 and d["stages"][0]["reached_lines"] >= 1


# --- warehouse meaning switch -----------------------------------------------------

@pytest.mark.parametrize("basis", ["po_date", "appointment_date", "grn_date"])
def test_bridge_balances_by_buyer_warehouse(loaded, basis):
    conn, _, _ = loaded
    br = B.bridge(conn, basis, warehouse_basis="buyer")
    assert br["balances"]
    keys = {g["key"] for g in br["by_warehouse"]}
    assert keys and all(k.startswith("Synthetic Buyer DC") or k == "Unknown" for k in keys)
    assert sum(g["lost"] for g in br["by_warehouse"]) == br["totals"]["lost"]
    dc = sorted(keys)[0]
    one = B.bridge(conn, basis, warehouse=dc, warehouse_basis="buyer")
    assert one["balances"] and one["totals"]["raised"] == next(g for g in br["by_warehouse"] if g["key"] == dc)["raised"]
    pos = B.pos_behind(conn, "raised", basis, warehouse=dc, warehouse_basis="buyer")
    assert sum(p["value"] for p in pos) == one["totals"]["raised"]


def test_api_warehouse_basis_and_limits(loaded, monkeypatch):
    _, path, _ = loaded
    monkeypatch.setenv("SUPERYOU_DB", str(path))
    from app.api import app
    c = TestClient(app)
    assert c.get("/api/bridge", params={"warehouse_basis": "buyer"}).json()["warehouse_basis"] == "buyer"
    assert c.get("/api/bridge", params={"warehouse_basis": "nonsense"}).status_code == 422
    assert c.get("/api/meta").json()["buyer_warehouses"]
    assert len(c.get("/api/pos", params={"limit": 100000}).json()) <= 500
    assert len(c.get("/api/data-quality", params={"limit": 1}).json()) <= 1


# --- read-only warehouse adapter ----------------------------------------------------

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_file_warehouse_source_equals_workbook_and_never_writes(synthetic_workbook, tmp_path):
    before = sha(synthetic_workbook)
    a, b = db.connect(tmp_path / "a.db"), db.connect(tmp_path / "b.db")
    load_workbook(synthetic_workbook, a, as_of=AS_OF)
    load_workbook(synthetic_workbook, b, as_of=AS_OF, warehouse_source=FileWarehouseSource(synthetic_workbook))
    q = "SELECT po_line_id, raised_paise, accepted_paise, pending_paise, lost_paise, current_status FROM ledger ORDER BY 1"
    assert [tuple(r) for r in a.execute(q)] == [tuple(r) for r in b.execute(q)]
    assert sha(synthetic_workbook) == before
    a.close(), b.close()


def test_adapter_interface_has_no_write_methods():
    for cls in (WarehouseSource, FileWarehouseSource):
        names = [n for n, _ in inspect.getmembers(cls, inspect.isfunction)]
        assert not [n for n in names if n.startswith(("write", "update", "delete", "insert", "save", "put", "post"))], names
    with pytest.raises(TypeError):
        WarehouseSource()  # abstract
