"""Loads a validated workbook into SQLite and builds the PO ledger
(one row per PO line) plus the status_event trail."""
from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config, db
from .ingest import ParsedWorkbook, read_workbook, validate
from .status_engine import Booking, Grn, LineFacts, Rejection, evaluate
from .weeks import IST, to_ist_date, today_ist, week_key

SOURCE_COLUMNS = {
    "purchase_order": ["po_id", "buyer", "channel", "buyer_warehouse", "source_warehouse", "po_date",
                       "requested_delivery_date", "validity_date", "total_value_paise", "po_status", "cancelled_date"],
    "po_line": ["po_line_id", "po_id", "sku", "sku_name", "qty_ordered", "unit_price_paise", "value_ordered_paise"],
    "fulfilment": ["po_id", "sku", "source_warehouse", "qty_reserved", "reserved_date", "qty_packed", "packed_date",
                   "batch", "expiry", "qty_dispatched", "dispatch_date"],
    "shipment": ["shipment_id", "po_id", "transporter", "dispatch_ts", "eta", "delivered_ts"],
    "inbound": ["po_id", "sku", "manufacturer", "cm_dispatch_date", "expected_receipt_date", "received_date", "qty_inbound", "warehouse"],
    "appointment": ["po_id", "appointment_date", "slot", "booked_date"],
    "grn": ["grn_no", "po_id", "sku", "grn_date", "qty_accepted", "value_accepted_paise", "qty_rejected", "rejection_code"],
    "rejection": ["po_id", "sku", "rejected_date", "qty_rejected", "rejection_code"],
    "remark": ["po_id", "date", "source", "text"],
}
TRACE = ["src_file", "src_sheet", "src_row"]


def resolve_as_of(wb: ParsedWorkbook, override: str | date | None = None) -> date:
    if override:
        return override if isinstance(override, date) else date.fromisoformat(str(override))
    s = str(config.settings().get("as_of", "today"))
    if s != "today":
        return date.fromisoformat(s)
    if wb.synthetic and wb.synthetic_as_of:
        return date.fromisoformat(wb.synthetic_as_of)
    return today_ist()


