"""Generate a clearly labelled SYNTHETIC order workbook.

Nothing here is SuperYou data. Buyers, warehouses, SKUs, prices and remarks
are invented placeholders, named "Synthetic ..." so they cannot be mistaken
for real records. The workbook carries a _SYNTHETIC marker sheet, which the
loader uses to show the "Synthetic demo data" badge.

Usage:  python scripts/generate_synthetic.py [--out PATH] [--seed N] [--clean]
"""
from __future__ import annotations

import argparse
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
DEFAULT_OUT = BACKEND.parent / "data" / "synthetic" / "synthetic_orders.xlsx"

AS_OF = date(2026, 11, 27)           # the "today" the dataset is built around
FIRST_MONDAY = date(2026, 10, 26)    # four full IST weeks: 26 Oct - 22 Nov 2026
DAYS = 28

CHANNELS = {
    "Quick commerce A (synthetic)": ["Synthetic QC Buyer 1", "Synthetic QC Buyer 2"],
    "Quick commerce B (synthetic)": ["Synthetic QC Buyer 3"],
    "Marketplace (synthetic)": ["Synthetic Marketplace Buyer 1", "Synthetic Marketplace Buyer 2"],
}
WAREHOUSES = ["Synthetic WH North", "Synthetic WH South", "Synthetic WH East", "Synthetic WH West"]
BUYER_DCS = [f"Synthetic Buyer DC {i}" for i in range(1, 9)]
TRANSPORTERS = ["Synthetic Transporter A", "Synthetic Transporter B", "Synthetic Transporter C"]
SLOTS = ["06:00-09:00", "09:00-12:00", "12:00-15:00", "15:00-18:00"]
SKUS = [(f"SYN-SKU-{i:02d}", name, price) for i, (name, price) in enumerate([
    ("Protein wafer A, single", 45), ("Protein wafer A, 6 pack", 250), ("Protein wafer B, single", 60),
    ("Protein wafer B, 6 pack", 330), ("Mini wafer, pouch", 30), ("Mini wafer, box", 160),
    ("Multigrain chips, salted", 35), ("Multigrain chips, masala", 35), ("Multigrain chips, party pack", 95),
    ("Protein puffs, pouch", 40), ("Protein puffs, box", 210), ("Protein powder, 500 g", 900),
    ("Protein powder, 1 kg", 1650), ("Creatine, 250 g", 700), ("Variety box", 480),
], start=1)]

# Outcome mix for a PO line once its timeline has fully played out.
OUTCOMES = [("full", 0.86), ("part_rejected", 0.07), ("short_supplied", 0.07),
]  # line-level mix; whole-PO failures are drawn separately below

REMARKS = {
    "part_rejected": ["{n} cases damaged in transit, rejected at dock", "Expiry below buyer norm on {n} units, rejected",
                      "{n} units label/barcode mismatch, sent back", "dmg {n} cs, GRN on balance"],
    "short_supplied": ["Short qty from WH, only {d} of {o} available", "Stock not available, part dispatch",
                       "maal kam tha WH mein, {d} bheja"],
    "fully_rejected": ["Truck reached after slot, unloading refused", "Shelf life < 60 days, full lot rejected",
                       "Appointment missed, vehicle bounced", "PO qty mismatch with invoice, full rejection"],
    "never_dispatched": ["No stock for PO before expiry", "Appointment not given by buyer DC, PO lapsed"],
    "cancelled": ["PO cancelled by buyer", "Buyer cancelled, duplicate PO"],
    "reschedule": ["Slot moved by buyer DC", "Vehicle delay, appointment re-booked", "DC capacity full, new slot"],
}


def pick(rng, weighted):
    r, acc = rng.random(), 0.0
    for item, w in weighted:
        acc += w
        if r < acc:
            return item
    return weighted[-1][0]


def at(d: date, hour: int) -> datetime:
    return datetime.combine(d, time(hour, 0))


def known(d):
    """Only facts dated on or before AS_OF exist in the export."""
    if d is None:
        return None
    dd = d.date() if isinstance(d, datetime) else d
    return d if dd <= AS_OF else None


