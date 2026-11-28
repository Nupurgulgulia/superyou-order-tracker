"""Cause view, review queue and review actions (queries over the tracker DB).

Lost value by owner and reason comes from loss components (rule-based rupee
values) joined to their tags. Totals must equal the bridge's lost value for
the same filters; the API reports that as "Cause totals balance: yes/no".
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime

from . import bridge as B
from . import config
from .components import KIND_LABEL
from .tagger import owners, reasons
from .tagging import remarks_for
from .weeks import IST

UNTAGGED = "untagged"


class ReviewError(ValueError):
    pass


class ReadOnlyError(PermissionError):
    pass


def _rows(conn, basis, channel=None, warehouse=None, week=None, buyer=None, extra="", extra_params=()):
    where, params = B._where(basis, channel, warehouse, week, buyer, prefix="l.")
    cond = where + ((" AND " if where else " WHERE ") + extra if extra else "")
    sql = ("SELECT c.component_id, c.po_line_id, c.kind, c.qty, c.value_paise, c.source_code, c.src_sheet, c.src_row, "
           "l.po_id, l.sku, l.sku_name, l.buyer, l.channel, l.warehouse, "
           "t.id AS tag_id, COALESCE(t.owner, 'untagged') AS owner, COALESCE(t.reason, 'untagged') AS reason, "
           "t.confidence, t.method, t.tagger, t.evidence_text, t.needs_review, t.status, t.reviewer_note "
           "FROM loss_component c JOIN ledger l USING (po_line_id) LEFT JOIN loss_tag t USING (component_id)" + cond)
    return [dict(r) for r in conn.execute(sql, list(params) + list(extra_params))]


def summary(conn: sqlite3.Connection, basis: str = "po_date", channel=None, warehouse=None, week=None, buyer=None) -> dict:
    rows = _rows(conn, basis, channel, warehouse, week, buyer)
    total = sum(r["value_paise"] for r in rows)
    bridge_lost = B.bridge(conn, basis, channel, warehouse, week, buyer)["totals"]["lost"]

    def grouped(key):
        g = defaultdict(lambda: {"value_paise": 0, "count": 0})
        for r in rows:
            g[r[key]]["value_paise"] += r["value_paise"]
            g[r[key]]["count"] += 1
        out, cum = [], 0
        for k, v in sorted(g.items(), key=lambda kv: -kv[1]["value_paise"]):
            cum += v["value_paise"]
            out.append({"key": k, **v, "share": v["value_paise"] / total if total else 0, "cumulative_share": cum / total if total else 0})
        return out

    by_owner, by_reason = grouped("owner"), grouped("reason")
    matrix = defaultdict(int)
    for r in rows:
        matrix[(r["owner"], r["reason"])] += r["value_paise"]
    unknown = sum(r["value_paise"] for r in rows if r["owner"] in ("unknown", UNTAGGED) or r["reason"] in ("unknown", UNTAGGED))
    waiting = sum(r["value_paise"] for r in rows if r["status"] == "needs_review")
    return {
        "basis": basis, "filters": {"channel": channel, "warehouse": warehouse, "week": week, "buyer": buyer},
        "total_lost_paise": total, "bridge_lost_paise": bridge_lost, "balances": total == bridge_lost,
        "components": len(rows),
        "by_owner": by_owner, "by_reason": by_reason,
        "matrix": {"owners": [o["key"] for o in by_owner], "reasons": [x["key"] for x in by_reason],
                   "cells": [{"owner": o, "reason": x, "value_paise": v} for (o, x), v in matrix.items()]},
        "unknown_paise": unknown, "unknown_share": unknown / total if total else 0,
        "awaiting_review_paise": waiting, "awaiting_review_share": waiting / total if total else 0,
    }


def components(conn, basis="po_date", channel=None, warehouse=None, week=None, buyer=None, owner=None, reason=None, kind=None) -> dict:
    extra, ps = [], []
    for col, val in (("COALESCE(t.owner, 'untagged')", owner), ("COALESCE(t.reason, 'untagged')", reason), ("c.kind", kind)):
        if val:
            extra.append(f"{col} = ?")
            ps.append(val)
    rows = _rows(conn, basis, channel, warehouse, week, buyer, " AND ".join(extra), ps)
    for r in rows:
        r["kind_label"] = KIND_LABEL.get(r["kind"], r["kind"])
    rows.sort(key=lambda r: -r["value_paise"])
    return {"total_paise": sum(r["value_paise"] for r in rows), "components": rows}


def review_queue(conn: sqlite3.Connection, status: str = "needs_review", owner=None, reason=None, kind=None) -> dict:
    """Items that needed review (needs_review = 1), by default the ones still waiting."""
    cond, ps = ["t.needs_review = 1"], []
    if status and status != "all":
        cond.append("t.status = ?")
        ps.append(status)
    for col, val in (("t.owner", owner), ("t.reason", reason), ("c.kind", kind)):
        if val:
            cond.append(f"{col} = ?")
            ps.append(val)
    sql = ("SELECT t.id AS tag_id, t.component_id, t.owner, t.reason, t.confidence, t.method, t.tagger, t.evidence_text, "
           "t.status, t.reviewer_note, t.reviewed_at, c.kind, c.qty, c.value_paise, c.source_code, c.src_sheet, c.src_row, "
           "l.po_id, l.sku, l.sku_name, l.buyer, l.qty_ordered, l.qty_dispatched, l.qty_rejected "
           "FROM loss_tag t JOIN loss_component c USING (component_id) JOIN ledger l ON l.po_line_id = c.po_line_id "
           f"WHERE {' AND '.join(cond)} ORDER BY c.value_paise DESC, t.id")
    items = [dict(r) for r in conn.execute(sql, ps)]
    remarks = defaultdict(list)
    for po, text, src_sheet, src_row in conn.execute("SELECT po_id, text, src_sheet, src_row FROM remark WHERE text IS NOT NULL ORDER BY date, id"):
        remarks[po].append({"text": text, "src_sheet": src_sheet, "src_row": src_row})
    for it in items:
        texts = remarks_for([r["text"] for r in remarks[it["po_id"]]], it["sku"])
        it["remarks"] = [r for r in remarks[it["po_id"]] if r["text"] in texts]
        it["kind_label"] = KIND_LABEL.get(it["kind"], it["kind"])
    done = conn.execute("SELECT COUNT(*) FROM loss_tag WHERE needs_review = 1 AND status = 'reviewed'").fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM loss_tag WHERE needs_review = 1").fetchone()[0]
    waiting = conn.execute("SELECT COALESCE(SUM(c.value_paise), 0) FROM loss_tag t JOIN loss_component c USING (component_id) "
                           "WHERE t.status = 'needs_review'").fetchone()[0]
    return {"items": items, "reviewed": done, "total": total, "waiting_paise": waiting, "read_only": config.read_only_demo()}


def review(conn: sqlite3.Connection, tag_id: int, action: str, owner: str | None = None, reason: str | None = None,
           note: str | None = None, actor: str = "local reviewer") -> dict:
    """Record a human decision. Sets method 'human' and status 'reviewed';
    re-tagging never overwrites it. Every change is written to tag_audit."""
    if config.read_only_demo():
        raise ReadOnlyError("Review is disabled on the hosted demo.")
    t = conn.execute("SELECT * FROM loss_tag WHERE id = ?", (tag_id,)).fetchone()
    if not t:
        raise ReviewError(f"tag {tag_id} not found")
    if action == "confirm":
        new_owner, new_reason = t["owner"], t["reason"]
    elif action == "change":
        if owner not in owners() or reason not in reasons():
            raise ReviewError(f"owner and reason must come from config/taxonomy.yaml (got {owner!r}, {reason!r})")
        new_owner, new_reason = owner, reason
    elif action == "mark_unknown":
        new_owner, new_reason = "unknown", "unknown"
    else:
        raise ReviewError("action must be confirm, change or mark_unknown")
    now = datetime.now(IST).isoformat(timespec="seconds")
    conn.execute("UPDATE loss_tag SET owner = ?, reason = ?, method = 'human', status = 'reviewed', reviewer_note = ?, "
                 "reviewed_at = ? WHERE id = ?", (new_owner, new_reason, note, now, tag_id))
    conn.execute("INSERT INTO tag_audit (tag_id, component_id, action, old_owner, old_reason, new_owner, new_reason, note, actor, at) "
                 "VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (tag_id, t["component_id"], action, t["owner"], t["reason"], new_owner, new_reason, note, actor, now))
    conn.commit()
    return dict(conn.execute("SELECT * FROM loss_tag WHERE id = ?", (tag_id,)).fetchone())