def build_line_facts(t: dict[str, list[dict]], default_validity_days: int, grn_closure: str | None = None) -> dict[str, tuple[dict, dict, LineFacts, str]]:
    """Group source rows per PO line and build the status-engine input."""
    headers = {h["po_id"]: h for h in t["purchase_order"]}
    ful = defaultdict(list)
    for r in t["fulfilment"]:
        ful[(r["po_id"], r["sku"])].append(r)
    shp = defaultdict(list)
    for r in t["shipment"]:
        shp[r["po_id"]].append(r)
    apt = defaultdict(list)
    for r in t["appointment"]:
        apt[r["po_id"]].append(r)
    grn = defaultdict(list)
    for r in t["grn"]:
        grn[(r["po_id"], r["sku"])].append(r)
    inb = defaultdict(list)
    for r in t.get("inbound", []):
        inb[(r["po_id"], r["sku"])].append(r)
    rej = defaultdict(list)
    for r in t["rejection"]:
        rej[(r["po_id"], r["sku"])].append(r)

    def first_date(rows, f):
        vals = [to_ist_date(r[f]) for r in rows if r.get(f)]
        return min(vals) if vals else None

    def total(rows, f):
        vals = [r[f] for r in rows if r.get(f) is not None]
        return sum(vals) if vals else None

    grn_closure = grn_closure or config.settings().get("grn_closure", "first_grn")
    out = {}
    for l in t["po_line"]:
        h = headers[l["po_id"]]
        key = (l["po_id"], l["sku"])
        fr, sr = ful.get(key, []), shp.get(l["po_id"], [])
        validity = h.get("validity_date")
        if not validity and h.get("po_date"):
            validity = (to_ist_date(h["po_date"]) + timedelta(days=default_validity_days)).isoformat()
        delivered = [r["delivered_ts"] for r in sr if r.get("delivered_ts")]
        transit = [r["dispatch_ts"] for r in sr if r.get("dispatch_ts")]
        src = {"po_line": (l["src_sheet"], l["src_row"]), "purchase_order": (h["src_sheet"], h["src_row"])}
        if fr:
            src["fulfilment"] = (fr[0]["src_sheet"], fr[0]["src_row"])
        if sr:
            src["shipment"] = (sr[0]["src_sheet"], sr[0]["src_row"])
        ir = inb.get(key, [])
        if ir:
            src["inbound"] = (ir[0]["src_sheet"], ir[0]["src_row"])
        received = [r["received_date"] for r in ir if r.get("received_date")]
        facts = LineFacts(
            qty_ordered=l["qty_ordered"], unit_price_paise=l["unit_price_paise"], value_ordered_paise=l["value_ordered_paise"],
            po_date=h.get("po_date"), validity_date=validity, cancelled_date=h.get("cancelled_date"),
            is_cancelled=(h.get("po_status") or "").strip().lower() == "cancelled",
            qty_reserved=total(fr, "qty_reserved"), reserved_date=first_date(fr, "reserved_date"),
            qty_packed=total(fr, "qty_packed"), packed_date=first_date(fr, "packed_date"),
            qty_dispatched=total(fr, "qty_dispatched"), dispatch_date=first_date(fr, "dispatch_date"),
            transit_ts=min(transit) if transit else None, delivered_ts=min(delivered) if delivered else None,
            bookings=[Booking(r.get("booked_date"), r["appointment_date"], r["src_sheet"], r["src_row"])
                      for r in apt.get(l["po_id"], []) if r.get("appointment_date")],
            grns=[Grn(g["grn_date"], g.get("qty_accepted") or 0, g["value_accepted_paise"], g.get("qty_rejected") or 0,
                      g["src_sheet"], g["src_row"]) for g in grn.get(key, [])],
            rejections=[Rejection(r["rejected_date"], r.get("qty_rejected") or 0, r["src_sheet"], r["src_row"])
                        for r in rej.get(key, []) if r.get("rejected_date")],
            src=src,
            batch_expiry=first_date(fr, "expiry"),
            inbound_dispatch_date=first_date(ir, "cm_dispatch_date"),
            inbound_expected_date=first_date(ir, "expected_receipt_date"),
            # received only when every inbound row for the line has arrived
            inbound_received_date=(max(received) if ir and len(received) == len(ir) else None),
            qty_inbound=total(ir, "qty_inbound"),
            grn_closure=grn_closure,
        )
        warehouse = next((r["source_warehouse"] for r in fr if r.get("source_warehouse")), None) or h.get("source_warehouse") or "Unknown"
        out[l["po_line_id"]] = (l, h, facts, warehouse)
    return out


def load_tables(conn: sqlite3.Connection) -> dict[str, list[dict]]:
    """Read the stored source rows back in the shape validate() produces, so
    facts can be rebuilt (for example to replay risk flags as of past dates)."""
    out = {}
    for table, cols in SOURCE_COLUMNS.items():
        rows = conn.execute(f"SELECT {', '.join(cols + TRACE)} FROM {table}").fetchall()
        out[table] = [dict(zip(cols + TRACE, r)) for r in rows]
    return out


