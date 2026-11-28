"""Tag accuracy against a reviewed sample.

The sample is a CSV with component_id (or po_line_id and kind), owner and
reason (docs/reviewed_sample_template.csv). For synthetic data the sample is
the generator's gold-label file. It is read here only to measure accuracy;
it is never loaded into the tracker's tables.

There is no accuracy target: the report states what is measured, with counts
beside every percentage and a warning for classes with fewer than 5 examples.
"""
from __future__ import annotations

import csv
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

SMALL_CLASS = 5


def load_sample(path: Path | str) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
            cid = r.get("component_id") or (f"{r['po_line_id']}#{r['kind']}" if r.get("po_line_id") and r.get("kind") else "")
            if cid and r.get("owner") and r.get("reason"):
                rows.append({"component_id": cid, "owner": r["owner"], "reason": r["reason"]})
    return rows


def _per_class(pairs: list[tuple[str, str]]) -> list[dict]:
    """pairs = [(true, predicted)]. Precision, recall, F1 with counts."""
    true_c, pred_c, tp = Counter(t for t, _ in pairs), Counter(p for _, p in pairs), Counter(t for t, p in pairs if t == p)
    out = []
    for label in sorted(set(true_c) | set(pred_c)):
        p = tp[label] / pred_c[label] if pred_c[label] else None
        r = tp[label] / true_c[label] if true_c[label] else None
        f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
        out.append({"label": label, "support": true_c[label], "predicted": pred_c[label], "correct": tp[label],
                    "precision": p, "recall": r, "f1": f1, "small": true_c[label] < SMALL_CLASS})
    return out


def _confusion(pairs: list[tuple[str, str]]) -> dict:
    labels = sorted({x for pair in pairs for x in pair})
    m = Counter(pairs)
    return {"labels": labels, "matrix": [[m[(t, p)] for p in labels] for t in labels]}


def metrics(rows: list[dict]) -> dict:
    """rows: dicts with true_owner, true_reason, pred_owner, pred_reason,
    value_paise, method. Pure function (tested on a hand-computed example)."""
    n = len(rows)
    both = [r for r in rows if r["true_owner"] == r["pred_owner"] and r["true_reason"] == r["pred_reason"]]
    total_value = sum(r["value_paise"] for r in rows)
    by_method = defaultdict(lambda: {"n": 0, "correct": 0})
    for r in rows:
        m = by_method[r["method"]]
        m["n"] += 1
        m["correct"] += int(r in both)
    owner_pairs = [(r["true_owner"], r["pred_owner"]) for r in rows]
    reason_pairs = [(r["true_reason"], r["pred_reason"]) for r in rows]
    res = {
        "n": n,
        "correct": len(both),
        "accuracy": len(both) / n if n else None,
        "owner_correct": sum(t == p for t, p in owner_pairs),
        "owner_accuracy": sum(t == p for t, p in owner_pairs) / n if n else None,
        "reason_correct": sum(t == p for t, p in reason_pairs),
        "reason_accuracy": sum(t == p for t, p in reason_pairs) / n if n else None,
        "value_paise": total_value,
        "value_correct_paise": sum(r["value_paise"] for r in both),
        "rupee_weighted_accuracy": sum(r["value_paise"] for r in both) / total_value if total_value else None,
        "per_owner": _per_class(owner_pairs),
        "per_reason": _per_class(reason_pairs),
        "confusion_owner": _confusion(owner_pairs),
        "confusion_reason": _confusion(reason_pairs),
        "by_method": [{"method": k, **v, "accuracy": v["correct"] / v["n"] if v["n"] else None, "small": v["n"] < SMALL_CLASS}
                      for k, v in sorted(by_method.items())],
    }
    res["warnings"] = ([f"Owner '{c['label']}' has {c['support']} example(s) in the sample (fewer than {SMALL_CLASS})." for c in res["per_owner"] if c["small"] and c["support"]]
                       + [f"Reason '{c['label']}' has {c['support']} example(s) in the sample (fewer than {SMALL_CLASS})." for c in res["per_reason"] if c["small"] and c["support"]])
    return res


def report(conn: sqlite3.Connection, sample: list[dict], source: str = "") -> dict:
    tags = {r[0]: r for r in conn.execute(
        "SELECT t.component_id, t.owner, t.reason, t.method, t.tagger, t.needs_review, c.value_paise "
        "FROM loss_tag t JOIN loss_component c USING (component_id)")}
    rows, unmatched = [], 0
    for s in sample:
        t = tags.get(s["component_id"])
        if not t:
            unmatched += 1
            continue
        rows.append({"component_id": s["component_id"], "true_owner": s["owner"], "true_reason": s["reason"],
                     "pred_owner": t[1], "pred_reason": t[2], "value_paise": t[6],
                     "method": "human" if t[3] == "human" else (t[4] or t[3])})
    res = metrics(rows)

    comp = conn.execute("SELECT COUNT(*), COALESCE(SUM(value_paise), 0) FROM loss_component").fetchone()
    cov = conn.execute("SELECT COUNT(*), COALESCE(SUM(c.value_paise), 0) FROM loss_tag t JOIN loss_component c USING (component_id) "
                       "WHERE t.owner != 'unknown' AND t.reason != 'unknown'").fetchone()
    rev = conn.execute("SELECT COUNT(*), COALESCE(SUM(c.value_paise), 0) FROM loss_tag t JOIN loss_component c USING (component_id) "
                       "WHERE t.needs_review = 1").fetchone()
    meta = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM dataset_meta")}
    res.update({
        "available": True,
        "source": source,
        "sample_rows": len(sample),
        "unmatched_sample_rows": unmatched,
        "components": comp[0], "lost_paise": comp[1],
        "coverage": {"count": cov[0], "value_paise": cov[1], "share_of_value": cov[1] / comp[1] if comp[1] else None,
                     "definition": "share of lost rupees whose tag has a known owner AND a known reason"},
        "review_rate": {"count": rev[0], "share_of_count": rev[0] / comp[0] if comp[0] else None,
                        "value_paise": rev[1], "share_of_value": rev[1] / comp[1] if comp[1] else None},
        "synthetic": meta.get("dataset_kind") == "synthetic",
        "remarks_mode": meta.get("remarks_mode"),
    })
    if res["synthetic"]:
        res["warnings"].insert(0, "Accuracy measured on synthetic data with invented remarks. This is not evidence of real accuracy.")
        if meta.get("remarks_mode", "templated") != "hard":
            res["warnings"].insert(1, "Remarks are templated and echo their cause, so this sample is too easy. Load with --hard-remarks for a fairer test.")
    if unmatched:
        res["warnings"].append(f"{unmatched} sample row(s) match no current loss component (for example lines still open) and were skipped.")
    return res
