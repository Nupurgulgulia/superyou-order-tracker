"""Prepare a fresh, writable copy of the demo database for end-to-end tests.

Copies deploy/synthetic_demo.db to data/e2e/e2e.db and regenerates the gold
labels it was built from (same generator, seed and --hard-remarks) to
data/e2e/gold.csv, so review actions can be seen changing the accuracy report.
Synthetic only; the demo database itself is never modified.

    python scripts/e2e_setup.py
"""
from __future__ import annotations

import shutil
import sqlite3
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from scripts.generate_synthetic import generate_with_gold  # noqa: E402

ROOT = BACKEND.parent
SRC = ROOT / "deploy" / "synthetic_demo.db"
OUT_DIR = ROOT / "data" / "e2e"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db = OUT_DIR / "e2e.db"
    shutil.copyfile(SRC, db)
    _, gold = generate_with_gold(hard_remarks=True)
    gold.to_csv(OUT_DIR / "gold.csv", index=False)
    c = sqlite3.connect(db)
    kind = c.execute("SELECT value FROM dataset_meta WHERE key = 'dataset_kind'").fetchone()[0]
    comps = {r[0] for r in c.execute("SELECT component_id FROM loss_component")}
    c.close()
    if kind != "synthetic":
        sys.exit("e2e setup refuses non-synthetic data")
    missing = comps - set(gold["component_id"])
    if missing:
        sys.exit(f"gold labels do not match the demo database ({len(missing)} components without a label); rebuild deploy/ first")
    print(f"e2e database ready: {db} ({len(comps)} loss components, gold labels {OUT_DIR / 'gold.csv'})")


if __name__ == "__main__":
    main()
