"""Tag accuracy against a reviewed sample.

    python scripts/accuracy.py                                # settings.yaml accuracy_sample (synthetic gold labels)
    python scripts/accuracy.py --sample ../docs/my_review.csv # SuperYou's reviewed sample
    python scripts/accuracy.py --json out.json

Sample format: docs/reviewed_sample_template.csv. No accuracy target is set;
the report states what is measured.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import accuracy, config, db  # noqa: E402


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sample", type=Path, default=(BACKEND / config.settings()["accuracy_sample"]).resolve())
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    if not a.sample.exists():
        sys.exit(f"Sample not found: {a.sample}")
    conn = db.connect()
    db.migrate(conn)
    r = accuracy.report(conn, accuracy.load_sample(a.sample), a.sample.name)
    if a.json:
        a.json.write_text(json.dumps(r, indent=2), encoding="utf-8")
    for w in r["warnings"]:
        print("WARNING:", w)
    print(f"Sample {a.sample.name}: {r['n']} components matched ({r['unmatched_sample_rows']} unmatched)")
    print(f"Accuracy (owner and reason both right): {pct(r['accuracy'])} ({r['correct']} of {r['n']})")
    print(f"  owner {pct(r['owner_accuracy'])} ({r['owner_correct']}/{r['n']}), reason {pct(r['reason_accuracy'])} ({r['reason_correct']}/{r['n']})")
    print(f"Rupee-weighted accuracy: {pct(r['rupee_weighted_accuracy'])} "
          f"({r['value_correct_paise'] / 100:,.2f} of {r['value_paise'] / 100:,.2f})")
    c, rv = r["coverage"], r["review_rate"]
    print(f"Coverage (known owner and reason): {pct(c['share_of_value'])} of lost rupees ({c['count']} of {r['components']} components)")
    print(f"Review rate: {pct(rv['share_of_count'])} of components ({rv['count']}), {pct(rv['share_of_value'])} of lost rupees")
    for name in ("per_owner", "per_reason"):
        print(f"\n{name.replace('_', ' ').title()}: label | support | precision | recall | F1")
        for k in r[name]:
            flag = "  (fewer than 5)" if k["small"] else ""
            print(f"  {k['label']:<34} {k['support']:>4}  {pct(k['precision']):>7}  {pct(k['recall']):>7}  {pct(k['f1']):>7}{flag}")
    print("\nBy method: method | n | accuracy")
    for m in r["by_method"]:
        print(f"  {m['method']:<12} {m['n']:>4}  {pct(m['accuracy'])} ({m['correct']}/{m['n']})")


if __name__ == "__main__":
    main()
