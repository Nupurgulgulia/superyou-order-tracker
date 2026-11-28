"""FastAPI app. Read-only over source data; never writes to any source system.
The only writes are review decisions on the tracker's own tables, and those
are disabled on the hosted demo. Money is integer paise; the UI formats rupees.

Every request gets its own SQLite connection, closed when the request ends.
List endpoints cap their result size (MAX_LIMIT)."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import accuracy as acc
from . import bridge as bridge_mod
from . import cause as cause_mod
from . import config, db, risk_rules
from .components import KIND_LABEL
from .status_engine import INBOUND_PATH, MAIN_PATH
from .tagger import owners, reasons

app = FastAPI(title="SuperYou Order Visibility and Lost-Value Tracker", version="0.3.0")
DEPLOY_DIR = Path(__file__).resolve().parents[2] / "deploy"
MAX_LIMIT = 500
WH_BASIS = Query("dispatch", pattern="^(dispatch|buyer)$")


def get_conn() -> Iterator[sqlite3.Connection]:
    c = db.connect()
    try:
        db.migrate(c)
        yield c
    finally:
        c.close()


def cap(limit: int | None, default: int = MAX_LIMIT) -> int:
    return max(1, min(int(limit or default), MAX_LIMIT))


def meta_dict(c) -> dict:
    return {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM dataset_meta")}


def basis_or_default(basis: str | None) -> str:
    b = basis or config.settings()["week_basis"]
    if b not in config.WEEK_BASES:
        raise HTTPException(400, f"basis must be one of {config.WEEK_BASES}")
    return b


@app.get("/api/meta")
def meta(c=Depends(get_conn)):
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
        "buyer_warehouses": [r[0] for r in c.execute("SELECT DISTINCT COALESCE(buyer_warehouse, 'Unknown') FROM ledger ORDER BY 1")],
        "buyers": [r[0] for r in c.execute("SELECT DISTINCT buyer FROM ledger WHERE buyer IS NOT NULL ORDER BY 1")],
        "weeks": weeks,
        "dq_counts": {r[0]: r[1] for r in c.execute("SELECT severity, COUNT(*) FROM dq_issue GROUP BY 1")},
        "read_only": config.read_only_demo(),
        "risk_calibrated": risk_rules.is_calibrated(),
        "taxonomy_status": config.taxonomy().get("status", "PROPOSAL"),
        "llm_enabled": bool(config.tagging().get("llm_enabled")),
    }


@app.get("/api/bridge")
def get_bridge(basis: str | None = None, channel: str | None = None, warehouse: str | None = None, week: str | None = None,
               warehouse_basis: str = WH_BASIS, c=Depends(get_conn)):
    b = basis_or_default(basis)
    out = bridge_mod.bridge(c, b, channel, warehouse, week, warehouse_basis=warehouse_basis)
    out["value_at_risk"] = bridge_mod.value_at_risk(c, b, channel, warehouse, week, warehouse_basis=warehouse_basis)
    return out


@app.get("/api/bridge/pos")
def get_bridge_pos(measure: str = Query(..., pattern="^(raised|accepted|pending|lost)$"), basis: str | None = None,
                   channel: str | None = None, warehouse: str | None = None, week: str | None = None,
                   warehouse_basis: str = WH_BASIS, c=Depends(get_conn)):
    pos = bridge_mod.pos_behind(c, measure, basis_or_default(basis), channel, warehouse, week, warehouse_basis=warehouse_basis)
    # Total is computed over every PO; the list itself is capped.
    return {"measure": measure, "total": sum(p["value"] for p in pos), "count": len(pos), "pos": pos[:MAX_LIMIT],
            "truncated": len(pos) > MAX_LIMIT}


@app.get("/api/pos")
def search_pos(q: str = "", limit: int = 50, c=Depends(get_conn)):
    like = f"%{q.strip()}%"
    rows = c.execute(
        """SELECT po_id, MAX(buyer) buyer, MAX(channel) channel, MAX(warehouse) warehouse, MAX(po_date) po_date,
                  SUM(raised_paise) raised, SUM(accepted_paise) accepted, SUM(pending_paise) pending, SUM(lost_paise) lost,
                  COUNT(*) lines, SUM(closed) closed_lines,
                  SUM(CASE WHEN po_line_id IN (SELECT po_line_id FROM risk_flag) THEN 1 ELSE 0 END) flagged_lines
           FROM ledger WHERE po_id LIKE ? OR buyer LIKE ? OR sku LIKE ?
           GROUP BY po_id ORDER BY po_date DESC, po_id DESC LIMIT ?""", (like, like, like, cap(limit, 50))).fetchall()
    return [dict(r) | {"outcome": po_outcome(dict(r))} for r in rows]


def po_outcome(p: dict) -> str:
    if p["closed_lines"] < p["lines"]:
        return "pending"
    if p["accepted"] <= 0:
        return "lost"
    return "accepted" if p["lost"] <= 0 else "partly accepted"


def flags_by_line(c, po_id: str | None = None) -> dict[str, list[dict]]:
    sql = "SELECT f.* FROM risk_flag f" + (" JOIN ledger l USING (po_line_id) WHERE l.po_id = ?" if po_id else "")
    out: dict[str, list[dict]] = {}
    for r in c.execute(sql + " ORDER BY f.severity DESC, f.id", (po_id,) if po_id else ()):
        out.setdefault(r["po_line_id"], []).append(dict(r))
    return out


def status_label(line: dict, flags: list[dict]) -> str:
    if line["closed"]:
        return line["outcome"]
    if not flags:
        return risk_rules.ON_TRACK
    return risk_rules.LABEL_TO_STATUS[flags[0]["label"]]


@app.get("/api/pos/{po_id}")
def get_po(po_id: str, c=Depends(get_conn)):
    h = c.execute("SELECT * FROM purchase_order WHERE po_id = ?", (po_id,)).fetchone()
    if not h:
        raise HTTPException(404, f"PO {po_id} not found")
    lines = [dict(r) for r in c.execute("SELECT * FROM ledger WHERE po_id = ? ORDER BY sku", (po_id,))]
    events = [dict(r) for r in c.execute(
        "SELECT e.* FROM status_event e JOIN ledger l ON l.po_line_id = e.po_line_id WHERE l.po_id = ? ORDER BY e.timestamp, e.id", (po_id,))]
    flags = flags_by_line(c, po_id)
    comps: dict[str, list] = {}
    for r in c.execute("SELECT c.*, t.owner, t.reason, t.status, t.evidence_text, t.method, t.tagger FROM loss_component c "
                       "JOIN ledger l USING (po_line_id) LEFT JOIN loss_tag t USING (component_id) WHERE l.po_id = ?", (po_id,)):
        comps.setdefault(r["po_line_id"], []).append(dict(r) | {"kind_label": KIND_LABEL.get(r["kind"], r["kind"])})
    inbound = [dict(r) for r in c.execute("SELECT * FROM inbound WHERE po_id = ? ORDER BY sku, id", (po_id,))]
    inbound_lines = {f"{r['po_id']}|{r['sku']}" for r in inbound}
    by_line: dict[str, list] = {}
    for e in events:
        by_line.setdefault(e["po_line_id"], []).append(e)
    for l in lines:
        l["events"] = by_line.get(l["po_line_id"], [])
        l["flags"] = flags.get(l["po_line_id"], [])
        l["status_label"] = status_label(l, l["flags"])
        l["loss_components"] = comps.get(l["po_line_id"], [])

    # PO-level status path: for each stage, the latest date reached and the
    # quantity / value summed over lines that reached it. Inbound stages apply
    # only to lines replenished from the manufacturer.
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
                       "applicable_lines": len(inbound_lines) if status in INBOUND_PATH else len(lines),
                       "leg": "manufacturer to SuperYou warehouse" if status in INBOUND_PATH else "SuperYou warehouse to buyer",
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
    all_flags = [f for l in lines for f in l["flags"]]
    return {
        "header": dict(h), "lines": lines, "stages": stages, "side_events": side,
        "appointments": appts, "shipments": shipments, "remarks": remarks, "inbound": inbound,
        "totals": totals, "balances": totals["raised"] == totals["accepted"] + totals["pending"] + totals["lost"],
        "outcome": po_outcome(summary),
        "risk": {"flags": all_flags, "value_at_risk_paise": sum(l["pending_paise"] for l in lines if l["flags"]),
                 "calibrated": risk_rules.is_calibrated()},
        "dq_issues": [dict(r) for r in c.execute("SELECT * FROM dq_issue WHERE po_id = ?", (po_id,))],
    }


@app.get("/api/risk")
def get_risk(basis: str | None = None, channel: str | None = None, warehouse: str | None = None, week: str | None = None,
             buyer: str | None = None, rule: str | None = None, label: str | None = None, limit: int = MAX_LIMIT,
             c=Depends(get_conn)):
    """At-risk worklist: open lines with flags, sorted by value then days to appointment."""
    b = basis_or_default(basis)
    where, params = bridge_mod._where(b, channel, warehouse, week, buyer)
    rows = [dict(r) for r in c.execute(f"SELECT * FROM ledger{where}{' AND ' if where else ' WHERE '}closed = 0", params)]
    flags = flags_by_line(c)
    items = []
    for l in rows:
        fl = flags.get(l["po_line_id"], [])
        if rule:
            fl = fl if any(f["rule_id"] == rule for f in fl) else []
        if label:
            fl = fl if any(f["label"] == label for f in fl) else []
        if not fl:
            continue
        items.append({"po_line_id": l["po_line_id"], "po_id": l["po_id"], "sku": l["sku"], "sku_name": l["sku_name"],
                      "buyer": l["buyer"], "channel": l["channel"], "warehouse": l["warehouse"],
                      "appointment_date": l["appointment_date"], "days_to_appointment": fl[0]["days_to_appointment"],
                      "value_at_risk_paise": l["pending_paise"], "status_label": status_label(l, fl), "flags": fl,
                      "src_file": l["src_file"], "src_sheet": l["src_sheet"], "src_row": l["src_row"]})
    big = 10 ** 6
    items.sort(key=lambda i: (-i["value_at_risk_paise"], i["days_to_appointment"] if i["days_to_appointment"] is not None else big))
    rules_cfg = risk_rules.load_rules()
    return {"items": items[:cap(limit)], "value_at_risk_paise": sum(i["value_at_risk_paise"] for i in items), "lines": len(items),
            "pos": len({i["po_id"] for i in items}), "calibrated": risk_rules.is_calibrated(),
            "rules": [{"id": k, "label": v["label"], "description": v.get("description", ""), "severity": v.get("severity", 1),
                       "thresholds": {kk: vv for kk, vv in v.items() if kk not in ("id", "label", "description", "severity", "enabled")}}
                      for k, v in rules_cfg.items()],
            "skipped": [dict(r) for r in c.execute("SELECT rule_id, message, COUNT(*) AS lines FROM risk_log GROUP BY 1, 2")]}


@app.get("/api/taxonomy")
def get_taxonomy():
    return {"owners": owners(), "reasons": reasons(), "status": config.taxonomy().get("status", "PROPOSAL"), "kinds": KIND_LABEL}


@app.get("/api/cause")
def get_cause(basis: str | None = None, channel: str | None = None, warehouse: str | None = None, week: str | None = None,
              buyer: str | None = None, c=Depends(get_conn)):
    return cause_mod.summary(c, basis_or_default(basis), channel, warehouse, week, buyer)


@app.get("/api/cause/components")
def get_cause_components(basis: str | None = None, channel: str | None = None, warehouse: str | None = None,
                         week: str | None = None, buyer: str | None = None, owner: str | None = None,
                         reason: str | None = None, kind: str | None = None, limit: int = MAX_LIMIT, c=Depends(get_conn)):
    out = cause_mod.components(c, basis_or_default(basis), channel, warehouse, week, buyer, owner, reason, kind)
    out["count"] = len(out["components"])
    out["components"] = out["components"][:cap(limit)]
    return out


@app.get("/api/review-queue")
def get_review_queue(status: str = "needs_review", owner: str | None = None, reason: str | None = None, kind: str | None = None,
                     limit: int = MAX_LIMIT, c=Depends(get_conn)):
    out = cause_mod.review_queue(c, status, owner, reason, kind)
    out["items"] = out["items"][:cap(limit)]
    return out


class ReviewBody(BaseModel):
    action: str
    owner: str | None = None
    reason: str | None = None
    note: str | None = None


@app.post("/api/tags/{tag_id}/review")
def post_review(tag_id: int, body: ReviewBody, c=Depends(get_conn)):
    if config.read_only_demo():
        raise HTTPException(403, "Review is disabled on the hosted demo")
    try:
        return cause_mod.review(c, tag_id, body.action, body.owner, body.reason, body.note)
    except cause_mod.ReviewError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/accuracy")
def get_accuracy(c=Depends(get_conn)):
    """Accuracy against the reviewed sample (settings.yaml accuracy_sample).
    The sample is read only for this report, never loaded into tables. The
    hosted demo serves a report precomputed at build time."""
    import os
    override = os.environ.get("SUPERYOU_ACCURACY_SAMPLE")   # used by the end-to-end tests
    path = Path(override).resolve() if override else (config.BACKEND_DIR / config.settings().get("accuracy_sample", "")).resolve()
    if path.is_file():
        return acc.report(c, acc.load_sample(path), path.name)
    bundled = DEPLOY_DIR / "accuracy_report.json"
    if bundled.is_file():
        return json.loads(bundled.read_text(encoding="utf-8")) | {"precomputed": True}
    return {"available": False, "message": "No reviewed sample found. Put SuperYou's reviewed sample at the path in "
                                           "settings.yaml accuracy_sample (format: docs/reviewed_sample_template.csv)."}


@app.get("/api/data-quality")
def data_quality(limit: int = MAX_LIMIT, c=Depends(get_conn)):
    return [dict(r) for r in c.execute(
        "SELECT * FROM dq_issue ORDER BY CASE severity WHEN 'error' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id LIMIT ?",
        (cap(limit),))]


# Serve the built frontend when present (one-command run).
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if DIST.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        return FileResponse(f if path and f.is_file() else DIST / "index.html")
