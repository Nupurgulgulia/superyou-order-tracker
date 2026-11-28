"""Load an order workbook into the tracker database.

    python scripts/load.py --synthetic          # generate + load synthetic demo data
    python scripts/load.py path/to/orders.xlsx  # load a real workbook (mapped via config/mapping.yaml)

Loading replaces whatever dataset was loaded before, so synthetic and real
data are never mixed in one database.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ledger import load_workbook  # noqa: E402
from scripts.generate_synthetic import DEFAULT_OUT, generate_with_gold, write  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workbook", nargs="?", type=Path)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--as-of", help="override the as-of date (YYYY-MM-DD, IST)")
    ap.add_argument("--hard-remarks", action="store_true", help="synthetic only: realistic, harder remarks")
    a = ap.parse_args()
    if a.synthetic == bool(a.workbook):
        ap.error("give either --synthetic or a workbook path")
    if a.synthetic:
        sheets, gold = generate_with_gold(hard_remarks=a.hard_remarks)
        path = write(sheets, DEFAULT_OUT, gold)
    else:
        path = a.workbook
    info = load_workbook(path, as_of=a.as_of)
    print(f"Loaded {info['dataset_kind'].upper()} data from {info['source_file']}: "
          f"{info['po_count']} POs, {info['line_count']} PO lines, as of {info['as_of']}, "
          f"{info['issues']} data-quality issues.")


if __name__ == "__main__":
    main()
