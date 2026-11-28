"""Load an order workbook into the tracker database.

    python scripts/load.py --synthetic          # generate + load synthetic demo data
    python scripts/load.py path/to/orders.xlsx  # load a real workbook (mapped via config/mapping.yaml)
    python scripts/load.py --messy              # messy flat synthetic stress test (config/mapping_flat.yaml)
    python scripts/load.py X.xlsx --mapping mapping_flat.yaml --grn-closure all_grns_within_validity

Loading replaces whatever dataset was loaded before, so synthetic and real
data are never mixed in one database.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ledger import load_workbook  # noqa: E402
from scripts import generate_messy  # noqa: E402
from scripts.generate_synthetic import DEFAULT_OUT, generate_with_gold, write  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workbook", nargs="?", type=Path)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--as-of", help="override the as-of date (YYYY-MM-DD, IST)")
    ap.add_argument("--hard-remarks", action="store_true", help="synthetic only: realistic, harder remarks")
    ap.add_argument("--messy", action="store_true", help="generate and load the messy flat synthetic workbook")
    ap.add_argument("--mapping", help="mapping file name in backend/config (default mapping.yaml)")
    ap.add_argument("--grn-closure", choices=["first_grn", "all_grns_within_validity"], help="override settings.yaml grn_closure")
    a = ap.parse_args()
    if sum([a.synthetic, a.messy, bool(a.workbook)]) != 1:
        ap.error("give exactly one of --synthetic, --messy or a workbook path")
    mapping = a.mapping
    if a.messy:
        path, mapping = generate_messy.write(), mapping or "mapping_flat.yaml"
    elif a.synthetic:
        sheets, gold = generate_with_gold(hard_remarks=a.hard_remarks)
        path = write(sheets, DEFAULT_OUT, gold)
    else:
        path = a.workbook
    info = load_workbook(path, as_of=a.as_of, mapping_file=mapping, grn_closure=a.grn_closure)
    print(f"Loaded {info['dataset_kind'].upper()} data from {info['source_file']}: "
          f"{info['po_count']} POs, {info['line_count']} PO lines, as of {info['as_of']}, "
          f"{info['issues']} data-quality issues (mapping {info['mapping']}, grn_closure {info['grn_closure']}).")


if __name__ == "__main__":
    main()
