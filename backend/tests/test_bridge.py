"""Bridge identity on every PO line and every week, plus the independent
reconciliation and an API smoke test."""
import pytest
from fastapi.testclient import TestClient

from app import bridge as B
from scripts.generate_synthetic import AS_OF
from scripts.reconcile import reconcile


def test_identity_on_every_ledger_line(loaded):
    conn, _, _ = loaded
    rows = conn.execute("SELECT po_line_id, raised_paise, accepted_paise, pending_paise, lost_paise FROM ledger").fetchall()
    assert len(rows) > 300
    for r in rows:
        assert r[1] == r[2] + r[3] + r[4], r[0]
        assert r[3] == 0 or r[4] == 0, f"{r[0]} has both pending and lost"


@pytest.mark.parametrize("basis", ["po_date", "appointment_date", "grn_date"])
def test_identity_on_every_week_and_slice(loaded, basis):
    conn, _, _ = loaded
    br = B.bridge(conn, basis)
    assert br["balances"] is True
    for group in ("by_week", "by_channel", "by_warehouse"):
        for g in br[group]:
            assert g["raised"] == g["accepted"] + g["pending"] + g["lost"], (group, g["key"])
        assert sum(g["raised"] for g in br[group]) == br["totals"]["raised"]


def test_po_date_basis_has_four_weeks_three_channels_four_warehouses(loaded):
    conn, _, _ = loaded
    br = B.bridge(conn, "po_date")
    assert [w["key"] for w in br["by_week"]] == ["2026-10-26", "2026-11-02", "2026-11-09", "2026-11-16"]
    assert len(br["by_channel"]) == 3 and len(br["by_warehouse"]) == 4


def test_mix_of_outcomes(loaded):
    conn, _, _ = loaded
    outcomes = {r[0] for r in conn.execute("SELECT DISTINCT outcome FROM ledger")}
    assert outcomes == {"accepted", "partly accepted", "lost", "pending"}


def test_click_through_adds_up_to_figure(loaded):
    conn, _, _ = loaded
    for week in ("2026-11-02", None):
        br = B.bridge(conn, "po_date", week=week)
        for m in B.MEASURES:
            pos = B.pos_behind(conn, m, "po_date", week=week)
            assert sum(p["value"] for p in pos) == br["totals"][m]
            for p in pos:
                for line in p["lines"]:
                    assert line["src_sheet"] and line["src_row"] >= 2  # source trail present


def test_independent_reconciliation_matches(loaded):
    conn, _, wb = loaded
    assert reconcile(conn, wb, AS_OF.isoformat()) == []


def test_reconciliation_catches_a_one_rupee_difference(loaded, tmp_path):
    import shutil
    import sqlite3
    from app import db
    _, path, wb = loaded
    copy = tmp_path / "tampered.db"
    shutil.copy(path, copy)
    c = db.connect(copy)
    lid = c.execute("SELECT po_line_id FROM ledger WHERE lost_paise > 0 LIMIT 1").fetchone()[0]
    c.execute("UPDATE ledger SET lost_paise = lost_paise - 100, accepted_paise = accepted_paise + 100 WHERE po_line_id = ?", (lid,))
    c.commit()
    diffs = reconcile(c, wb, AS_OF.isoformat())
    assert any(lid in d for d in diffs)


def test_api_smoke(loaded, monkeypatch):
    _, path, _ = loaded
    monkeypatch.setenv("SUPERYOU_DB", str(path))
    from app.api import app
    client = TestClient(app)
    meta = client.get("/api/meta").json()
    assert meta["synthetic"] is True and meta["dataset"]["as_of"] == AS_OF.isoformat()
    br = client.get("/api/bridge", params={"basis": "appointment_date"}).json()
    assert br["balances"] is True
    po_id = client.get("/api/pos", params={"q": "SYN-PO"}).json()[0]["po_id"]
    po = client.get(f"/api/pos/{po_id}").json()
    assert po["balances"] and po["lines"] and "PO received" in [s["status"] for s in po["stages"]]
    assert all(l["src_row"] for l in po["lines"])
    lost = client.get("/api/bridge/pos", params={"measure": "lost"}).json()
    assert lost["total"] == client.get("/api/bridge").json()["totals"]["lost"]
    assert client.get("/api/bridge", params={"basis": "nonsense"}).status_code == 400
    dq = client.get("/api/data-quality").json()
    assert {d["check_name"] for d in dq} >= {"total_mismatch", "unmapped_column", "missing_date"}