def generate(seed: int = 7, clean: bool = False) -> dict[str, pd.DataFrame]:
    rng = random.Random(seed)
    hdr, lines, ful, shp, apt, grn, rej, rmk = ([] for _ in range(8))
    po_seq, grn_seq, shp_seq = 4500100, 880000, 61000

    for day in range(DAYS):
        po_day = FIRST_MONDAY + timedelta(days=day)
        for _ in range(rng.randint(2, 5)):
            po_seq += 1
            po_id = f"SYN-PO-{po_seq}"
            channel = rng.choice(list(CHANNELS))
            buyer = rng.choice(CHANNELS[channel])
            wh = rng.choice(WAREHOUSES)
            dc = rng.choice(BUYER_DCS)
            req = po_day + timedelta(days=rng.randint(3, 5))
            expiry = po_day + timedelta(days=10)
            po_outcome_cancel = rng.random() < 0.025
            cancelled_on = po_day + timedelta(days=rng.randint(0, 2)) if po_outcome_cancel else None

            chosen = rng.sample(SKUS, rng.randint(2, 6))
            po_total = 0
            line_rows = []
            for sku, name, price in chosen:
                qty = rng.choice([24, 48, 72, 96, 120, 144, 240, 360, 480]) if price < 500 else rng.choice([6, 12, 24, 36, 48])
                value = qty * price
                po_total += value
                line_rows.append((sku, name, price, qty, value))
                lines.append({"PO Number": po_id, "SKU": sku, "SKU Description": name,
                              "Ordered Qty": qty, "Unit Price": price, "Line Value": value})

            # Shared PO timeline
            reserve = po_day + timedelta(days=rng.randint(0, 1))
            pack = reserve + timedelta(days=rng.randint(0, 1))
            dispatch = pack + timedelta(days=rng.randint(0, 1))
            booked = po_day + timedelta(days=rng.randint(1, 2))
            appt = max(req, dispatch + timedelta(days=1))
            bookings = [(booked, appt)]
            if rng.random() < 0.12:  # rescheduled once or twice
                for _ in range(rng.randint(1, 2)):
                    new_booked = bookings[-1][1] - timedelta(days=rng.randint(0, 1))
                    bookings.append((new_booked, bookings[-1][1] + timedelta(days=rng.randint(1, 3))))
            appt = bookings[-1][1]
            delivered = at(appt, rng.choice([7, 10, 13, 16]))
            grn_day = appt + timedelta(days=rng.randint(1, 3))

            po_level = "cancelled" if po_outcome_cancel else None
            # Whole-PO failures (rejection at dock, never dispatched) affect all lines
            if po_level is None:
                r = rng.random()
                po_level = "fully_rejected" if r < 0.025 else "never_dispatched" if r < 0.045 else None

            any_dispatched = False
            for sku, name, price, qty, value in line_rows:
                outcome = po_level or pick(rng, OUTCOMES)
                if outcome == "cancelled":
                    continue
                if outcome == "never_dispatched":
                    res_qty = qty - qty  # nothing reserved
                    ful.append({"PO Number": po_id, "SKU": sku, "Source Warehouse": wh, "Reserved Qty": None,
                                "Reserved On": None, "Packed Qty": None, "Packed On": None, "Batch": None,
                                "Batch Expiry": None, "Dispatched Qty": None, "Dispatch Date": None})
                    continue
                res_qty = qty if outcome != "short_supplied" else int(qty * rng.choice([0.5, 0.6, 0.75, 0.8]))
                batch = f"SYN-B{rng.randint(1000, 9999)}"
                bexp = po_day + timedelta(days=rng.randint(70, 200) if outcome != "fully_rejected" else rng.randint(30, 55))
                ful.append({"PO Number": po_id, "SKU": sku, "Source Warehouse": wh,
                            "Reserved Qty": res_qty if known(reserve) else None, "Reserved On": known(reserve),
                            "Packed Qty": res_qty if known(pack) else None, "Packed On": known(pack),
                            "Batch": batch if known(pack) else None, "Batch Expiry": bexp if known(pack) else None,
                            "Dispatched Qty": res_qty if known(dispatch) else None, "Dispatch Date": known(dispatch)})
                if known(dispatch):
                    any_dispatched = True
                if outcome == "fully_rejected":
                    if known(delivered):
                        rej.append({"PO Number": po_id, "SKU": sku, "Rejected On": appt, "Rejected Qty": res_qty,
                                    "Rejection Code": rng.choice(["SLOT_MISSED", "SHELF_LIFE", "QTY_MISMATCH"])})
                    continue
                if not known(grn_day):
                    continue
                grn_seq += 1
                rejected = 0
                if outcome == "part_rejected":
                    rejected = max(1, int(res_qty * rng.choice([0.05, 0.1, 0.2, 0.25])))
                accepted = res_qty - rejected
                grn.append({"GRN Number": f"SYN-GRN-{grn_seq}", "PO Number": po_id, "SKU": sku, "GRN Date": grn_day,
                            "Accepted Qty": accepted, "Accepted Value": accepted * price,
                            "Rejected Qty": rejected or None,
                            "Rejection Code": rng.choice(["DAMAGED", "NEAR_EXPIRY", "LABEL_ERROR"]) if rejected else None})
                if outcome in ("part_rejected", "short_supplied") and rng.random() < 0.85:
                    text = rng.choice(REMARKS[outcome]).format(n=rejected or qty - res_qty, d=res_qty, o=qty)
                    rmk.append({"PO Number": po_id, "Remark Date": grn_day, "Source": "Synthetic delivery note", "Remark": f"{sku}: {text}"})

            if po_level == "cancelled":
                hdr_status = "Cancelled"
            else:
                hdr_status = "Open"
                for b_on, a_d in bookings:
                    if known(b_on):
                        apt.append({"PO Number": po_id, "Appointment Date": a_d, "Slot": rng.choice(SLOTS), "Booked On": b_on})
                if len(bookings) > 1 and known(bookings[1][0]):
                    rmk.append({"PO Number": po_id, "Remark Date": bookings[1][0], "Source": "Synthetic buyer portal note",
                                "Remark": rng.choice(REMARKS["reschedule"])})
                if any_dispatched:
                    shp_seq += 1
                    shp.append({"Shipment ID": f"SYN-SHP-{shp_seq}", "PO Number": po_id, "Transporter": rng.choice(TRANSPORTERS),
                                "Dispatched At": at(dispatch, rng.choice([18, 20, 22])), "ETA": at(appt, 9),
                                "Delivered At": known(delivered)})
            if po_level in ("fully_rejected", "never_dispatched", "cancelled"):
                when = cancelled_on or (appt if po_level == "fully_rejected" else expiry)
                if known(when) and (po_level != "fully_rejected" or known(delivered)):
                    rmk.append({"PO Number": po_id, "Remark Date": when, "Source": "Synthetic ops note",
                                "Remark": rng.choice(REMARKS[po_level])})

            hdr.append({"PO Number": po_id, "Buyer": buyer, "Channel": channel, "Buyer Warehouse": dc,
                        "Source Warehouse": wh, "PO Date": po_day, "Requested Delivery Date": req,
                        "PO Expiry Date": expiry, "PO Total Value": po_total, "PO Status": hdr_status,
                        "Cancelled On": known(cancelled_on)})

    sheets = {
        "PO Header": pd.DataFrame(hdr), "PO Lines": pd.DataFrame(lines), "Fulfilment": pd.DataFrame(ful),
        "Shipments": pd.DataFrame(shp), "Appointments": pd.DataFrame(apt), "GRN": pd.DataFrame(grn),
        "Rejections": pd.DataFrame(rej), "Remarks": pd.DataFrame(rmk),
    }
    if not clean:
        # Deliberate, harmless data-quality issues so the Data Quality view has
        # something to show. None of them changes any rupee figure.
        h = sheets["PO Header"]
        h.loc[3, "PO Total Value"] = int(h.loc[3, "PO Total Value"]) + 500     # header total != line sum
        h["Internal Ref"] = ""                                                   # unmapped column
        h.loc[11, "Requested Delivery Date"] = None                              # missing date
    sheets["_SYNTHETIC"] = pd.DataFrame([
        {"key": "synthetic", "value": "true"},
        {"key": "notice", "value": "SYNTHETIC DEMO DATA. Not SuperYou data. Generated by scripts/generate_synthetic.py."},
        {"key": "as_of", "value": AS_OF.isoformat()},
        {"key": "seed", "value": str(seed)},
    ])
    return sheets


def write(sheets: dict[str, pd.DataFrame], out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--clean", action="store_true", help="no deliberate data-quality issues")
    a = ap.parse_args()
    path = write(generate(a.seed, a.clean), a.out)
    print(f"Synthetic workbook written: {path}")


if __name__ == "__main__":
    main()
