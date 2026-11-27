"""FastAPI app. Read-only over the tracker database; never writes to any
source system. Money is returned in integer paise; the UI formats rupees."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import bridge as bridge_mod
from . import config, db
from .status_engine import MAIN_PATH

app = FastAPI(title="SuperYou Order Visibility and Lost-Value Tracker", version="0.1.0")


def conn():
    c = db.connect()
    db.migrate(c)
    return c


def meta_dict(c) -> dict:
    return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM dataset_meta")}


def basis_or_default(basis: str | None) -> str:
    b = basis or config.settings()["week_basis"]
    if b not in config.WEEK_BASES:
        raise HTTPException(400, f"basis must be one of {config.WEEK_BASES}")
    return b


@app.get("/api/meta")
def meta():
    c = conn()
    m = meta_dict(c)
    weeks = {b: [r[0] for r in c.execute(f"SELECT DISTINCT {col} FROM ledger ORDER BY {col}")]
             for b, col in bridge_mod.WEEK_COL.items()}
    return {
        "loaded": bool(m),
        "dataset": m,
        "synthetic": m.get("dataset_kind") == "synthetic",
        "default_basis": config.settings()["week_basis"],
        "bases": list(config.WEEK_BASES),
        "channels": [r[0] for r in c.execute("SELECT DISTINCT channel FROM ledger ORDER BY 1")],
        "warehouses": [r[0] for r in c.execute("SELECT DISTINCT warehouse FROM ledger ORDER BY 1")],
        "weeks": weeks,
        "dq_counts": {r[0]: r[1] for r in c.execute("SELECT severity, COUNT(*) FROM dq_issue GROUP BY 1")},
    }


@app.get("/api/bridge")
def get_bridge(basis: str | None = None, channel: str | None = None, warehouse: str | None = None, week: str | None = None):
    return bridge_mod.bridge(conn(), basis_or_default(basis), channel, warehouse, week)


@app.get("/api/bridge/pos")
def get_bridge_pos(measure: str = Query(..., pattern="^(raised|accepted|pending|lost)$"), basis: str | None = None,
                   channel: str | None = None, warehouse: str | None = None, week: str | None = None):
    pos = bridge_mod.pos_behind(conn(), measure, basis_or_default(basis), channel, warehouse, week)
    return {"measure": measure, "total": sum(p["value"] for p in pos), "pos": pos}


@app.get("/api/pos")
def search_pos(q: str = "", limit: int = 50):
    c = conn()
    like = f"%{q.strip()}%"
    rows = c.execute(
        """SELECT po_id, MAX(buyer) buyer, MAX(channel) channel, MAX(warehouse) warehouse, MAX(po_date) po_date,
                  SUM(raised_paise) raised, SUM(accepted_paise) accepted, SUM(pending_paise) pending, SUM(lost_paise) lost,
                  COUNT(*) lines, SUM(closed) closed_lines
           FROM ledger WHERE po_id LIKE ? OR buyer LIKE ? OR sku LIKE ?
           GROUP BY po_id ORDER BY po_date DESC, po_id DESC LIMIT ?""", (like, like, like, limit)).fetchall()
    return [dict(r) | {"outcome": po_outcome(dict(r))} for r in rows]


def po_outcome(p: dict) -> str:
    if p["closed_lines"] < p["lines"]:
        return "pending"
    if p["accepted"] <= 0:
        return "lost"
    return "accepted" if p["lost"] <= 0 else "partly accepted"


@app.get("/api/pos/{po_id}")
def get_po(po_id: str):
    c = conn()
    h = c.execute("SELECT * FROM purchase_order WHERE po_id = ?", (po_id,)).fetchone()
    if not h:
        raise HTTPException(404, f"PO {po_id} not found")
    lines = [dict(r) for r in c.execute("SELECT * FROM ledger WHERE po_id = ? ORDER BY sku", (po_id,))]
    events = [dict(r) for r in c.execute(
        "SELECT e.* FROM status_event e JOIN ledger l ON l.po_line_id = e.po_line_id WHERE l.po_id = ? ORDER BY e.timestamp, e.id", (po_id,))]
    by_line: dict[str, list] = {}
    for e in events:
        by_line.setdefault(e["po_line_id"], []).append(e)
    for l in lines:
        l["events"] = by_line.get(l["po_line_id"], [])

    # PO-level status path: for each main stage, the latest date reached and
    # the quantity / value summed over lines that reached it.
    stages = []
    for status in MAIN_PATH:
        hits = [e for e in events if e["status"] == status]
        line_ids = {e["po_line_id"] for e in hits}
        latest_per_line = {}
        for e in hits:
            latest_per_line[e["po_line_id"]] = e
        qty = sum((e["qty"] or 0) for e in latest_per_line.values()) if any(e["qty"] is not None for e in hits) else None
        val = sum((e["value_paise"] or 0) for e in latest_per_line.values()) if any(e["value_paise"] is not None for e in hits) else None
        stages.append({"status": status, "reached_lines": len(line_ids), "total_lines": len(lines),
                       "first_date": min((e["timestamp"] for e in hits), default=None),
                       "last_date": max((e["timestamp"] for e in hits), default=None),
                       "qty": qty, "value_paise": val})
    side = sorted({e["status"] for e in events} - set(MAIN_PATH))
    appts = [dict(r) for r in c.execute("SELECT * FROM appointment WHERE po_id = ? ORDER BY booked_date, id", (po_id,))]
    shipments = [dict(r) for r in c.execute("SELECT * FROM shipment WHERE po_id = ?", (po_id,))]
    remarks = [dict(r) for r in c.execute("SELECT * FROM remark WHERE po_id = ? ORDER BY date, id", (po_id,))]
    totals = {m: sum(l[f"{m}_paise"] for l in lines) for m in bridge_mod.MEASURES}
    summary = {"raised": totals["raised"], "accepted": totals["accepted"], "pending": totals["pending"], "lost": totals["lost"],
               "lines": len(lines), "closed_lines": sum(l["closed"] for l in lines)}
    return {
        "header": dict(h), "lines": lines, "stages": stages, "side_events": side,
        "appointments": appts, "shipments": shipments, "remarks": remarks,
        "totals": totals, "balances": totals["raised"] == totals["accepted"] + totals["pending"] + totals["lost"],
        "outcome": po_outcome(summary),
        "dq_issues": [dict(r) for r in c.execute("SELECT * FROM dq_issue WHERE po_id = ?", (po_id,))],
    }


@app.get("/api/data-quality")
def data_quality():
    c = conn()
    return [dict(r) for r in c.execute(
        "SELECT * FROM dq_issue ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id")]


# Serve the built frontend when present (one-command run).
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
