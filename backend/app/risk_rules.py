"""Risk rules: order-level flags raised before the appointment date.

Each rule is a pure function over the facts known as of a date. Facts dated
after the as-of date are ignored, exactly as in the status engine. Only open
(pending) lines can be at risk; closed lines carry outcome labels only.

Thresholds live in config/rules.yaml and are PLACEHOLDERS (default, not
calibrated) until set from SuperYou's real data.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from . import config
from .status_engine import LineFacts, LineResult, evaluate
from .weeks import to_ist_date

LATE = "At risk: late"
SHORT = "At risk: short"

# Status labels shown in the UI (text, never colour alone)
ON_TRACK = "on track"
AT_RISK_LATE = "at risk (late)"
AT_RISK_SHORT = "at risk (short)"
LABEL_TO_STATUS = {LATE: AT_RISK_LATE, SHORT: AT_RISK_SHORT}


@dataclass
class LineContext:
    """Everything a rule may look at for one PO line (no rupee logic here)."""
    po_line_id: str
    po_id: str
    buyer: str | None
    warehouse: str | None
    buyer_warehouse: str | None
    requested_delivery_date: object
    facts: LineFacts


@dataclass
class RiskFlag:
    po_line_id: str
    rule_id: str
    label: str            # "At risk: late" | "At risk: short"
    severity: int
    evidence: str         # plain-language reason
    value_at_risk_paise: int
    days_to_appointment: int | None = None


@dataclass
class RiskLog:
    po_line_id: str | None
    rule_id: str
    message: str


@dataclass
class LineRisk:
    result: LineResult
    flags: list[RiskFlag] = field(default_factory=list)
    logs: list[RiskLog] = field(default_factory=list)

    @property
    def status_label(self) -> str:
        if self.result.closed:
            return self.result.outcome
        if not self.flags:
            return ON_TRACK
        return LABEL_TO_STATUS[top_flag(self.flags).label]


def top_flag(flags: list[RiskFlag]) -> RiskFlag:
    """Most severe flag; ties go to the rule listed first in rules.yaml."""
    return sorted(flags, key=lambda f: (-f.severity, _RULE_ORDER.get(f.rule_id, 99)))[0]


_RULE_ORDER: dict[str, int] = {}


def load_rules(cfg: dict | None = None) -> dict[str, dict]:
    cfg = cfg or config.rules()
    rules = {}
    for i, r in enumerate(cfg.get("rules") or []):
        _RULE_ORDER[r["id"]] = i
        if r.get("enabled", True):
            rules[r["id"]] = r
    return rules


def is_calibrated(cfg: dict | None = None) -> bool:
    return bool((cfg or config.rules()).get("calibrated", False))


# ------------------------------------------------------------ known facts

def _known(v, as_of: date) -> date | None:
    d = to_ist_date(v)
    return d if d is not None and d <= as_of else None


def _days(n: int) -> str:
    if n == 0:
        return "today"
    if n < 0:
        return f"{-n} day{'s' if n != -1 else ''} ago"
    return f"in {n} day{'s' if n != 1 else ''}"


def percentile(values: list[int], p: float) -> int:
    """Nearest-rank percentile."""
    s = sorted(values)
    k = max(1, math.ceil(p / 100 * len(s)))
    return s[k - 1]


def lane_samples(contexts: list[LineContext], as_of: date) -> dict[tuple, list[int]]:
    """Transit days of deliveries known as of the date, one sample per PO, by
    (SuperYou warehouse, buyer DC) lane."""
    seen, lanes = set(), defaultdict(list)
    for c in contexts:
        f = c.facts
        sent, got = _known(f.transit_ts or f.dispatch_date, as_of), _known(f.delivered_ts, as_of)
        if sent and got and c.po_id not in seen:
            seen.add(c.po_id)
            lanes[(c.warehouse, c.buyer_warehouse)].append((got - sent).days)
    return lanes


# ------------------------------------------------------------ the six rules

def r_not_dispatched_late(c, res, as_of, rule, ctx):
    """Stage-aware: a line already reserved or packed normally dispatches the
    day before its appointment, so it is flagged only once that lead is used
    up; a line with nothing reserved or packed is flagged earlier."""
    f = c.facts
    if _known(f.dispatch_date, as_of) or res.appointment_date is None:
        return None
    left = (res.appointment_date - as_of).days
    started = bool(_known(f.packed_date, as_of) or _known(f.reserved_date, as_of))
    if started:
        n = int(rule.get("days_before_appointment_started", 0))
        stage = "reserved or packed but not dispatched"
    else:
        n = int(rule.get("days_before_appointment_not_started", 2))
        stage = "nothing reserved or packed"
    if left <= n:
        return f"Not dispatched ({stage}); appointment {_days(left)} (threshold {n} days)"


def r_short_reserved_or_packed(c, res, as_of, rule, ctx):
    f = c.facts
    for name, qty, when in (("Reserved", f.qty_reserved, f.reserved_date), ("Packed", f.qty_packed, f.packed_date)):
        if qty is not None and _known(when, as_of) and qty < f.qty_ordered:
            return f"{name} {qty} of {f.qty_ordered} ordered"


def r_transit_above_usual(c, res, as_of, rule, ctx):
    f = c.facts
    sent = _known(f.transit_ts or f.dispatch_date, as_of)
    if not sent or _known(f.delivered_ts, as_of):
        return None
    lane = (c.warehouse, c.buyer_warehouse)
    samples = ctx["lanes"].get(lane, [])
    need = int(rule.get("min_lane_samples", 5))
    if len(samples) < need:
        ctx["log"](f"Skipped: {len(samples)} past deliveries on lane {lane[0]} to {lane[1]} (need {need})")
        return None
    p = float(rule.get("percentile", 90))
    usual = percentile(samples, p)
    days = (as_of - sent).days
    if days > usual:
        return f"In transit {days} days; usual p{p:g} for this lane is {usual} days ({len(samples)} deliveries)"


def r_appointment_moved_or_missed(c, res, as_of, rule, ctx):
    if res.reschedule_count >= int(rule.get("min_reschedules", 1)):
        return f"Appointment rescheduled {res.reschedule_count} time{'s' if res.reschedule_count > 1 else ''}"
    if res.appointment_date and res.appointment_date < as_of and not _known(c.facts.delivered_ts, as_of):
        return f"Appointment {_days((res.appointment_date - as_of).days)} passed with no unloading"


def r_shelf_life_below_minimum(c, res, as_of, rule, ctx):
    f = c.facts
    packed = _known(f.packed_date, as_of) or _known(f.dispatch_date, as_of)
    if not packed:
        return None  # no batch assigned yet: nothing to check
    expiry = to_ist_date(f.batch_expiry)
    if expiry is None:
        ctx["log"]("Skipped: packed but no batch expiry in the source")
        return None
    expected = res.appointment_date or to_ist_date(c.requested_delivery_date)
    if expected is None:
        ctx["log"]("Skipped: no appointment or requested delivery date to measure shelf life at")
        return None
    by_buyer = rule.get("min_days_by_buyer") or {}
    minimum = int(by_buyer.get(c.buyer, rule.get("min_days_default", 60)))
    left = (expiry - expected).days
    if left < minimum:
        src = "buyer-specific" if c.buyer in by_buyer else "default"
        return f"Batch expires {expiry.isoformat()}: {left} days left at delivery, buyer minimum {minimum} ({src})"


def r_validity_ending_soon(c, res, as_of, rule, ctx):
    validity = to_ist_date(c.facts.validity_date)
    if validity is None:
        return None
    left = (validity - as_of).days
    n = int(rule.get("days_before_validity_end", 2))
    if left <= n:
        return f"PO validity ends {_days(left)} with no GRN (threshold {n} days)"


def r_inbound_late(c, res, as_of, rule, ctx):
    """Stock for this line is still on its way from the contract manufacturer
    [ASSUMPTION: confirm the manufacturer leg with SuperYou]."""
    f = c.facts
    if _known(f.dispatch_date, as_of) or _known(f.inbound_received_date, as_of):
        return None
    started = _known(f.inbound_dispatch_date, as_of)
    expected = to_ist_date(f.inbound_expected_date)
    if not started and expected is None:
        return None  # no inbound leg for this line (served from stock)
    if rule.get("flag_when_overdue", True) and expected is not None and expected < as_of:
        return f"Not yet received from the manufacturer; expected {_days((expected - as_of).days)}"
    n = int(rule.get("days_before_appointment", 2))
    if res.appointment_date is not None and (res.appointment_date - as_of).days <= n:
        where = "in transit from the manufacturer" if started else "not yet dispatched by the manufacturer"
        return f"Stock still {where}; appointment {_days((res.appointment_date - as_of).days)} (threshold {n} days)"


RULE_FUNCS = {
    "inbound_late": r_inbound_late,
    "not_dispatched_late": r_not_dispatched_late,
    "short_reserved_or_packed": r_short_reserved_or_packed,
    "transit_above_usual": r_transit_above_usual,
    "appointment_moved_or_missed": r_appointment_moved_or_missed,
    "shelf_life_below_minimum": r_shelf_life_below_minimum,
    "validity_ending_soon": r_validity_ending_soon,
}


def evaluate_line(c: LineContext, as_of: date, rules: dict[str, dict], lanes: dict) -> LineRisk:
    res = evaluate(c.facts, as_of)
    out = LineRisk(res)
    if res.closed:
        return out  # closed lines are never at risk
    for rid, rule in rules.items():
        fn = RULE_FUNCS.get(rid)
        if fn is None:
            continue
        ctx = {"lanes": lanes, "log": lambda m, rid=rid: out.logs.append(RiskLog(c.po_line_id, rid, m))}
        evidence = fn(c, res, as_of, rule, ctx)
        if evidence:
            dta = (res.appointment_date - as_of).days if res.appointment_date else None
            out.flags.append(RiskFlag(c.po_line_id, rid, rule["label"], int(rule.get("severity", 1)),
                                      evidence, res.pending_paise, dta))
    return out


def evaluate_all(contexts: list[LineContext], as_of: date, rules: dict[str, dict] | None = None) -> dict[str, LineRisk]:
    rules = rules if rules is not None else load_rules()
    lanes = lane_samples(contexts, as_of)
    return {c.po_line_id: evaluate_line(c, as_of, rules, lanes) for c in contexts}


def contexts_from_facts(facts: dict) -> list[LineContext]:
    """Build contexts from ledger.build_line_facts output."""
    return [LineContext(lid, l["po_id"], h.get("buyer"), wh, h.get("buyer_warehouse"),
                        h.get("requested_delivery_date"), f)
            for lid, (l, h, f, wh) in facts.items()]


def store(conn, risks: dict[str, LineRisk], as_of: date) -> None:
    conn.execute("DELETE FROM risk_flag")
    conn.execute("DELETE FROM risk_log")
    conn.executemany(
        "INSERT INTO risk_flag (po_line_id, as_of, rule_id, label, severity, evidence, value_at_risk_paise, days_to_appointment) "
        "VALUES (?,?,?,?,?,?,?,?)",
        [(f.po_line_id, as_of.isoformat(), f.rule_id, f.label, f.severity, f.evidence, f.value_at_risk_paise, f.days_to_appointment)
         for r in risks.values() for f in r.flags])
    conn.executemany("INSERT INTO risk_log (po_line_id, as_of, rule_id, message) VALUES (?,?,?,?)",
                     [(g.po_line_id, as_of.isoformat(), g.rule_id, g.message) for r in risks.values() for g in r.logs])
