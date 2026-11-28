"""Excel ingestion driven by mapping.yaml, with validation.

Read-only with respect to sources: the workbook is opened for reading and
never written. Problems are written to the dq_issue table; rows are never
silently dropped. When a row cannot be used (for example a non-numeric
quantity), it is excluded AND reported with the action taken.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import pandas as pd

from . import config

ERROR, WARNING, INFO = "error", "warning", "info"


@dataclass
class Issue:
    severity: str
    check_name: str
    message: str
    action: str = ""
    src_sheet: str | None = None
    src_row: int | None = None
    po_id: str | None = None


@dataclass
class ParsedWorkbook:
    source_file: str
    synthetic: bool
    synthetic_as_of: str | None
    tables: dict[str, list[dict[str, Any]]]
    issues: list[Issue] = field(default_factory=list)
    synthetic_info: dict = field(default_factory=dict)


# ---------------------------------------------------------------- coercion

def _blank(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    if v is pd.NaT:
        return True
    return isinstance(v, str) and not v.strip()


def text(v) -> str | None:
    if _blank(v):
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def to_iso(v) -> tuple[str | None, bool]:
    """Returns (ISO string, ok). Dates become YYYY-MM-DD; datetimes keep time."""
    if _blank(v):
        return None, True
    try:
        if isinstance(v, str):
            v = pd.Timestamp(v.strip())
        if isinstance(v, pd.Timestamp):
            v = v.to_pydatetime()
        if isinstance(v, datetime):
            if v.tzinfo is None and v.hour == v.minute == v.second == 0:
                return v.date().isoformat(), True
            return v.isoformat(timespec="minutes"), True
        if isinstance(v, date):
            return v.isoformat(), True
    except (ValueError, TypeError):
        pass
    return None, False


def to_qty(v) -> tuple[int | None, str | None]:
    """Returns (value, problem). Blank is allowed (None, None)."""
    if _blank(v):
        return None, None
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        return None, "non-numeric"
    if d < 0:
        return None, "negative"
    if d != d.to_integral_value():
        return None, "not a whole number"
    return int(d), None


def to_paise(v) -> tuple[int | None, str | None]:
    if _blank(v):
        return None, None
    try:
        d = Decimal(str(v).replace(",", "").replace("₹", "").strip())
    except InvalidOperation:
        return None, "non-numeric"
    if d < 0:
        return None, "negative"
    return int((d * 100).quantize(Decimal("1"))), None


# ---------------------------------------------------------------- reading

def read_workbook(path: Path | str, mapping: dict | None = None) -> ParsedWorkbook:
    path = Path(path)
    mapping = mapping or config.mapping()
    raw = pd.read_excel(path, sheet_name=None, dtype=object, engine="openpyxl")
    marker = mapping.get("synthetic_marker_sheet", "_SYNTHETIC")
    synthetic, synthetic_as_of, kv = False, None, {}
    if marker in raw:
        kv = {str(r["key"]): str(r["value"]) for _, r in raw[marker].iterrows()}
        synthetic = kv.get("synthetic", "").lower() == "true"
        synthetic_as_of = kv.get("as_of")

    issues: list[Issue] = []
    tables: dict[str, list[dict]] = {}
    known_sheets = {marker}
    for df in raw.values():
        df.columns = [str(c).strip() for c in df.columns]
    # A sheet may feed several tables (flat, single-sheet exports). A column
    # is "unmapped" only if no table reads it from that sheet.
    used: dict[str, set] = {}
    for spec in mapping["tables"].values():
        used.setdefault(spec["sheet"], set()).update(spec["columns"])
    for sheet, cols_used in used.items():
        if sheet in raw:
            for c in raw[sheet].columns:
                if c not in cols_used:
                    issues.append(Issue(INFO, "unmapped_column", f"Column '{c}' in sheet '{sheet}' is not in the mapping.",
                                        "Column ignored. Add it to the mapping file if it is needed.", sheet))
    for table, spec in mapping["tables"].items():
        sheet = spec["sheet"]
        known_sheets.add(sheet)
        cols: dict[str, str] = spec["columns"]
        if sheet not in raw:
            sev = ERROR if table in ("purchase_order", "po_line") else WARNING
            issues.append(Issue(sev, "missing_sheet", f"Sheet '{sheet}' (for {table}) not found in workbook.",
                                "Table left empty; stages from it will not show.", sheet))
            tables[table] = []
            continue
        df = raw[sheet]
        missing_required = [canon for canon in spec.get("required", []) if canon not in {cols[c] for c in df.columns if c in cols}]
        if missing_required:
            issues.append(Issue(ERROR, "missing_required_column",
                                f"Sheet '{sheet}' lacks mapped column(s) for: {', '.join(missing_required)}.",
                                "Whole sheet skipped.", sheet))
            tables[table] = []
            continue
        # Flat-layout options (all optional; see config/mapping_flat.yaml):
        #   only_if_source_blank: source columns that must be empty for a row to
        #     belong to this table (e.g. a rejection with no GRN number)
        #   skip_if_blank: canonical fields; a row with all of them empty is not
        #     a record of this table (e.g. a line row with no GRN)
        #   merge_identical_repeats: identical repeated rows (a header repeated on
        #     every line) are merged into one, and reported
        only_blank = [c for c in spec.get("only_if_source_blank", []) if c in df.columns]
        skip_blank = spec.get("skip_if_blank", [])
        rows, seen, merged = [], {}, []
        for i, rec in enumerate(df.to_dict("records")):
            if any(not _blank(rec.get(c)) for c in only_blank):
                continue
            row = {canon: rec.get(src) for src, canon in cols.items() if src in df.columns}
            if skip_blank and all(_blank(row.get(f)) for f in skip_blank):
                continue
            if spec.get("merge_identical_repeats"):
                sig = tuple((k, None if _blank(v) else str(v)) for k, v in sorted(row.items()))
                if sig in seen:
                    merged.append((i + 2, seen[sig]))
                    continue
                seen[sig] = i + 2
            row["src_file"], row["src_sheet"], row["src_row"] = path.name, sheet, i + 2  # header is row 1
            rows.append(row)
        if merged:
            listed = ", ".join(f"{a}->{b}" for a, b in merged[:40]) + (" ..." if len(merged) > 40 else "")
            issues.append(Issue(INFO, "merged_repeats", f"{len(merged)} identical repeated row(s) for {table} in sheet '{sheet}' "
                                f"(flat layout) were merged into the first occurrence: {listed}.",
                                "Merged, not dropped: the values are identical.", sheet))
        tables[table] = rows
    for s in raw:
        if s not in known_sheets:
            issues.append(Issue(INFO, "unmapped_sheet", f"Sheet '{s}' is not in mapping.yaml.", "Sheet ignored.", s))
    return ParsedWorkbook(path.name, synthetic, synthetic_as_of, tables, issues, kv)


# ---------------------------------------------------------------- validation

def validate(wb: ParsedWorkbook) -> dict[str, list[dict]]:
    """Coerce types and run the validation checks. Returns clean tables and
    appends issues to wb.issues. Excluded rows are always reported."""
    I = wb.issues
    out: dict[str, list[dict]] = {}

    def at(r):
        return dict(src_sheet=r["src_sheet"], src_row=r["src_row"])

    def dates(r, fields, required=()):
        for f in fields:
            iso, ok = to_iso(r.get(f))
            if not ok:
                I.append(Issue(ERROR, "bad_date", f"{f} '{r.get(f)}' is not a date.", "Treated as missing.", po_id=text(r.get("po_id")), **at(r)))
            r[f] = iso
            if iso is None and f in required:
                I.append(Issue(ERROR if f == "po_date" else WARNING, "missing_date", f"{f} is missing.",
                               "Kept; week shows as Unassigned." if f == "po_date" else "Kept.", po_id=text(r.get("po_id")), **at(r)))

    def qtys(r, fields) -> bool:
        good = True
        for f in fields:
            v, prob = to_qty(r.get(f))
            if prob:
                I.append(Issue(ERROR, "bad_quantity", f"{f} '{r.get(f)}' is {prob}.", "Row excluded from the ledger.",
                               po_id=text(r.get("po_id")), **at(r)))
                good = False
            r[f] = v
        return good

    # purchase_order
    headers, seen = [], set()
    for r in wb.tables.get("purchase_order", []):
        r["po_id"] = text(r.get("po_id"))
        if not r["po_id"]:
            I.append(Issue(ERROR, "missing_key", "PO row has no PO number.", "Row excluded.", **at(r)))
            continue
        if r["po_id"] in seen:
            I.append(Issue(ERROR, "duplicate_po", f"PO {r['po_id']} appears more than once in the header sheet.",
                           "First row kept; this row excluded.", po_id=r["po_id"], **at(r)))
            continue
        seen.add(r["po_id"])
        for f in ("buyer", "channel", "buyer_warehouse", "source_warehouse", "po_status"):
            r[f] = text(r.get(f))
        dates(r, ("po_date", "requested_delivery_date", "validity_date", "cancelled_date"),
              required=("po_date", "requested_delivery_date"))
        r["total_value_paise"], prob = to_paise(r.pop("total_value", None))
        if prob:
            I.append(Issue(WARNING, "bad_value", f"PO total value is {prob}.", "Ignored; line values are used.", po_id=r["po_id"], **at(r)))
        headers.append(r)
    out["purchase_order"] = headers
    header_ids = {h["po_id"] for h in headers}

    # po_line
    lines, seen_l = [], set()
    for r in wb.tables.get("po_line", []):
        r["po_id"], r["sku"], r["sku_name"] = text(r.get("po_id")), text(r.get("sku")), text(r.get("sku_name"))
        if not r["po_id"] or not r["sku"]:
            I.append(Issue(ERROR, "missing_key", "PO line has no PO number or SKU.", "Row excluded from the ledger.", **at(r)))
            continue
        ok = qtys(r, ("qty_ordered",))
        r["unit_price_paise"], prob = to_paise(r.pop("unit_price", None))
        if prob or r["unit_price_paise"] is None:
            I.append(Issue(ERROR, "bad_value", f"Unit price is {prob or 'missing'}.", "Row excluded from the ledger.", po_id=r["po_id"], **at(r)))
            ok = False
        if r["qty_ordered"] is None and ok:
            I.append(Issue(ERROR, "bad_quantity", "Ordered quantity is missing.", "Row excluded from the ledger.", po_id=r["po_id"], **at(r)))
            ok = False
        if not ok:
            continue
        key = (r["po_id"], r["sku"])
        if key in seen_l:
            I.append(Issue(ERROR, "duplicate_po_line", f"PO line {r['po_id']} / {r['sku']} appears more than once.",
                           "First row kept; this row excluded from the ledger.", po_id=r["po_id"], **at(r)))
            continue
        if r["po_id"] not in header_ids:
            I.append(Issue(ERROR, "orphan_line", f"PO line for {r['po_id']} has no PO header row.",
                           "Row excluded from the ledger.", po_id=r["po_id"], **at(r)))
            continue
        seen_l.add(key)
        r["value_ordered_paise"] = r["qty_ordered"] * r["unit_price_paise"]
        given, _ = to_paise(r.pop("value_ordered", None))
        if given is not None and given != r["value_ordered_paise"]:
            I.append(Issue(WARNING, "line_value_mismatch",
                           f"Line value {given / 100:,.2f} differs from qty x price {r['value_ordered_paise'] / 100:,.2f}.",
                           "Qty x price used.", po_id=r["po_id"], **at(r)))
        r["po_line_id"] = f"{r['po_id']}|{r['sku']}"
        lines.append(r)
    out["po_line"] = lines
    line_ids = {(l["po_id"], l["sku"]): l for l in lines}

    # header total vs line sum
    sums: dict[str, int] = {}
    for l in lines:
        sums[l["po_id"]] = sums.get(l["po_id"], 0) + l["value_ordered_paise"]
    for h in headers:
        if h["total_value_paise"] is not None and h["po_id"] in sums and h["total_value_paise"] != sums[h["po_id"]]:
            I.append(Issue(WARNING, "total_mismatch",
                           f"PO total {h['total_value_paise'] / 100:,.2f} does not match sum of lines {sums[h['po_id']] / 100:,.2f}.",
                           "Line values are used; header total ignored.", po_id=h["po_id"], src_sheet=h["src_sheet"], src_row=h["src_row"]))

    def stage_rows(table, qty_fields, date_fields, key_sku=True):
        rows = []
        for r in wb.tables.get(table, []):
            r["po_id"] = text(r.get("po_id"))
            if key_sku:
                r["sku"] = text(r.get("sku"))
            if not r["po_id"]:
                I.append(Issue(ERROR, "missing_key", f"{table} row has no PO number.", "Row excluded.", **at(r)))
                continue
            if not qtys(r, qty_fields):
                continue
            dates(r, date_fields)
            if key_sku and (r["po_id"], r["sku"]) not in line_ids:
                I.append(Issue(WARNING, "unknown_line", f"{table} row for {r['po_id']} / {r['sku']} matches no ledger line.",
                               "Row excluded.", po_id=r["po_id"], **at(r)))
                continue
            if not key_sku and r["po_id"] not in header_ids:
                I.append(Issue(WARNING, "unknown_po", f"{table} row for {r['po_id']} matches no PO.", "Row excluded.", po_id=r["po_id"], **at(r)))
                continue
            rows.append(r)
        return rows

    ful = stage_rows("fulfilment", ("qty_reserved", "qty_packed", "qty_dispatched"), ("reserved_date", "packed_date", "expiry", "dispatch_date"))
    for r in ful:
        r["source_warehouse"], r["batch"] = text(r.get("source_warehouse")), text(r.get("batch"))
        for q, d in (("qty_reserved", "reserved_date"), ("qty_packed", "packed_date"), ("qty_dispatched", "dispatch_date")):
            if r.get(q) is not None and r.get(d) is None:
                I.append(Issue(WARNING, "missing_date", f"{q} given without {d}.", "Stage shown without a date.", po_id=r["po_id"], **at(r)))
    out["fulfilment"] = ful

    inb = stage_rows("inbound", ("qty_inbound",), ("cm_dispatch_date", "expected_receipt_date", "received_date"))
    for r in inb:
        r["manufacturer"], r["warehouse"] = text(r.get("manufacturer")), text(r.get("warehouse"))
    out["inbound"] = inb

    shp = stage_rows("shipment", (), ("dispatch_ts", "eta", "delivered_ts"), key_sku=False)
    for r in shp:
        r["shipment_id"], r["transporter"] = text(r.get("shipment_id")), text(r.get("transporter"))
    out["shipment"] = shp

    apt = stage_rows("appointment", (), ("appointment_date", "booked_date"), key_sku=False)
    for r in apt:
        r["slot"] = text(r.get("slot"))
    out["appointment"] = apt

    grns = []
    for r in stage_rows("grn", ("qty_accepted", "qty_rejected"), ("grn_date",)):
        r["grn_no"], r["rejection_code"] = text(r.get("grn_no")), text(r.get("rejection_code"))
        r["value_accepted_paise"], prob = to_paise(r.pop("value_accepted", None))
        if prob or r["value_accepted_paise"] is None:
            I.append(Issue(ERROR, "bad_value", f"GRN accepted value is {prob or 'missing'}.", "GRN row excluded.", po_id=r["po_id"], **at(r)))
            continue
        if r["grn_date"] is None:
            I.append(Issue(ERROR, "missing_date", "GRN date is missing.", "GRN row excluded (cannot place it in time).", po_id=r["po_id"], **at(r)))
            continue
        grns.append(r)
    accepted_by_line: dict[tuple, int] = {}
    for g in grns:
        k = (g["po_id"], g["sku"])
        accepted_by_line[k] = accepted_by_line.get(k, 0) + g["value_accepted_paise"]
    for k, v in accepted_by_line.items():
        if v > line_ids[k]["value_ordered_paise"]:
            g = next(g for g in grns if (g["po_id"], g["sku"]) == k)
            I.append(Issue(ERROR, "grn_above_ordered",
                           f"GRN value {v / 100:,.2f} is above ordered value {line_ids[k]['value_ordered_paise'] / 100:,.2f} for {k[1]}.",
                           "Kept as reported; lost value on this line is negative. Check the source.", po_id=k[0], src_sheet=g["src_sheet"], src_row=g["src_row"]))
    out["grn"] = grns
    per_line: dict[tuple, list] = {}
    for g in grns:
        per_line.setdefault((g["po_id"], g["sku"]), []).append(g)
    for (po, sku), gs in per_line.items():
        if len(gs) > 1:
            I.append(Issue(INFO, "multiple_grns", f"{len(gs)} GRNs for {po} / {sku} ({', '.join(str(g.get('grn_no')) for g in gs)}).",
                           "All GRNs dated on or before the as-of date are summed as accepted value; closure follows "
                           "settings.yaml grn_closure.", po_id=po, src_sheet=gs[1]["src_sheet"], src_row=gs[1]["src_row"]))

    rej = stage_rows("rejection", ("qty_rejected",), ("rejected_date",))
    for r in rej:
        r["rejection_code"] = text(r.get("rejection_code"))
        if (r["po_id"], r["sku"]) not in per_line:
            I.append(Issue(INFO, "rejection_without_grn", f"{r['po_id']} / {r['sku']} was refused with no GRN (code {r['rejection_code'] or 'none'}).",
                           "Line closes as fully rejected; the whole value is lost.", po_id=r["po_id"], **at(r)))
        if r.get("rejected_date") is None:
            I.append(Issue(WARNING, "missing_date", "Rejection has no date.", "Rejection ignored until it has a date.", po_id=r["po_id"], **at(r)))
    out["rejection"] = rej

    rmk = stage_rows("remark", (), ("date",), key_sku=False)
    for r in rmk:
        r["text"], r["source"] = text(r.get("text")), text(r.get("source"))
    out["remark"] = rmk
    return out