def load_workbook(path: Path | str, conn: sqlite3.Connection | None = None, as_of: str | date | None = None,
                  warehouse_source=None, mapping_file: str | None = None, grn_closure: str | None = None) -> dict:
    """Full load: read, validate, store sources, build ledger. Replaces any
    previously loaded dataset (synthetic and real data are never mixed).

    warehouse_source: optional read-only WarehouseSource (app/warehouse_source.py)
    whose fulfilment, shipment and inbound rows replace the workbook's. They go
    through the same validation; the ledger logic is unchanged."""
    conn = conn or db.connect()
    db.migrate(conn)
    mapping_name = mapping_file or "mapping.yaml"
    wb = read_workbook(path, config.mapping(mapping_name))
    if warehouse_source is not None:
        wb.tables.update(warehouse_source.read_tables())
    tables = validate(wb)
    as_of_d = resolve_as_of(wb, as_of)
    settings = config.settings()

    db.clear_dataset(conn)
    for table, cols in SOURCE_COLUMNS.items():
        allc = cols + TRACE
        conn.executemany(
            f"INSERT INTO {table} ({', '.join(allc)}) VALUES ({', '.join('?' * len(allc))})",
            [tuple(r.get(c) for c in allc) for r in tables[table]],
        )

    grn_closure = grn_closure or str(settings.get("grn_closure", "first_grn"))
    facts = build_line_facts(tables, int(settings.get("default_validity_days", 10)), grn_closure)
    ledger_rows, event_rows = [], []
    for line_id, (l, h, f, warehouse) in facts.items():
        res = evaluate(f, as_of_d)
        ledger_rows.append((
            line_id, l["po_id"], l["sku"], l.get("sku_name"), h.get("buyer"), h.get("channel") or "Unknown", warehouse,
            h.get("buyer_warehouse"), h.get("po_date"),
            res.appointment_date.isoformat() if res.appointment_date else None,
            res.grn_date.isoformat() if res.grn_date else None,
            week_key(h.get("po_date")), week_key(res.appointment_date), week_key(res.grn_date),
            l["qty_ordered"], f.qty_reserved, f.qty_packed, f.qty_dispatched, res.qty_accepted, res.qty_rejected,
            res.raised_paise, res.accepted_paise, res.pending_paise, res.lost_paise,
            res.current_status, res.outcome, int(res.closed), res.close_reason, res.reschedule_count,
            l["src_file"], l["src_sheet"], l["src_row"],
        ))
        for e in res.events:
            event_rows.append((line_id, e.status, e.when.isoformat(), e.qty, e.value_paise, e.source_system, e.src_sheet, e.src_row))
    conn.executemany(f"INSERT INTO ledger VALUES ({', '.join('?' * 32)})", ledger_rows)
    conn.executemany("INSERT INTO status_event (po_line_id, status, timestamp, qty, value_paise, source_system, src_sheet, src_row) "
                     "VALUES (?,?,?,?,?,?,?,?)", event_rows)
    conn.executemany("INSERT INTO dq_issue (severity, check_name, message, action, src_file, src_sheet, src_row, po_id) VALUES (?,?,?,?,?,?,?,?)",
                     [(i.severity, i.check_name, i.message, i.action, wb.source_file, i.src_sheet, i.src_row, i.po_id) for i in wb.issues])
    meta = {
        "dataset_kind": "synthetic" if wb.synthetic else "real",
        "source_file": wb.source_file,
        "loaded_at": datetime.now(IST).isoformat(timespec="seconds"),
        "as_of": as_of_d.isoformat(),
        "po_count": str(len(tables["purchase_order"])),
        "line_count": str(len(ledger_rows)),
        "mapping": mapping_name,
        "grn_closure": grn_closure,
    }
    if wb.synthetic and wb.synthetic_info.get("remarks_mode"):
        meta["remarks_mode"] = wb.synthetic_info["remarks_mode"]
    conn.executemany("INSERT INTO dataset_meta VALUES (?, ?)", list(meta.items()))

    # Derived data (never edits ledger values): risk flags as of the as-of date.
    from . import risk_rules
    risk_rules.store(conn, risk_rules.evaluate_all(risk_rules.contexts_from_facts(facts), as_of_d), as_of_d)
    # Loss components (deterministic) and offline tags (structured + keyword).
    from . import components, tagging
    components.build(conn, wb.source_file)
    conn.commit()
    tagging.run(conn, "keyword")
    conn.commit()
    return {**meta, "issues": len(wb.issues)}
