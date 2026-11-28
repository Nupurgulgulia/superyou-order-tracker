"""Tag loss components with an owner and a reason.

    python scripts/tag.py                       # structured + keyword (offline, default)
    python scripts/tag.py --tagger structured   # structured only
    python scripts/tag.py --tagger llm --dry-run          # print what the LLM WOULD receive; sends nothing
    python scripts/tag.py --tagger llm --allow-external   # only if settings.yaml tagging.llm_enabled: true
                                                          # and the API key variable is set

--tagger names the last tagger in the chain Structured -> Keyword -> LLM.
Re-running replaces 'rule' and 'ai' tags; human tags are never overwritten.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import db, tagging  # noqa: E402
from app.tagger import LLMDisabledError  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tagger", choices=tagging.LEVELS, default="keyword")
    ap.add_argument("--allow-external", action="store_true", help="permit the LLM tagger to call an external service")
    ap.add_argument("--dry-run", action="store_true", help="print LLM payloads instead of sending; writes nothing")
    a = ap.parse_args()
    conn = db.connect()
    db.migrate(conn)
    try:
        stats = tagging.run(conn, a.tagger, allow_external=a.allow_external, dry_run=a.dry_run)
    except LLMDisabledError as e:
        sys.exit(str(e))
    print("Tagging " + ("dry run (nothing written)" if a.dry_run else "done") + ": "
          + ", ".join(f"{k} {v}" for k, v in sorted(stats.items())))


if __name__ == "__main__":
    main()
