"""Weekly bridge: Raised = Accepted + Pending + Lost, by channel, warehouse
and week, computed from the ledger. Values are integer paise.

"Warehouse" has two meanings (switchable): the SuperYou dispatching
warehouse (default) or the buyer's warehouse the PO is delivered to."""
from __future__ import annotations

import sqlite3

from .config import WEEK_BASES

WEEK_COL = {"po_date": "week_po", "appointment_date": "week_appointment", "grn_date": "week_grn"}
MEASURES = ("raised", "accepted", "pending", "lost")
WAREHOUSE_BASES = ("dispatch", "buyer")


def wh_col(warehouse_basis: str = "dispatch", prefix: str = "") -> str:
    if warehouse_basis not in WAREHOUSE_BASES:
        raise ValueError(f"warehouse_basis must be one of {WAREHOUSE_BASES}")
    return f"{prefix}warehouse" if warehouse_basis == "dispatch" else f"COALESCE({prefix}buyer_warehouse, 'Unknown')"


def _where(basis: str, channel=None, warehouse=None, week=None, buyer=None, prefix: str = "", warehouse_basis: str = "dispatch"):
    if basis not in WEEK_BASES:
        raise ValueError(f"basis must be one of {WEEK_BASES}")
    clauses, params = [], []
    cols = ((prefix + "channel", channel), (wh_col(warehouse_basis, prefix), warehouse),
            (prefix + WEEK_COL[basis], week), (prefix + "buyer", buyer))
    for col, val in cols:
        if val:
            clauses.append(f"{col} = ?")
            params.append(val)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def _sum_sql(group: str | None):
    sel = ", ".join(f"COALESCE(SUM({m}_paise), 0) AS {m}" for m in MEASURES)
    return f"SELECT {group + ' AS key, ' if group else ''}{sel}, COUNT(DISTINCT po_id) AS po_count, COUNT(*) AS line_count FROM ledger"


def _row(r) -> dict:
    d = {m: int(r[m]) for m in MEASURES}
    d["balances"] = d["raised"] == d["accepted"] + d["pending"] + d["lost"]
    d["po_count"], d["line_count"] = r["po_count"], r["line_count"]
    return d


def bridge(conn: sqlite3.Connection, basis: str = "po_date", channel=None, warehouse=None, week=None, buyer=None,
           warehouse_basis: str = "dispatch") -> dict:
    where, params = _where(basis, channel, warehouse, week, buyer, warehouse_basis=warehouse_basis)
    wk = WEEK_COL[basis]
    totals = _row(conn.execute(_sum_sql(None) + where, params).fetchone())

    def grouped(col):
        rows = conn.execute(_sum_sql(col) + where + f" GROUP BY {col} ORDER BY {col}", params).fetchall()
        return [{"key": r["key"], **_row(r)} for r in rows]

    by_week = grouped(wk)
    by_channel = grouped("channel")
    by_warehouse = grouped(wh_col(warehouse_basis))
    all_rows_balance = conn.execute(
        "SELECT COUNT(*) FROM ledger" + where + (" AND " if where else " WHERE ")
        + "raised_paise != accepted_paise + pending_paise + lost_paise", params).fetchone()[0] == 0
    balances = (totals["balances"] and all_rows_balance
                and all(g["balances"] for g in by_week + by_channel + by_warehouse)
                and sum(g["raised"] for g in by_week) == totals["raised"]
                and sum(g["raised"] for g in by_warehouse) == totals["raised"])
    return {"basis": basis, "warehouse_basis": warehouse_basis,
            "filters": {"channel": channel, "warehouse": warehouse, "week": week, "buyer": buyer},
            "totals": totals, "balances": balances,
            "by_week": by_week, "by_channel": by_channel, "by_warehouse": by_warehouse}


def pos_behind(conn: sqlite3.Connection, measure: str, basis: str = "po_date", channel=None, warehouse=None, week=None,
               warehouse_basis: str = "dispatch", limit: int | None = None) -> list[dict]:
    """The POs (and their lines) that make up one bridge figure."""
    if measure not in MEASURES:
        raise ValueError(f"measure must be one of {MEASURES}")
    where, params = _where(basis, channel, warehouse, week, warehouse_basis=warehouse_basis)
    cond = f"{measure}_paise != 0"
    sql = f"SELECT * FROM ledger{where}{' AND ' if where else ' WHERE '}{cond} ORDER BY po_id, sku"
    pos: dict[str, dict] = {}
    for r in conn.execute(sql, params):
        p = pos.setdefault(r["po_id"], {"po_id": r["po_id"], "buyer": r["buyer"], "channel": r["channel"],
                                        "warehouse": r["warehouse"], "buyer_warehouse": r["buyer_warehouse"],
                                        "po_date": r["po_date"], "value": 0, "lines": []})
        p["value"] += r[f"{measure}_paise"]
        p["lines"].append({"po_line_id": r["po_line_id"], "sku": r["sku"], "sku_name": r["sku_name"],
                           "value": r[f"{measure}_paise"], "outcome": r["outcome"], "current_status": r["current_status"],
                           "src_file": r["src_file"], "src_sheet": r["src_sheet"], "src_row": r["src_row"]})
    out = sorted(pos.values(), key=lambda p: -p["value"])
    return out[:limit] if limit else out


def value_at_risk(conn: sqlite3.Connection, basis: str = "po_date", channel=None, warehouse=None, week=None, buyer=None,
                  warehouse_basis: str = "dispatch") -> dict:
    """Pending value of open lines with at least one risk flag (each line counted once)."""
    where, params = _where(basis, channel, warehouse, week, buyer, warehouse_basis=warehouse_basis)
    sql = (f"SELECT COUNT(*), COALESCE(SUM(pending_paise), 0), COUNT(DISTINCT po_id) FROM ledger{where}"
           f"{' AND ' if where else ' WHERE '}closed = 0 AND po_line_id IN (SELECT po_line_id FROM risk_flag)")
    n, v, pos = conn.execute(sql, params).fetchone()
    return {"lines": n, "pos": pos, "value_paise": v}
