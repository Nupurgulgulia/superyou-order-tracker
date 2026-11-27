"""Build the SYNTHETIC demo database that the Vercel deployment serves.

    python scripts/build_demo_db.py

Writes deploy/synthetic_demo.db (committed to git: synthetic data only, never
real SuperYou data) and runs the independent reconciliation against it.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import db  # noqa: E402
from app.ledger import load_workbook  # noqa: E402
from scripts.generate_synthetic import AS_OF, generate, write  # noqa: E402
from scripts.reconcile import reconcile  # noqa: E402

OUT = BACKEND.parent / "deploy" / "synthetic_demo.db"


def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        wb = write(generate(), Path(tmp) / "synthetic_orders.xlsx")
        conn = db.connect(OUT)
        info = load_workbook(wb, conn, as_of=AS_OF)
        if info["dataset_kind"] != "synthetic":
            sys.exit("Refusing to build a demo database from non-synthetic data.")
        diffs = reconcile(conn, wb, AS_OF.isoformat())
        conn.execute("VACUUM")
        conn.close()
    if diffs:
        OUT.unlink(missing_ok=True)
        sys.exit(f"Reconciliation failed ({len(diffs)} differences); demo database not written.")
    print(f"Demo database written: {OUT} ({info['po_count']} POs, {info['line_count']} lines). Reconciliation passed.")


if __name__ == "__main__":
    main()
