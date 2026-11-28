"""Compare the rule-based taggers with the LLM tagger on the synthetic set.

    python scripts/compare_taggers.py --mock            # offline mock provider (NOT a model): tests the path only
    SUPERYOU_LLM_TAGGER=1 python scripts/compare_taggers.py --allow-external   # real provider, synthetic data only

Works on copies of the loaded database (the original is not changed). Refuses
real data unless SUPERYOU_NDA_CLEARED_FOR_LLM=yes. Every number is synthetic
and is not evidence of real accuracy.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import accuracy, config, db, tagging  # noqa: E402
from app.tagger import LLMDisabledError, MockLLMClient  # noqa: E402


def run_copy(src: Path, level: str, **kw) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "copy.db"
        shutil.copy(src, copy)
        c = db.connect(copy)
        try:
            c.execute("DELETE FROM loss_tag WHERE method != 'human'")
            stats = tagging.run(c, level, out=lambda m: None, **kw)
            sample = (BACKEND / config.settings()["accuracy_sample"]).resolve()
            rep = accuracy.report(c, accuracy.load_sample(sample), sample.name)
            rep["stats"] = stats
            return rep
        finally:
            c.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true", help="use the offline mock provider (not a model)")
    ap.add_argument("--allow-external", action="store_true")
    a = ap.parse_args()
    src = config.database_path()
    rule = run_copy(src, "keyword")
    try:
        if a.mock:
            import os
            os.environ.setdefault("SUPERYOU_LLM_TAGGER", "1")
            llm = run_copy(src, "llm", allow_external=True, llm_client=MockLLMClient())
            label = "LLM (MOCK, not a model)"
        else:
            llm = run_copy(src, "llm", allow_external=a.allow_external)
            label = f"LLM ({config.tagging()['llm_provider']}, {config.tagging()['llm_model']})"
    except LLMDisabledError as e:
        llm, label = None, "LLM (not run)"
        print(f"LLM tagger not run: {e}")
    pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    print("Synthetic data with invented remarks. Not evidence of real accuracy.")
    print(f"{'':28}{'Structured + Keyword':>24}{label:>30}")
    for name, key, n in (("Overall (owner and reason)", "accuracy", "correct"), ("Owner", "owner_accuracy", "owner_correct"),
                         ("Reason", "reason_accuracy", "reason_correct")):
        cells = [f"{pct(r[key])} ({r[n]}/{r['n']})" if r else "not run" for r in (rule, llm)]
        print(f"{name:28}{cells[0]:>24}{cells[1]:>30}")
    for name, key in (("Coverage (rupees)", "coverage"), ("Review rate (components)", "review_rate")):
        f = "share_of_value" if key == "coverage" else "share_of_count"
        cells = [pct(r[key][f]) if r else "not run" for r in (rule, llm)]
        print(f"{name:28}{cells[0]:>24}{cells[1]:>30}")
    if llm:
        print(f"LLM calls: {llm['stats'].get('llm_calls', 0)} (only components still below the threshold after the rule-based "
              f"taggers); LLM tags chosen: {llm['stats'].get('by_llm', 0)}; invalid outputs rejected: {llm['stats'].get('llm_invalid', 0)}")
    if a.mock:
        print("The mock answers 'unknown' and only proves the pipeline works; its accuracy says nothing about a real model.")


if __name__ == "__main__":
    main()
