"""Independent reconciliation of the weekly bridge.

Recomputes Raised / Accepted / Pending / Lost from the RAW workbook rows with
plain pandas (it does not import the status engine, ingest or ledger code),
then compares with what the app serves, for every week basis, by week,
channel and warehouse, and per PO line. Any difference, even one paisa,
fails (exit code 1). Tolerance is zero, stricter than the one-rupee bar.

    python scripts/reconcile.py                 # uses the loaded dataset
    python scripts/reconcile.py --workbook X.xlsx --as-of 2026-11-27
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
import yaml

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

MEASURES = ["raised", "accepted", "pending", "lost"]


def _blank(s: pd.Series) -> pd.Series:
    return s.isna() | s.astype("string").str.strip().eq("").fillna(True)


def _sheet(xl: dict, mapping: dict, table: str) -> pd.DataFrame:
    """Rows of one table, applying the mapping's declared row-membership rules
    for flat layouts (only_if_source_blank, skip_if_blank). Identical repeats
    need no handling here: every dedupe below keeps the first row."""
    spec = mapping["tables"][table]
    df = xl.get(spec["sheet"])
    if df is None:
        return pd.DataFrame(columns=list(spec["columns"].values()))
    df = df.rename(columns=lambda c: str(c).strip())
    for c in spec.get("only_if_source_blank", []):
        if c in df.columns:
            df = df[_blank(df[c])]
    cols = {k: v for k, v in spec["columns"].items() if k in df.columns}
    out = df[list(cols)].rename(columns=cols)
    skip = [f for f in spec.get("skip_if_blank", []) if f in out.columns]
    if skip:
        keep = ~pd.concat([_blank(out[f]) for f in skip], axis=1).all(axis=1)
        out = out[keep]
    out = out.copy()
    for f in OPTIONAL.get(table, ()):  # optional fields a mapping may leave out
        if f not in out.columns:
            out[f] = pd.NA
    return out


OPTIONAL = {
    "purchase_order": ("buyer_warehouse", "source_warehouse", "validity_date", "po_status", "cancelled_date"),
    "fulfilment": ("source_warehouse",),
    "appointment": ("booked_date",),
    "grn": ("qty_accepted", "qty_rejected"),
    "rejection": ("qty_rejected",),
}


def _qty_ok(s: pd.Series) -> pd.Series:
    """Blank, or a whole number >= 0 (text like '12 cs' is invalid)."""
    n = pd.to_numeric(s, errors="coerce")
    return _blank(s) | (n.notna() & (n >= 0) & (n % 1 == 0))


def _key(s: pd.Series) -> pd.Series:
    return s.astype("string").str.strip()


def _monday(s: pd.Series) -> pd.Series:
    d = pd.to_datetime(s, errors="coerce")
    if getattr(d.dt, "tz", None) is not None:
        d = d.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    d = d.dt.normalize()
    return (d - pd.to_timedelta(d.dt.weekday, unit="D")).dt.strftime("%Y-%m-%d").fillna("Unassigned")


def expected_ledger(workbook: Path, as_of: str, default_validity_days: int = 10, mapping_name: str = "mapping.yaml",
                    grn_closure: str = "first_grn") -> pd.DataFrame:
    mapping = yaml.safe_load((BACKEND / "config" / mapping_name).read_text(encoding="utf-8"))
    xl = pd.read_excel(workbook, sheet_name=None, engine="openpyxl")
    asof = pd.Timestamp(as_of)

    h = _sheet(xl, mapping, "purchase_order")
    h["po_id"] = _key(h["po_id"])
    h = h.dropna(subset=["po_id"]).drop_duplicates("po_id", keep="first")

    l = _sheet(xl, mapping, "po_line")
    l["po_id"], l["sku"] = _key(l["po_id"]), _key(l["sku"])
    l["qty"] = pd.to_numeric(l["qty_ordered"], errors="coerce")
    l["price"] = pd.to_numeric(l["unit_price"], errors="coerce")
    l = l[l["po_id"].notna() & l["sku"].notna() & l["qty"].notna() & l["price"].notna()
          & (l["qty"] >= 0) & (l["price"] >= 0) & (l["qty"] % 1 == 0)]
    l = l.drop_duplicates(["po_id", "sku"], keep="first")
    l = l[l["po_id"].isin(h["po_id"])]
    l = l.drop(columns=["value_ordered"], errors="ignore")
    l["raised"] = l["qty"].astype("int64") * (l["price"] * 100).round().astype("int64")
    l = l.merge(h, on="po_id", how="left")

    f = _sheet(xl, mapping, "fulfilment")
    f["po_id"], f["sku"] = _key(f["po_id"]), _key(f["sku"])
    wh = f.dropna(subset=["source_warehouse"]).drop_duplicates(["po_id", "sku"])[["po_id", "sku", "source_warehouse"]]
    l = l.merge(wh.rename(columns={"source_warehouse": "ful_wh"}), on=["po_id", "sku"], how="left")
    l["warehouse"] = l["ful_wh"].fillna(l["source_warehouse"]).fillna("Unknown")
    l["buyer_warehouse"] = l["buyer_warehouse"].astype("string").str.strip().replace("", pd.NA).fillna("Unknown")
    l["channel"] = l["channel"].fillna("Unknown")

    g = _sheet(xl, mapping, "grn")
    g["po_id"], g["sku"] = _key(g["po_id"]), _key(g["sku"])
    g["val"] = pd.to_numeric(g["value_accepted"], errors="coerce")
    g["d"] = pd.to_datetime(g["grn_date"], errors="coerce")
    for q in ("qty_accepted", "qty_rejected"):
        if q in g:
            g = g[_qty_ok(g[q])]
    g = g[g["val"].notna() & (g["val"] >= 0) & g["d"].notna() & (g["d"] <= asof)].copy()
    g["acc"] = (g["val"] * 100).round().astype("int64")
    ga = g.groupby(["po_id", "sku"]).agg(accepted=("acc", "sum"), grn_date=("d", "max")).reset_index()
    l = l.merge(ga, on=["po_id", "sku"], how="left")
    l["accepted"] = l["accepted"].fillna(0).astype("int64")

    r = _sheet(xl, mapping, "rejection")
    r["po_id"], r["sku"] = _key(r["po_id"]), _key(r["sku"])
    r["d"] = pd.to_datetime(r["rejected_date"], errors="coerce")
    r = r[r["d"].notna() & (r["d"] <= asof) & _qty_ok(r["qty_rejected"])]
    rej_keys = set(zip(r["po_id"], r["sku"]))
    l["rejected"] = [(p, s) in rej_keys for p, s in zip(l["po_id"], l["sku"])]

    a = _sheet(xl, mapping, "appointment")
    a["po_id"] = _key(a["po_id"])
    a["ad"] = pd.to_datetime(a["appointment_date"], errors="coerce")
    a["bd"] = pd.to_datetime(a["booked_date"], errors="coerce").fillna(a["ad"])
    a = a[a["ad"].notna() & (a["bd"] <= asof)].reset_index().sort_values(["bd", "index"])
    l["appointment_date"] = l["po_id"].map(a.groupby("po_id")["ad"].last())

    po_date = pd.to_datetime(l["po_date"], errors="coerce")
    validity = pd.to_datetime(l["validity_date"], errors="coerce").fillna(po_date + timedelta(days=default_validity_days))
    cancelled = (l["po_status"].astype("string").str.strip().str.lower() == "cancelled").fillna(False) | \
                (pd.to_datetime(l["cancelled_date"], errors="coerce") <= asof).fillna(False)
    has_grn = l["grn_date"].notna()
    past_validity = (asof > validity).fillna(False)
    if grn_closure == "all_grns_within_validity":
        grn_closes = has_grn & ((l["accepted"] >= l["raised"]) | past_validity)
    else:
        grn_closes = has_grn
    closed = grn_closes | cancelled | (l["rejected"] & ~has_grn) | past_validity
    gap = l["raised"] - l["accepted"]
    l["pending"] = gap.where(~closed, 0)
    l["lost"] = gap.where(closed, 0)
    l["week_po"] = _monday(l["po_date"])
    l["week_appointment"] = _monday(l["appointment_date"])
    l["week_grn"] = _monday(l["grn_date"])
    l["po_line_id"] = l["po_id"] + "|" + l["sku"]
    return l[["po_line_id", "po_id", "channel", "warehouse", "buyer_warehouse", "week_po", "week_appointment", "week_grn"] + MEASURES]


def reconcile(conn: sqlite3.Connection, workbook: Path, as_of: str, mapping_name: str | None = None,
              grn_closure: str | None = None) -> list[str]:
    from app import bridge as B
    meta = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM dataset_meta")}
    exp = expected_ledger(workbook, as_of, mapping_name=mapping_name or meta.get("mapping", "mapping.yaml"),
                          grn_closure=grn_closure or meta.get("grn_closure", "first_grn"))
    diffs: list[str] = []

    led = pd.read_sql("SELECT po_line_id, raised_paise raised, accepted_paise accepted, "
                      "pending_paise pending, lost_paise lost FROM ledger", conn)
    j = exp.merge(led, on="po_line_id", how="outer", suffixes=("_exp", "_app"), indicator=True)
    for _, row in j[j["_merge"] != "both"].iterrows():
        side = "workbook" if row["_merge"] == "left_only" else "app"
        diffs.append(f"line {row['po_line_id']}: present only in {side}")
    both = j[j["_merge"] == "both"]
    for m in MEASURES:
        bad = both[both[f"{m}_exp"].astype("int64") != both[f"{m}_app"].astype("int64")]
        for _, row in bad.iterrows():
            diffs.append(f"line {row['po_line_id']} {m}: expected {int(row[m + '_exp'])} app {int(row[m + '_app'])} (paise)")

    for basis, col in B.WEEK_COL.items():
        app = B.bridge(conn, basis)
        app_buyer_wh = B.bridge(conn, basis, warehouse_basis="buyer")
        if not app_buyer_wh["balances"]:
            diffs.append(f"[{basis}] app reports the bridge does not balance by buyer warehouse")
        for dim, key, rows in (("week", col, app["by_week"]), ("channel", "channel", app["by_channel"]),
                               ("warehouse", "warehouse", app["by_warehouse"]),
                               ("buyer warehouse", "buyer_warehouse", app_buyer_wh["by_warehouse"])):
            e = exp.groupby(key)[MEASURES].sum()
            a = {r["key"]: r for r in rows}
            if set(e.index) != set(a):
                diffs.append(f"[{basis}] {dim} keys differ: expected {sorted(e.index)} app {sorted(a)}")
            for k in e.index:
                for m in MEASURES:
                    ev, av = int(e.loc[k, m]), int(a.get(k, {}).get(m, -1))
                    if ev != av:
                        diffs.append(f"[{basis}] {dim}={k} {m}: expected {ev} app {av} (paise)")
        for m in MEASURES:
            if int(exp[m].sum()) != app["totals"][m]:
                diffs.append(f"[{basis}] total {m}: expected {int(exp[m].sum())} app {app['totals'][m]}")
        if not app["balances"]:
            diffs.append(f"[{basis}] app reports the bridge does not balance")
    if not (exp["raised"] == exp["accepted"] + exp["pending"] + exp["lost"]).all():
        diffs.append("independent ledger breaks Raised = Accepted + Pending + Lost")
    return diffs


def main():
    from app import db
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workbook", type=Path)
    ap.add_argument("--as-of")
    a = ap.parse_args()
    conn = db.connect()
    db.migrate(conn)
    meta = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM dataset_meta")}
    if not meta:
        sys.exit("No dataset loaded. Run scripts/load.py first.")
    folder = "synthetic" if meta["dataset_kind"] == "synthetic" else "real"
    wb = a.workbook or (BACKEND.parent / "data" / folder / meta["source_file"])
    as_of = a.as_of or meta["as_of"]
    diffs = reconcile(conn, wb, as_of)
    t = pd.read_sql("SELECT SUM(raised_paise) r, SUM(accepted_paise) a, SUM(pending_paise) p, SUM(lost_paise) l FROM ledger", conn).iloc[0]
    print(f"Workbook: {wb.name}   as of {as_of}   ({meta['dataset_kind']} data, mapping {meta.get('mapping', 'mapping.yaml')}, "
          f"grn_closure {meta.get('grn_closure', 'first_grn')})")
    print(f"Raised {t.r / 100:,.2f} = Accepted {t.a / 100:,.2f} + Pending {t.p / 100:,.2f} + Lost {t.l / 100:,.2f}")
    if diffs:
        print(f"RECONCILIATION FAILED: {len(diffs)} difference(s)")
        for d in diffs[:50]:
            print("  -", d)
        sys.exit(1)
    print("RECONCILIATION PASSED: app matches the independent recomputation to the paisa "
          "(every line; every week, channel, SuperYou warehouse and buyer warehouse; all three week bases).")


if __name__ == "__main__":
    main()
