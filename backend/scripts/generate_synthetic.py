"""Generate a clearly labelled SYNTHETIC order workbook.

Nothing here is SuperYou data. Buyers, warehouses, SKUs, prices and remarks
are invented placeholders, named "Synthetic ..." so they cannot be mistaken
for real records. The workbook carries a _SYNTHETIC marker sheet, which the
loader uses to show the "Synthetic demo data" badge.

Usage:  python scripts/generate_synthetic.py [--out PATH] [--seed N] [--clean] [--hard-remarks]

Also writes <workbook>_gold.csv with the true owner and reason of every loss
component. Only scripts/accuracy.py (and the accuracy endpoint) read it; the
app never loads it into its tables. Default remarks are templated and echo
their cause, so they are too easy; --hard-remarks makes them realistic.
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
MANUFACTURERS = ["Synthetic CM 1", "Synthetic CM 2"]
SLOTS = ["06:00-09:00", "09:00-12:00", "12:00-15:00", "15:00-18:00"]
SKUS = [(f"SYN-SKU-{i:02d}", name, price) for i, (name, price) in enumerate([
    ("Protein wafer A, single", 45), ("Protein wafer A, 6 pack", 250), ("Protein wafer B, single", 60),
    ("Protein wafer B, 6 pack", 330), ("Mini wafer, pouch", 30), ("Mini wafer, box", 160),
    ("Multigrain chips, salted", 35), ("Multigrain chips, masala", 35), ("Multigrain chips, party pack", 95),
    ("Protein puffs, pouch", 40), ("Protein puffs, box", 210), ("Protein powder, 500 g", 900),
    ("Protein powder, 1 kg", 1650), ("Creatine, 250 g", 700), ("Variety box", 480),
], start=1)]

# Outcome mix for a PO line once its timeline has fully played out.
OUTCOMES = [("full", 0.86), ("part_rejected", 0.07), ("short_supplied", 0.07)]
# (line-level mix; whole-PO failures are drawn separately below)

RESCHEDULE_REMARKS = ["Slot moved by buyer DC", "Vehicle delay, appointment re-booked", "DC capacity full, new slot"]

# Ground truth per failure scenario: (owner, reason). Synthetic assumptions,
# not SuperYou facts.
WH_SHORT = ("SuperYou warehouse", "short stock or under-supply")
CM_SHORT = ("contract manufacturer", "short stock or under-supply")
TRUTH_BY_CODE = {
    "DAMAGED": ("transporter", "damage"),
    "NEAR_EXPIRY": ("buyer warehouse", "expiry or shelf life"),
    "LABEL_ERROR": ("SuperYou warehouse", "label barcode or document error"),
    "SLOT_MISSED": ("transporter", "missed or changed appointment"),
    "SHELF_LIFE": ("SuperYou warehouse", "expiry or shelf life"),   # synthetic fully rejected lots are short-dated
    "QTY_MISMATCH": ("PO or data error", "quantity mismatch"),
}
CANCELLED = ("buyer or platform team", "PO cancelled or expired")
DC_NO_SLOT = ("buyer warehouse", "missed or changed appointment")

# Default remarks: templated and echo the cause (too easy for a fair test).
EASY = {
    "DAMAGED": ["{n} cases damaged in transit, rejected at dock", "dmg {n} cs, GRN on balance"],
    "NEAR_EXPIRY": ["Expiry below buyer norm on {n} units, rejected"],
    "LABEL_ERROR": ["{n} units label/barcode mismatch, sent back"],
    "SLOT_MISSED": ["Truck reached after slot, unloading refused", "Appointment missed, vehicle bounced"],
    "SHELF_LIFE": ["Shelf life < 60 days, full lot rejected"],
    "QTY_MISMATCH": ["PO qty mismatch with invoice, full rejection"],
    "WH_SHORT": ["Short qty from WH, only {d} of {o} available", "Stock not available, part dispatch", "maal kam tha WH mein, {d} bheja"],
    "CM_SHORT": ["CM batch delayed, only {d} of {o} available", "Contract manufacturer supply short this week"],
    "never_WH": ["No stock for PO before expiry"],
    "never_DC": ["Appointment not given by buyer DC, PO lapsed"],
    "cancelled": ["PO cancelled by buyer", "Buyer cancelled, duplicate PO"],
}
# --hard-remarks: paraphrases, typos and Hinglish.
HARD = {
    "DAMAGED": ["{n} cs crushd, outer carton wet", "few boxes phata hua mila", "cartons torn, {n} returned"],
    "DAMAGED_DC": ["dmg at DC during unloading by buyer staff", "forklift at DC broke {n} cs"],
    "NEAR_EXPIRY": ["DC says SL low on {n} units", "returned {n}, near exp as per DC", "purana maal bol ke {n} wapas"],
    "LABEL_ERROR": ["EAN not scanning on {n}", "MRP sticker galat on {n} pcs", "barcde issue, {n} sent back"],
    "SLOT_MISSED": ["gaadi late pahunchi, DC ne mana kar diya", "truck stuck on highway, slot gone", "reached 2 hrs late, not unloaded"],
    "SHELF_LIFE": ["DC rejected whole lot, SL norms", "lot returned, mfg date too old", "full lot wapas - shelf life"],
    "QTY_MISMATCH": ["invoice and PO not matching, lot refused", "qty diff in docs, DC refused"],
    "WH_SHORT": ["only {d} picked, rest not in bin", "WH had {d}, short shipped", "inventory showed stock but bin khali"],
    "CM_SHORT": ["batch not ready at co-packer", "factory production delayed, short", "awaiting CM supply"],
    "never_WH": ["no inventory, PO lapsed", "stock nahi aaya time pe"],
    "never_DC": ["DC never gave a slot, PO expired", "slot nahi mila, PO lapse"],
    "cancelled": ["buyer ne PO cancel kiya", "PO withdrawn by platform"],
}
NO_INFO = ["pls check", "as discussed on call", "see mail", "noted", "follow up with team", "ok"]
MISLEADING = {  # remark points at a cause that is NOT the true one
    "short": ["transporter delay hua", "label issue maybe?"],
    "refused": ["not damaged, but returned", "WH short shipped?"],
    "lot": ["stock was short at WH", "cancelled maybe"],
}
SECOND_CAUSE = [" and label wrong on rest", " + some cs damaged", ", also slot was late"]

# Coverage set: single-line synthetic POs that guarantee at least
# COVERAGE_PER_SCENARIO labelled examples of every owner and reason, with
# English, Devanagari Hindi, Hinglish, shorthand and no-information remarks.
# (scenario, kind, code, (owner, reason), remark variants). "" = no remark.
COVERAGE_PER_SCENARIO = 8
COVERAGE = [
    ("cm_short", "not_supplied", None, CM_SHORT,
     ["CM batch delayed, only {d} of {o}", "co-packer ne maal nahi bheja time pe", "factory production delayed, short", "awaiting CM supply",
      "कारखाने से माल देर से आया", "cm supply pending", "batch not ready at co-packer", "pls check"]),
    ("wh_short", "not_supplied", None, WH_SHORT,
     ["only {d} picked, rest not in bin", "माल कम था गोदाम में", "WH had {d}, short shipped", "bin khali tha", "stock nahi tha WH mein",
      "short qty frm wh", "", "noted"]),
    ("transport_damage", "refused", "DAMAGED", ("transporter", "damage"),
     ["{n} cs crushd in transit", "रास्ते में डिब्बे टूट गए", "cartons phate hue mile", "dmg {n} cs", "outer carton wet, {n} returned",
      "transit dmg", "see mail", ""]),
    ("transport_slot", "refused", "SLOT_MISSED", ("transporter", "missed or changed appointment"),
     ["truck reached after slot, unloading refused", "गाड़ी देर से पहुंची, स्लॉट छूट गया", "gaadi late, slot gone", "vehicle bounced, appt missed",
      "reached 2 hrs late", "slot missed", "follow up with team", ""]),
    ("dc_no_slot", "cancelled_expired", "expired", ("buyer warehouse", "missed or changed appointment"),
     ["appointment not given by buyer DC, PO lapsed", "DC ne slot nahi diya", "डीसी ने अपॉइंटमेंट नहीं दिया", "no appointment from DC, po expired",
      "slot nahi mila, PO lapse", "DC never gave a slot", "as discussed on call", ""]),
    ("near_expiry", "refused", "NEAR_EXPIRY", ("buyer warehouse", "expiry or shelf life"),
     ["near exp as per DC, {n} returned", "DC says SL low on {n}", "एक्सपायरी कम बोल के वापस किया", "purana maal bol ke wapas",
      "expiry below buyer norm", "short dated per DC", "ok", ""]),
    ("short_dated", "refused", "SHELF_LIFE", ("SuperYou warehouse", "expiry or shelf life"),
     ["full lot rejected, shelf life low", "lot returned, mfg date too old", "शेल्फ लाइफ कम, पूरा लॉट वापस", "SL norms fail, lot wapas",
      "shelf life < 60 days", "old batch sent", "pls check", ""]),
    ("label", "refused", "LABEL_ERROR", ("SuperYou warehouse", "label barcode or document error"),
     ["EAN not scanning on {n}", "MRP sticker galat on {n} pcs", "बारकोड गलत था", "barcde issue, {n} sent back", "label mismatch",
      "wrong label on cs", "noted", ""]),
    ("qty_mismatch", "refused", "QTY_MISMATCH", ("PO or data error", "quantity mismatch"),
     ["invoice and PO not matching, lot refused", "qty mismatch with invoice", "PO aur invoice ka qty alag", "चालान और पीओ की मात्रा अलग",
      "qty diff in docs, DC refused", "po mismatch", "see mail", ""]),
    ("dc_damage", "refused", "DAMAGED", ("buyer warehouse", "damage"),
     ["dmg at DC during unloading by buyer staff", "forklift at DC broke {n} cs", "DC staff ne unloading me toda", "डीसी में उतारते समय टूटा",
      "damaged at buyer dock while unloading", "dc side dmg", "as discussed on call", ""]),
    ("cancelled", "cancelled_expired", "cancelled", CANCELLED,
     ["PO cancelled by buyer", "buyer ne PO cancel kiya", "पीओ रद्द कर दिया गया", "PO withdrawn by platform", "duplicate PO, cancelled",
      "cancel by platform", "noted", ""]),
    ("no_info", "refused", None, ("unknown", "unknown"),
     ["pls check", "as discussed on call", "see mail", "noted", "follow up with team", "ok", "", "जांच करें"]),
]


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


def generate(seed: int = 7, clean: bool = False, hard_remarks: bool = False, coverage: bool = True) -> dict[str, pd.DataFrame]:
    return generate_with_gold(seed, clean, hard_remarks, coverage)[0]


def generate_with_gold(seed: int = 7, clean: bool = False, hard_remarks: bool = False, coverage: bool = True) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Returns (workbook sheets, gold labels). Gold labels are the true owner
    and reason of every loss component; they go to a SEPARATE CSV."""
    rng = random.Random(seed)
    rr = random.Random(seed + 1000)   # remark text and truth choices: separate stream keeps the order data stable
    ri = random.Random(seed + 3000)   # manufacturer -> warehouse leg: separate stream as well
    hdr, lines, ful, shp, apt, grn, rej, rmk, gold, inb = ([] for _ in range(10))

    def inbound(po_id, sku, wh, qty, need_by, stuck=False):
        """Replenishment from the contract manufacturer for this line.
        [ASSUMPTION: confirm the manufacturer leg with SuperYou]"""
        sent = need_by - timedelta(days=ri.randint(2, 4))
        expected = sent + timedelta(days=2)
        received = None if stuck else expected + timedelta(days=ri.choice([0, 0, 0, 1]))
        inb.append({"PO Number": po_id, "SKU": sku, "Manufacturer": ri.choice(MANUFACTURERS),
                    "Manufacturer Dispatch Date": known(sent), "Expected Receipt Date": expected,
                    "Received At Warehouse": known(received) if received else None, "Inbound Qty": qty, "Receiving Warehouse": wh})
    po_seq, grn_seq, shp_seq = 4500100, 880000, 61000

    def say(key: str, fmt: dict, misleading: str) -> str:
        if not hard_remarks:
            return rr.choice(EASY[key]).format(**fmt)
        r = rr.random()
        if r < 0.15:
            return rr.choice(NO_INFO)
        if r < 0.22:
            return rr.choice(MISLEADING[misleading])
        text = rr.choice(HARD.get(key) or EASY[key]).format(**fmt)
        if r < 0.32:
            text += rr.choice(SECOND_CAUSE)
        return text

    def truth(po_id, sku, kind, owner_reason, scenario):
        gold.append({"component_id": f"{po_id}|{sku}#{kind}", "po_line_id": f"{po_id}|{sku}", "kind": kind,
                     "owner": owner_reason[0], "reason": owner_reason[1], "scenario": scenario})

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
            lot_code = rng.choice(["SLOT_MISSED", "SHELF_LIFE", "QTY_MISMATCH"]) if po_level == "fully_rejected" else None
            never_key = rr.choice(["never_WH", "never_DC"]) if po_level == "never_dispatched" else None

            any_dispatched = False
            for sku, name, price, qty, value in line_rows:
                outcome = po_level or pick(rng, OUTCOMES)
                if outcome == "cancelled":
                    truth(po_id, sku, "cancelled_expired", CANCELLED, "cancelled")
                    continue
                if outcome == "never_dispatched":
                    truth(po_id, sku, "cancelled_expired", WH_SHORT if never_key == "never_WH" else DC_NO_SLOT, "never_dispatched")
                    if never_key == "never_WH" and ri.random() < 0.6:
                        inbound(po_id, sku, wh, qty, po_day + timedelta(days=2), stuck=True)
                    ful.append({"PO Number": po_id, "SKU": sku, "Source Warehouse": wh, "Reserved Qty": None,
                                "Reserved On": None, "Packed Qty": None, "Packed On": None, "Batch": None,
                                "Batch Expiry": None, "Dispatched Qty": None, "Dispatch Date": None})
                    continue
                res_qty = qty if outcome != "short_supplied" else int(qty * rng.choice([0.5, 0.6, 0.75, 0.8]))
                if ri.random() < 0.35:
                    inbound(po_id, sku, wh, res_qty, reserve)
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
                                    "Rejection Code": lot_code})
                    truth(po_id, sku, "refused", TRUTH_BY_CODE[lot_code], "fully_rejected")
                    continue
                if outcome == "short_supplied":
                    short_key = "CM_SHORT" if rr.random() < 0.3 else "WH_SHORT"
                    truth(po_id, sku, "not_supplied", CM_SHORT if short_key == "CM_SHORT" else WH_SHORT, "short_supplied")
                if not known(grn_day):
                    continue
                grn_seq += 1
                rejected = 0
                if outcome == "part_rejected":
                    rejected = max(1, int(res_qty * rng.choice([0.05, 0.1, 0.2, 0.25])))
                accepted = res_qty - rejected
                code = rng.choice(["DAMAGED", "NEAR_EXPIRY", "LABEL_ERROR"]) if rejected else None
                grn.append({"GRN Number": f"SYN-GRN-{grn_seq}", "PO Number": po_id, "SKU": sku, "GRN Date": grn_day,
                            "Accepted Qty": accepted, "Accepted Value": accepted * price,
                            "Rejected Qty": rejected or None, "Rejection Code": code})
                key, misleading = None, None
                if outcome == "part_rejected":
                    key, tr = code, TRUTH_BY_CODE[code]
                    if code == "DAMAGED" and hard_remarks and rr.random() < 0.25:
                        key, tr = "DAMAGED_DC", ("buyer warehouse", "damage")  # damaged at the buyer's DC, not in transit
                    truth(po_id, sku, "refused", tr, "part_rejected")
                    misleading = "refused"
                elif outcome == "short_supplied":
                    key, misleading = short_key, "short"
                if key and rng.random() < 0.85:
                    text = say(key, {"n": rejected or qty - res_qty, "d": res_qty, "o": qty}, misleading)
                    prefix = "" if (hard_remarks and rr.random() < 0.2) else f"{sku}: "
                    rmk.append({"PO Number": po_id, "Remark Date": grn_day, "Source": "Synthetic delivery note", "Remark": prefix + text})

            if po_level == "cancelled":
                hdr_status = "Cancelled"
            else:
                hdr_status = "Open"
                for b_on, a_d in bookings:
                    if known(b_on):
                        apt.append({"PO Number": po_id, "Appointment Date": a_d, "Slot": rng.choice(SLOTS), "Booked On": b_on})
                if len(bookings) > 1 and known(bookings[1][0]):
                    rmk.append({"PO Number": po_id, "Remark Date": bookings[1][0], "Source": "Synthetic buyer portal note",
                                "Remark": rng.choice(RESCHEDULE_REMARKS)})
                if any_dispatched:
                    shp_seq += 1
                    shp.append({"Shipment ID": f"SYN-SHP-{shp_seq}", "PO Number": po_id, "Transporter": rng.choice(TRANSPORTERS),
                                "Dispatched At": at(dispatch, rng.choice([18, 20, 22])), "ETA": at(appt, 9),
                                "Delivered At": known(delivered)})
            if po_level in ("fully_rejected", "never_dispatched", "cancelled"):
                when = cancelled_on or (appt if po_level == "fully_rejected" else expiry)
                if known(when) and (po_level != "fully_rejected" or known(delivered)):
                    key = {"fully_rejected": lot_code, "never_dispatched": never_key, "cancelled": "cancelled"}[po_level]
                    rmk.append({"PO Number": po_id, "Remark Date": when, "Source": "Synthetic ops note",
                                "Remark": say(key, {"n": "", "d": "", "o": ""}, "lot")})

            hdr.append({"PO Number": po_id, "Buyer": buyer, "Channel": channel, "Buyer Warehouse": dc,
                        "Source Warehouse": wh, "PO Date": po_day, "Requested Delivery Date": req,
                        "PO Expiry Date": expiry, "PO Total Value": po_total, "PO Status": hdr_status,
                        "Cancelled On": known(cancelled_on)})

    if coverage:
        add_coverage_set(random.Random(seed + 2000), hdr, lines, ful, shp, apt, grn, rej, rmk, gold)

    sheets = {
        "PO Header": pd.DataFrame(hdr), "PO Lines": pd.DataFrame(lines), "Fulfilment": pd.DataFrame(ful),
        "Shipments": pd.DataFrame(shp), "Appointments": pd.DataFrame(apt), "GRN": pd.DataFrame(grn),
        "Rejections": pd.DataFrame(rej), "Remarks": pd.DataFrame(rmk), "Inbound": pd.DataFrame(inb),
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
        {"key": "remarks_mode", "value": "hard" if hard_remarks else "templated"},
    ])
    gold_df = pd.DataFrame(gold, columns=["component_id", "po_line_id", "kind", "owner", "reason", "scenario"])
    return sheets, gold_df


