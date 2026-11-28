"""Messy-data stress test: a SYNTHETIC flat, single-sheet workbook.

One row per PO line (header fields repeated on every row, one extra row per
additional GRN), with planted problems that the validator must report:
duplicate PO lines, bad and missing dates, text in numeric columns, a
negative quantity, several GRNs for one line, a PO refused with no GRN, a
header that disagrees across its rows, an unmapped column, and mixed
English/Hindi remarks. Load it with config/mapping_flat.yaml:

    python scripts/load.py --messy

Nothing here is SuperYou data.
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import pandas as pd

BACKEND = Path(__file__).resolve().parent.parent
DEFAULT_OUT = BACKEND.parent / "data" / "synthetic" / "messy_flat.xlsx"
AS_OF = date(2026, 11, 27)

COLS = ["PO No", "PO Dt", "Buyer Name", "Platform", "Ship From WH", "Deliver To DC", "Need By", "Valid Till", "PO State",
        "Cancelled Dt", "Item Code", "Item Name", "Qty Ordered", "Rate", "Reserved", "Reserved Dt", "Dispatched", "Dispatch Dt",
        "Appt Dt", "Delivered On", "GRN No", "GRN Dt", "GRN Qty", "GRN Amt", "Rejected Qty", "Reject Reason", "Remarks",
        "Exported By"]                                                     # "Exported By" is deliberately unmapped
D = lambda m, d: date(2026, m, d)  # noqa: E731


def header(po, po_dt, buyer="Synthetic QC Buyer 1", platform="Quick commerce A (synthetic)", wh="Synthetic WH North",
           dc="Synthetic Buyer DC 1", need=None, valid=None, state="Open", cancelled=None):
    return {"PO No": po, "PO Dt": po_dt, "Buyer Name": buyer, "Platform": platform, "Ship From WH": wh, "Deliver To DC": dc,
            "Need By": need, "Valid Till": valid, "PO State": state, "Cancelled Dt": cancelled, "Exported By": "synthetic export"}


def line(h, sku, name, qty, rate, reserved=None, res_dt=None, dispatched=None, disp_dt=None, appt=None, delivered=None,
         grn_no=None, grn_dt=None, grn_qty=None, grn_amt=None, rej_qty=None, rej_reason=None, remark=None):
    return {**h, "Item Code": sku, "Item Name": name, "Qty Ordered": qty, "Rate": rate, "Reserved": reserved, "Reserved Dt": res_dt,
            "Dispatched": dispatched, "Dispatch Dt": disp_dt, "Appt Dt": appt, "Delivered On": delivered, "GRN No": grn_no,
            "GRN Dt": grn_dt, "GRN Qty": grn_qty, "GRN Amt": grn_amt, "Rejected Qty": rej_qty, "Reject Reason": rej_reason,
            "Remarks": remark}


def rows() -> list[dict]:
    r = []
    # M01 clean: two lines, both fully accepted
    h = header("SYN-MX-001", D(11, 2), need=D(11, 6), valid=D(11, 12))
    r += [line(h, "SYN-SKU-01", "Protein wafer A, single", 120, 45, 120, D(11, 3), 120, D(11, 4), D(11, 6), D(11, 6), "MG-1", D(11, 7), 120, 5400),
          line(h, "SYN-SKU-07", "Multigrain chips, salted", 96, 35, 96, D(11, 3), 96, D(11, 4), D(11, 6), D(11, 6), "MG-2", D(11, 7), 96, 3360)]
    # M02 several GRNs for one line (repeated line rows, different GRN No); 60 + 40 = all 100 accepted
    h = header("SYN-MX-002", D(11, 3), need=D(11, 7), valid=D(11, 13), dc="Synthetic Buyer DC 2")
    r += [line(h, "SYN-SKU-03", "Protein wafer B, single", 100, 60, 100, D(11, 4), 100, D(11, 5), D(11, 7), D(11, 7), "MG-3", D(11, 8), 60, 3600,
               remark="SYN-SKU-03: पहली खेप में 60, बाकी अगले दिन"),
          line(h, "SYN-SKU-03", "Protein wafer B, single", 100, 60, 100, D(11, 4), 100, D(11, 5), D(11, 7), D(11, 7), "MG-4", D(11, 10), 40, 2400,
               remark="SYN-SKU-03: पहली खेप में 60, बाकी अगले दिन")]
    # M03 one partial GRN, still inside validity at the as-of date: lost under first_grn, pending under all_grns_within_validity
    h = header("SYN-MX-003", D(11, 20), need=D(11, 24), valid=D(11, 30), platform="Marketplace (synthetic)", buyer="Synthetic Marketplace Buyer 1")
    r += [line(h, "SYN-SKU-12", "Protein powder, 500 g", 40, 900, 40, D(11, 21), 40, D(11, 22), D(11, 24), D(11, 24), "MG-5", D(11, 25), 24, 21600,
               remark="SYN-SKU-12: 24 accepted, rest GRN pending as per DC")]
    # M04 duplicate PO line with conflicting quantity (second is excluded and reported)
    h = header("SYN-MX-004", D(11, 4), need=D(11, 8), valid=D(11, 14))
    r += [line(h, "SYN-SKU-05", "Mini wafer, pouch", 50, 30, 50, D(11, 5), 50, D(11, 6), D(11, 8), D(11, 8), "MG-6", D(11, 9), 50, 1500),
          line(h, "SYN-SKU-05", "Mini wafer, pouch", 60, 30, 60, D(11, 5), 60, D(11, 6), D(11, 8), D(11, 8), None, None, None, None)]
    # M05 bad dates: impossible PO date and "tbd" need-by (same on every row of the PO)
    h = header("SYN-MX-005", "31/02/2026", need="tbd", valid=D(11, 16))
    r += [line(h, "SYN-SKU-09", "Multigrain chips, party pack", 72, 95, 72, D(11, 6), 72, D(11, 7), D(11, 9), D(11, 9), "MG-7", D(11, 10), 72, 6840,
               remark="2 cs dmg, baaki ok")]
    # M06 missing PO date
    h = header("SYN-MX-006", None, need=D(11, 10), valid=D(11, 17))
    r += [line(h, "SYN-SKU-10", "Protein puffs, pouch", 48, 40, 48, D(11, 7), 48, D(11, 8), D(11, 10), D(11, 10), "MG-8", D(11, 11), 48, 1920)]
    # M07 text in numeric columns: "12 cs" ordered, "abc" rate, "ten" GRN qty; a negative reserved quantity
    h = header("SYN-MX-007", D(11, 9), need=D(11, 13), valid=D(11, 19), wh="Synthetic WH South")
    r += [line(h, "SYN-SKU-02", "Protein wafer A, 6 pack", "12 cs", 250, remark="qty column me cs likha hai"),
          line(h, "SYN-SKU-04", "Protein wafer B, 6 pack", 24, "abc"),
          line(h, "SYN-SKU-06", "Mini wafer, box", 36, 160, 36, D(11, 10), 36, D(11, 11), D(11, 13), D(11, 13), "MG-9", D(11, 14), "ten", 5760),
          line(h, "SYN-SKU-08", "Multigrain chips, masala", 48, 35, -5, D(11, 10), 48, D(11, 11), D(11, 13), D(11, 13), "MG-10", D(11, 14), 48, 1680)]
    # M08 refused at unloading with no GRN (rejection row carries no GRN No)
    h = header("SYN-MX-008", D(11, 10), need=D(11, 14), valid=D(11, 20), dc="Synthetic Buyer DC 3")
    r += [line(h, "SYN-SKU-11", "Protein puffs, box", 60, 210, 60, D(11, 11), 60, D(11, 12), D(11, 14), D(11, 14), None, None, None, None,
               60, "SLOT_MISSED", remark="slot miss ho gaya, गाड़ी लौट गई")]
    # M09 cancelled PO
    h = header("SYN-MX-009", D(11, 11), need=D(11, 15), valid=D(11, 21), state="Cancelled", cancelled=D(11, 12))
    r += [line(h, "SYN-SKU-13", "Protein powder, 1 kg", 12, 1650, remark="PO cancelled by buyer")]
    # M10 never dispatched, validity passed
    h = header("SYN-MX-010", D(11, 5), need=D(11, 9), valid=D(11, 15), wh="Synthetic WH East")
    r += [line(h, "SYN-SKU-14", "Creatine, 250 g", 24, 700, remark="माल कम आया, stock nahi tha")]
    # M11 header disagrees across rows (buyer name differs on the second line)
    h1 = header("SYN-MX-011", D(11, 12), need=D(11, 16), valid=D(11, 22))
    h2 = header("SYN-MX-011", D(11, 12), need=D(11, 16), valid=D(11, 22), buyer="Synthetic QC Buyer 2")
    r += [line(h1, "SYN-SKU-15", "Variety box", 10, 480, 10, D(11, 13), 10, D(11, 14), D(11, 16), D(11, 16), "MG-11", D(11, 17), 10, 4800),
          line(h2, "SYN-SKU-01", "Protein wafer A, single", 24, 45, 24, D(11, 13), 24, D(11, 14), D(11, 16), D(11, 16), "MG-12", D(11, 17), 22, 990,
               2, "DAMAGED", remark="invoice mismatch? 2 pcs dmg")]
    return r


def build() -> dict[str, pd.DataFrame]:
    return {
        "Orders Export": pd.DataFrame(rows(), columns=COLS),
        "_SYNTHETIC": pd.DataFrame([
            {"key": "synthetic", "value": "true"},
            {"key": "notice", "value": "SYNTHETIC MESSY STRESS-TEST DATA. Not SuperYou data. Generated by scripts/generate_messy.py."},
            {"key": "as_of", "value": AS_OF.isoformat()},
            {"key": "remarks_mode", "value": "messy flat stress test"},
        ]),
    }


def write(out: Path = DEFAULT_OUT) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(out, engine="openpyxl") as xw:
        for name, df in build().items():
            df.to_excel(xw, sheet_name=name, index=False)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    print(f"Messy synthetic workbook written: {write(ap.parse_args().out)}")


if __name__ == "__main__":
    main()
