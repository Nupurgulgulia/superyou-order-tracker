"""Loss components: a deterministic split of each closed line's lost value.

Rupee values come from rules, never from a tagger. For every closed line with
lost_paise > 0 the lost value is allocated in this order, each capped at
what is left, so components are never negative and always sum to lost_paise:

  cancelled_expired  the line was cancelled or expired before anything was
                     dispatched: the whole lost value (see DECISIONS C1)
  not_supplied       (ordered - dispatched) x unit price; only when the
                     dispatched quantity is known
  refused            rejected quantity x unit price, with the buyer's code
  residual           whatever is left (absorbs rounding and unknown dispatch)

Over-accepted lines (lost value below zero) are reported to the Data
Quality table and get no components.
"""
from __future__ import annotations

import sqlite3
from collections import defaultdict

KIND_LABEL = {
    "not_supplied": "Not supplied",
    "refused": "Refused at buyer",
    "cancelled_expired": "Cancelled or expired before dispatch",
    "residual": "Unexplained residual",
}


def split_line(lost: int, price: int, qty_ordered: int, qty_dispatched: int | None, rejected: list[tuple],
               close_reason: str | None) -> list[dict]:
    """Pure allocation. rejected = [(qty, code, sheet, row), ...].
    Returns [{kind, qty, value_paise, source_code, src_sheet, src_row}] with
    every value > 0 and sum == lost (for lost > 0)."""
    if lost <= 0:
        return []
    left, out = lost, []

    def take(kind, value, qty=None, code=None, sheet=None, row=None):
        nonlocal left
        v = min(left, max(0, value))
        if v > 0:
            out.append({"kind": kind, "qty": qty, "value_paise": v, "source_code": code, "src_sheet": sheet, "src_row": row})
            left -= v

    if close_reason in ("cancelled", "expired") and not qty_dispatched:
        take("cancelled_expired", lost, qty_ordered, close_reason)
        return out
    if qty_dispatched is not None:
        short = max(0, qty_ordered - qty_dispatched)
        take("not_supplied", short * price, short)
    if rejected:
        qty = sum(q for q, *_ in rejected)
        codes = "+".join(sorted({c for _, c, *_ in rejected if c})) or None
        take("refused", qty * price, qty, codes, rejected[0][2], rejected[0][3])
    take("residual", left)
    return out


def build(conn: sqlite3.Connection, src_file: str | None = None) -> dict:
    """Rebuild loss_component from the ledger. Returns counts."""
    conn.execute("DELETE FROM loss_component")
    rej = defaultdict(list)
    for r in conn.execute("SELECT po_id, sku, qty_rejected, rejection_code, src_sheet, src_row FROM grn WHERE qty_rejected > 0"):
        rej[f"{r[0]}|{r[1]}"].append((r[2], r[3], r[4], r[5]))
    for r in conn.execute("SELECT po_id, sku, qty_rejected, rejection_code, src_sheet, src_row FROM rejection WHERE qty_rejected > 0"):
        rej[f"{r[0]}|{r[1]}"].append((r[2], r[3], r[4], r[5]))
    ful_src = {f"{r[0]}|{r[1]}": (r[2], r[3]) for r in conn.execute("SELECT po_id, sku, src_sheet, src_row FROM fulfilment")}
    po_src = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT po_id, src_sheet, src_row FROM purchase_order")}

    rows, over = [], 0
    q = ("SELECT l.po_line_id, l.po_id, l.lost_paise, l.qty_ordered, l.qty_dispatched, l.close_reason, "
         "l.src_sheet, l.src_row, p.unit_price_paise FROM ledger l JOIN po_line p USING (po_line_id) WHERE l.closed = 1")
    for lid, po, lost, qo, qd, why, sh, rw, price in conn.execute(q).fetchall():
        if lost < 0:
            over += 1
            conn.execute("INSERT INTO dq_issue (severity, check_name, message, action, src_file, src_sheet, src_row, po_id) "
                         "VALUES ('warning','over_accepted',?,?,?,?,?,?)",
                         (f"Line {lid} accepted more than ordered (lost value {lost / 100:,.2f}).",
                          "Excluded from loss components and tagging.", src_file, sh, rw, po))
            continue
        for c in split_line(lost, price, qo, qd, rej.get(lid, []), why):
            sheet, row = c["src_sheet"], c["src_row"]
            if sheet is None:
                sheet, row = {"not_supplied": ful_src.get(lid, (sh, rw)), "cancelled_expired": po_src.get(po, (sh, rw))}.get(c["kind"], (sh, rw))
            rows.append((f"{lid}#{c['kind']}", lid, c["kind"], c["qty"], c["value_paise"], c["source_code"], sheet, row))
    conn.executemany("INSERT INTO loss_component VALUES (?,?,?,?,?,?,?,?)", rows)
    return {"components": len(rows), "over_accepted": over}
