"""Replay the risk rules over past days and measure how early they warned.

For every day from the first PO date to the dataset's as-of date, flags are
recomputed using only the facts known on that day (the same rule the status
engine uses). Each line that has since closed is then scored:

  ended late or short  = closed with lost value above zero (short), OR
                         unloaded after its first booked appointment date, OR
                         its appointment passed and it was never unloaded (late).
  warned in time       = flagged on a day at least 1 day before the reference
                         date (the first booked appointment date; if no
                         appointment was ever booked, the PO validity date).

Reports recall, precision, median lead time and rupees flagged versus rupees
later lost. On synthetic data these numbers are NOT evidence of real performance.

    python scripts/replay_risk.py
"""
from __future__ import annotations

import statistics
import sys
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import config, db, risk_rules  # noqa: E402
from app.ledger import build_line_facts, load_tables  # noqa: E402
from app.weeks import to_ist_date  # noqa: E402


def _first_booked_appointment(c) -> date | None:
    b = sorted(c.facts.bookings, key=lambda b: (to_ist_date(b.booked_date or b.appointment_date), b.src_row or 0))
    return to_ist_date(b[0].appointment_date) if b else None


def outcome_bad(c, final) -> tuple[bool, str]:
    """Did this (closed) line end late or short? Uses the final, full facts."""
    if final.lost_paise > 0:
        return True, "short (lost value)"
    first = _first_booked_appointment(c)
    unloaded = to_ist_date(c.facts.delivered_ts)
    if first and unloaded and unloaded > first:
        return True, "late (unloaded after first appointment)"
    if final.appointment_date and not unloaded:
        return True, "late (appointment passed, never unloaded)"
    return False, ""


def replay(conn, as_of: date | None = None, rules: dict | None = None) -> dict:
    meta = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM dataset_meta")}
    end = as_of or date.fromisoformat(meta["as_of"])
    contexts = risk_rules.contexts_from_facts(build_line_facts(load_tables(conn), int(config.settings().get("default_validity_days", 10)),
                                                               meta.get("grn_closure")))
    rules = rules if rules is not None else risk_rules.load_rules()
    start = min(to_ist_date(c.facts.po_date) for c in contexts if c.facts.po_date)

    first_flag: dict[str, tuple[date, int, list[str]]] = {}  # line -> (day, value at risk, rule ids)
    day = start
    while day <= end:
        for lid, r in risk_rules.evaluate_all(contexts, day, rules).items():
            if r.flags and lid not in first_flag:
                first_flag[lid] = (day, r.flags[0].value_at_risk_paise, [f.rule_id for f in r.flags])
        day += timedelta(days=1)

    from app.status_engine import evaluate
    rows = []
    for c in contexts:
        final = evaluate(c.facts, end)
        if not final.closed:
            continue  # outcome not known yet
        bad, why = outcome_bad(c, final)
        ref = _first_booked_appointment(c) or to_ist_date(c.facts.validity_date)
        ff = first_flag.get(c.po_line_id)
        in_time = bool(ff and ref and ff[0] <= ref - timedelta(days=1))
        rows.append({"po_line_id": c.po_line_id, "bad": bad, "why": why, "flagged_in_time": in_time,
                     "lead_days": (ref - ff[0]).days if in_time else None, "value_flagged": ff[1] if in_time else 0,
                     "lost": final.lost_paise, "rules": ff[2] if ff else []})

    bad = [r for r in rows if r["bad"]]
    flagged = [r for r in rows if r["flagged_in_time"]]
    tp = [r for r in bad if r["flagged_in_time"]]
    by_rule: dict[str, dict] = {}
    for r in flagged:
        for rid in set(r["rules"]):
            d = by_rule.setdefault(rid, {"flagged": 0, "true_positive": 0})
            d["flagged"] += 1
            d["true_positive"] += int(r["bad"])
    return {
        "as_of": end.isoformat(), "days_replayed": (end - start).days + 1, "synthetic": meta.get("dataset_kind") == "synthetic",
        "lines_scored": len(rows), "ended_late_or_short": len(bad), "flagged_in_time": len(flagged), "true_positives": len(tp),
        "recall": len(tp) / len(bad) if bad else None,
        "precision": len(tp) / len(flagged) if flagged else None,
        "median_lead_days": statistics.median([r["lead_days"] for r in tp]) if tp else None,
        "rupees_flagged_paise": sum(r["value_flagged"] for r in flagged),
        "rupees_later_lost_paise": sum(r["lost"] for r in rows),
        "rupees_lost_on_flagged_lines_paise": sum(r["lost"] for r in flagged),
        "by_rule": by_rule,
        "calibrated": risk_rules.is_calibrated(),
    }


def main():
    conn = db.connect()
    db.migrate(conn)
    if not conn.execute("SELECT 1 FROM dataset_meta").fetchone():
        sys.exit("No dataset loaded. Run scripts/load.py first.")
    r = replay(conn)
    pct = lambda x: "n/a" if x is None else f"{100 * x:.1f}%"  # noqa: E731
    print(f"Risk replay: {r['days_replayed']} days up to {r['as_of']}; thresholds {'calibrated' if r['calibrated'] else 'default, not calibrated'}")
    if r["synthetic"]:
        print("synthetic data: not evidence of real performance")
    print(f"Lines scored (closed): {r['lines_scored']}; ended late or short: {r['ended_late_or_short']}")
    print(f"Recall    {pct(r['recall'])}  ({r['true_positives']} of {r['ended_late_or_short']} warned at least 1 day before the appointment)")
    print(f"Precision {pct(r['precision'])}  ({r['true_positives']} of {r['flagged_in_time']} warned lines ended late or short)")
    print(f"Median lead time: {r['median_lead_days']} days")
    print(f"Rupees flagged in time: {r['rupees_flagged_paise'] / 100:,.2f}   rupees later lost (all scored lines): "
          f"{r['rupees_later_lost_paise'] / 100:,.2f}   of which on flagged lines: {r['rupees_lost_on_flagged_lines_paise'] / 100:,.2f}")
    for rid, d in sorted(r["by_rule"].items()):
        print(f"  {rid}: flagged {d['flagged']}, ended late or short {d['true_positive']}")


if __name__ == "__main__":
    main()
