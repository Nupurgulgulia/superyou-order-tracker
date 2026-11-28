"""Tagging pipeline: Structured -> Keyword -> LLM (only if enabled).

For each loss component, taggers run in order and the pipeline stops at the
first result at or above tagging.confidence_threshold. If none reaches it,
the best attempt is stored with needs_review = 1. One tag per component;
"unknown" is allowed.

Re-running replaces tags with method 'rule' or 'ai' but never touches a
component that already has a human tag.
"""
from __future__ import annotations

import re
import sqlite3
from collections import defaultdict
from datetime import datetime
from typing import Callable

from . import config
from .redact import redact
from .tagger import KeywordTagger, LLMOutputError, LLMTagger, StructuredTagger, TagInput, TagOutput
from .weeks import IST, to_ist_date

LEVELS = ("structured", "keyword", "llm")
SKU_RX = re.compile(r"\b[A-Z]{2,}-SKU-\d+\b|\bSKU[-\s]?\d+\b", re.I)


def org_names(conn: sqlite3.Connection) -> list[str]:
    names = set()
    for sql in ("SELECT DISTINCT buyer FROM purchase_order", "SELECT DISTINCT buyer_warehouse FROM purchase_order",
                "SELECT DISTINCT source_warehouse FROM purchase_order", "SELECT DISTINCT transporter FROM shipment",
                "SELECT DISTINCT source_warehouse FROM fulfilment", "SELECT DISTINCT manufacturer FROM inbound"):
        names |= {r[0] for r in conn.execute(sql) if r[0]}
    return sorted(names)


def remarks_for(remarks: list[str], sku: str) -> list[str]:
    """Remarks naming this SKU first, then PO-level remarks naming no SKU.
    Remarks about a different SKU of the same PO are left out."""
    own, general = [], []
    for t in remarks:
        skus = {s.upper() for s in SKU_RX.findall(t)}
        if sku.upper() in skus:
            own.append(t)
        elif not skus:
            general.append(t)
    return own + general


def build_inputs(conn: sqlite3.Connection) -> list[tuple[TagInput, dict]]:
    orgs = org_names(conn)
    shelf = next((r for r in (config.rules().get("rules") or []) if r["id"] == "shelf_life_below_minimum"), {})
    by_buyer, default_min = shelf.get("min_days_by_buyer") or {}, int(shelf.get("min_days_default", 60))
    remarks = defaultdict(list)
    for po, text in conn.execute("SELECT po_id, text FROM remark WHERE text IS NOT NULL ORDER BY date, id"):
        remarks[po].append(text)
    expiry = {f"{r[0]}|{r[1]}": r[2] for r in conn.execute("SELECT po_id, sku, MIN(expiry) FROM fulfilment GROUP BY 1, 2")}
    delivered = {r[0]: r[1] for r in conn.execute("SELECT po_id, MIN(delivered_ts) FROM shipment GROUP BY 1")}
    q = ("SELECT c.component_id, c.kind, c.qty, c.value_paise, c.source_code, l.po_line_id, l.po_id, l.sku, l.buyer, "
         "l.qty_ordered, l.qty_dispatched, l.qty_rejected, l.appointment_date, l.grn_date "
         "FROM loss_component c JOIN ledger l USING (po_line_id) ORDER BY c.component_id")
    out = []
    for (cid, kind, qty, value, code, lid, po, sku, buyer, qo, qd, qr, appt, grn) in conn.execute(q).fetchall():
        dlv = to_ist_date(delivered.get(po)) or to_ist_date(appt)
        item = TagInput(
            component_id=cid, kind=kind, source_code=code, sku=sku, qty_ordered=qo, qty_dispatched=qd,
            qty_rejected=qr or 0, qty_component=qty,
            remark_texts=[redact(t, orgs) for t in remarks_for(remarks.get(po, []), sku)],
            dates={"batch_expiry": expiry.get(lid), "delivery_date": dlv.isoformat() if dlv else None, "grn_date": grn},
            buyer_min_shelf_days=int(by_buyer.get(buyer, default_min)),
        )
        out.append((item, {"po_line_id": lid, "value_paise": value}))
    return out


def accepted(a: TagOutput, threshold: float) -> bool:
    """Auto-accept only a confident tag that carries quoted evidence."""
    return a.confidence >= threshold and not a.needs_review and bool((a.evidence or "").strip())


def choose(attempts: list[TagOutput], threshold: float) -> TagOutput:
    for a in attempts:
        if accepted(a, threshold):
            return a
    best = max(attempts, key=lambda a: a.confidence)
    best.needs_review = True
    return best


def run(conn: sqlite3.Connection, level: str = "keyword", allow_external: bool = False, dry_run: bool = False,
        out: Callable[[str], None] = print, llm_client=None, taggers: list | None = None) -> dict:
    if level not in LEVELS:
        raise ValueError(f"tagger must be one of {LEVELS}")
    threshold = float(config.tagging()["confidence_threshold"])
    if taggers is None:  # tests may inject taggers
        taggers = [StructuredTagger()]
        if level in ("keyword", "llm"):
            taggers.append(KeywordTagger())
    llm = None
    if level == "llm":
        kind = (conn.execute("SELECT value FROM dataset_meta WHERE key = 'dataset_kind'").fetchone() or ["synthetic"])[0]
        llm = LLMTagger(allow_external=allow_external, dry_run=dry_run, client=llm_client, out=out,
                        dataset_kind=kind)  # raises if disabled

    human = {r[0] for r in conn.execute("SELECT component_id FROM loss_tag WHERE method = 'human'")}
    results, stats = [], defaultdict(int)
    for item, meta in build_inputs(conn):
        if item.component_id in human:
            stats["kept_human"] += 1
            continue
        attempts = []
        for t in taggers:
            a = t.tag(item)
            attempts.append(a)
            if accepted(a, threshold):
                break
        else:
            if llm is not None:
                stats["llm_calls"] += 1
                try:
                    attempts.append(llm.tag(item))
                except LLMOutputError as e:
                    stats["llm_invalid"] += 1
                    out(f"LLM output rejected for {item.component_id}: {e}")
        if dry_run:
            continue
        best = choose(attempts, threshold)
        stats[f"by_{best.tagger}"] += 1
        stats["needs_review"] += int(best.needs_review)
        results.append((item, meta, best))

    if dry_run:
        return dict(stats, dry_run=True)
    now = datetime.now(IST).isoformat(timespec="seconds")
    conn.execute("DELETE FROM loss_tag WHERE method IN ('rule', 'ai')")
    conn.executemany(
        "INSERT INTO loss_tag (component_id, po_line_id, lost_paise, owner, reason, confidence, method, tagger, evidence_text, "
        "needs_review, status, model_name, prompt_version, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [(i.component_id, m["po_line_id"], m["value_paise"], b.owner, b.reason, b.confidence,
          "ai" if b.tagger == "llm" else "rule", b.tagger, b.evidence, int(b.needs_review),
          "needs_review" if b.needs_review else "auto", b.model_name, b.prompt_version, now)
         for i, m, b in results])
    conn.commit()
    return dict(stats, tagged=len(results))