def add_coverage_set(rng: random.Random, hdr, lines, ful, shp, apt, grn, rej, rmk, gold) -> None:
    """Append the labelled coverage POs (one line each, all closed before AS_OF)."""
    po_seq, grn_seq, shp_seq = 4600000, 990000, 71000
    for s_i, (scenario, kind, code, truth_or, variants) in enumerate(COVERAGE):
        for k in range(COVERAGE_PER_SCENARIO):
            po_seq += 1
            po_id = f"SYN-PO-{po_seq}"
            po_day = FIRST_MONDAY + timedelta(days=(s_i * 3 + k * 2) % 15)   # early enough to close by AS_OF
            channel = rng.choice(list(CHANNELS))
            buyer, wh, dc = rng.choice(CHANNELS[channel]), rng.choice(WAREHOUSES), rng.choice(BUYER_DCS)
            sku, name, price = rng.choice(SKUS)
            qty = rng.choice([48, 96, 120, 240]) if price < 500 else rng.choice([12, 24, 36])
            req, expiry = po_day + timedelta(days=4), po_day + timedelta(days=10)
            dispatch, appt = po_day + timedelta(days=1), po_day + timedelta(days=4)
            sent = qty
            if kind == "not_supplied":
                sent = int(qty * rng.choice([0.5, 0.75]))
            cancelled = code == "cancelled"
            never = code in ("cancelled", "expired")
            lines.append({"PO Number": po_id, "SKU": sku, "SKU Description": name, "Ordered Qty": qty, "Unit Price": price, "Line Value": qty * price})
            hdr.append({"PO Number": po_id, "Buyer": buyer, "Channel": channel, "Buyer Warehouse": dc, "Source Warehouse": wh,
                        "PO Date": po_day, "Requested Delivery Date": req, "PO Expiry Date": expiry, "PO Total Value": qty * price,
                        "PO Status": "Cancelled" if cancelled else "Open", "Cancelled On": po_day + timedelta(days=1) if cancelled else None})
            gold.append({"component_id": f"{po_id}|{sku}#{kind}", "po_line_id": f"{po_id}|{sku}", "kind": kind,
                         "owner": truth_or[0], "reason": truth_or[1], "scenario": f"coverage:{scenario}"})
            text = variants[k % len(variants)]
            n = max(1, qty // 4)
            if text:
                rmk.append({"PO Number": po_id, "Remark Date": appt, "Source": "Synthetic coverage note",
                            "Remark": f"{sku}: " + text.format(n=n, d=sent, o=qty)})
            if never:
                ful.append({"PO Number": po_id, "SKU": sku, "Source Warehouse": wh, "Reserved Qty": None, "Reserved On": None,
                            "Packed Qty": None, "Packed On": None, "Batch": None, "Batch Expiry": None, "Dispatched Qty": None, "Dispatch Date": None})
                if not cancelled:
                    apt.append({"PO Number": po_id, "Appointment Date": appt, "Slot": rng.choice(SLOTS), "Booked On": po_day + timedelta(days=1)})
                continue
            bexp = po_day + timedelta(days=rng.randint(30, 50) if scenario == "short_dated" else rng.randint(90, 200))
            ful.append({"PO Number": po_id, "SKU": sku, "Source Warehouse": wh, "Reserved Qty": sent, "Reserved On": po_day,
                        "Packed Qty": sent, "Packed On": po_day, "Batch": f"SYN-C{po_seq}", "Batch Expiry": bexp,
                        "Dispatched Qty": sent, "Dispatch Date": dispatch})
            apt.append({"PO Number": po_id, "Appointment Date": appt, "Slot": rng.choice(SLOTS), "Booked On": po_day + timedelta(days=1)})
            shp_seq += 1
            shp.append({"Shipment ID": f"SYN-SHP-{shp_seq}", "PO Number": po_id, "Transporter": rng.choice(TRANSPORTERS),
                        "Dispatched At": at(dispatch, 20), "ETA": at(appt, 9), "Delivered At": at(appt, 10)})
            if code in ("SLOT_MISSED", "SHELF_LIFE", "QTY_MISMATCH"):          # whole lot refused: no GRN
                rej.append({"PO Number": po_id, "SKU": sku, "Rejected On": appt, "Rejected Qty": sent, "Rejection Code": code})
                continue
            rejected = n if kind == "refused" else 0
            grn_seq += 1
            grn.append({"GRN Number": f"SYN-GRN-{grn_seq}", "PO Number": po_id, "SKU": sku, "GRN Date": appt + timedelta(days=1),
                        "Accepted Qty": sent - rejected, "Accepted Value": (sent - rejected) * price,
                        "Rejected Qty": rejected or None, "Rejection Code": code if rejected else None})


def gold_path(workbook: Path) -> Path:
    return workbook.with_name(workbook.stem + "_gold.csv")


def write(sheets: dict[str, pd.DataFrame], out: Path, gold: pd.DataFrame | None = None) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name, index=False)
    if gold is not None:
        gold.to_csv(gold_path(out), index=False)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--clean", action="store_true", help="no deliberate data-quality issues")
    ap.add_argument("--hard-remarks", action="store_true",
                    help="realistic remarks: paraphrases, typos, Hinglish, two causes, no information, misleading")
    a = ap.parse_args()
    sheets, gold = generate_with_gold(a.seed, a.clean, a.hard_remarks)
    path = write(sheets, a.out, gold)
    print(f"Synthetic workbook written: {path}\nGold labels (read only by scripts/accuracy.py): {gold_path(path)}")


if __name__ == "__main__":
    main()
