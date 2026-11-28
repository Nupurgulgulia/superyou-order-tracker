"""Build the SYNTHETIC demo database that the Vercel deployment serves.

    python scripts/build_demo_db.py

Writes deploy/synthetic_demo.db (synthetic data only, never real SuperYou
data) with risk flags, loss components and offline tags, using --hard-remarks
so the Cause and Accuracy views are not flattered by templated remarks. Also
writes deploy/accuracy_report.json (the hosted demo has no gold-label file)
and deploy/risk_replay.json. Runs the independent reconciliation first and
refuses to write anything if it fails.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import accuracy, db  # noqa: E402
from app.ledger import load_workbook  # noqa: E402
from scripts.generate_synthetic import AS_OF, generate_with_gold, gold_path, write  # noqa: E402
from scripts.reconcile import reconcile  # noqa: E402
from scripts.replay_risk import replay  # noqa: E402

OUT_DIR = BACKEND.parent / "deploy"
OUT = OUT_DIR / "synthetic_demo.db"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp_db = OUT.with_suffix(".building.db")
    tmp_db.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        sheets, gold = generate_with_gold(hard_remarks=True)
        wb = write(sheets, Path(tmp) / "synthetic_orders.xlsx", gold)
        conn = db.connect(tmp_db)
        info = load_workbook(wb, conn, as_of=AS_OF)
        if info["dataset_kind"] != "synthetic":
            sys.exit("Refusing to build a demo database from non-synthetic data.")
        diffs = reconcile(conn, wb, AS_OF.isoformat())
        if diffs:
            conn.close()
            tmp_db.unlink(missing_ok=True)
            sys.exit(f"Reconciliation failed ({len(diffs)} differences); demo database not written.")
        report = accuracy.report(conn, accuracy.load_sample(gold_path(wb)), "synthetic gold labels (hard remarks)")
        rep = replay(conn)
        conn.execute("VACUUM")
        conn.close()
    OUT.unlink(missing_ok=True)
    tmp_db.rename(OUT)
    (OUT_DIR / "accuracy_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (OUT_DIR / "risk_replay.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"Demo database written: {OUT} ({info['po_count']} POs, {info['line_count']} lines). Reconciliation passed.")
    print(f"Accuracy on hard synthetic remarks: {report['accuracy']:.1%} ({report['correct']} of {report['n']}); "
          f"risk replay recall {rep['recall']:.1%}, precision {rep['precision']:.1%}. Synthetic data: not evidence of real performance.")


if __name__ == "__main__":
    main()
