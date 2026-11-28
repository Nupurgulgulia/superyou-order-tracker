"""Risk rules: each fires and does not fire on hand-built edge cases; closed
lines are never flagged; replay uses no future facts; flag value <= pending."""
import copy
from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest

from app import risk_rules as R
from app.ledger import build_line_facts, load_tables
from app.status_engine import Booking, Grn, LineFacts
from app.weeks import to_ist_date

AS_OF = date(2026, 11, 20)
P = 50_00
RULES = R.load_rules()


def facts(**kw):
    base = dict(qty_ordered=100, unit_price_paise=P, value_ordered_paise=100 * P,
                po_date=date(2026, 11, 15), validity_date=date(2026, 11, 30))
    base.update(kw)
    return LineFacts(**base)


def ctx(f, buyer="Buyer X", wh="WH A", dc="DC 1", lid="L1", po="PO1", req=date(2026, 11, 22)):
    return R.LineContext(lid, po, buyer, wh, dc, req, f)


def run(f, rule_id, lanes=None, **ckw):
    r = R.evaluate_line(ctx(f, **ckw), AS_OF, {rule_id: RULES[rule_id]}, lanes or {})
    return r


def fired(f, rule_id, **kw):
    return [x.rule_id for x in run(f, rule_id, **kw).flags] == [rule_id]


def booked(appt, on=date(2026, 11, 16)):
    return [Booking(on, appt)]


# --- not_dispatched_late (default N = 2) ---------------------------------

def test_not_dispatched_late_boundary():
    assert fired(facts(bookings=booked(AS_OF + timedelta(days=2))), "not_dispatched_late")
    assert not fired(facts(bookings=booked(AS_OF + timedelta(days=3))), "not_dispatched_late")


def test_not_dispatched_late_is_stage_aware():
    # Reserved or packed lines normally dispatch the day before: not flagged 2 or 1 days out...
    for left in (2, 1):
        f = facts(bookings=booked(AS_OF + timedelta(days=left)), qty_reserved=100, reserved_date=AS_OF - timedelta(days=1))
        assert not fired(f, "not_dispatched_late"), left
    # ...but flagged once the appointment is today and it still has not left.
    f = facts(bookings=booked(AS_OF), qty_packed=100, packed_date=AS_OF - timedelta(days=1))
    r = run(f, "not_dispatched_late")
    assert r.flags and "reserved or packed but not dispatched" in r.flags[0].evidence
    # Nothing reserved or packed: flagged 2 days out.
    r = run(facts(bookings=booked(AS_OF + timedelta(days=2))), "not_dispatched_late")
    assert r.flags and "nothing reserved or packed" in r.flags[0].evidence


def test_not_dispatched_late_ignores_dispatched_and_no_appointment():
    assert not fired(facts(bookings=booked(AS_OF + timedelta(days=1)), qty_dispatched=100, dispatch_date=AS_OF), "not_dispatched_late")
    assert not fired(facts(), "not_dispatched_late")


def test_dispatch_dated_after_as_of_is_not_yet_known():
    f = facts(bookings=booked(AS_OF + timedelta(days=1)), qty_dispatched=100, dispatch_date=AS_OF + timedelta(days=1))
    assert fired(f, "not_dispatched_late")


# --- short_reserved_or_packed -------------------------------------------

def test_short_reserved_fires_and_equal_does_not():
    assert fired(facts(qty_reserved=80, reserved_date=AS_OF), "short_reserved_or_packed")
    assert not fired(facts(qty_reserved=100, reserved_date=AS_OF), "short_reserved_or_packed")
    assert fired(facts(qty_reserved=100, reserved_date=AS_OF, qty_packed=90, packed_date=AS_OF), "short_reserved_or_packed")
    assert not fired(facts(qty_reserved=80, reserved_date=AS_OF + timedelta(days=1)), "short_reserved_or_packed")


# --- transit_above_usual (p90, min 5 samples) ----------------------------

def in_transit(days):
    sent = AS_OF - timedelta(days=days)
    return facts(qty_dispatched=100, dispatch_date=sent, transit_ts=datetime.combine(sent, datetime.min.time()))


def test_transit_above_usual_fires_over_p90():
    lanes = {("WH A", "DC 1"): [2, 2, 3, 3, 4]}  # p90 = 4
    assert fired(in_transit(5), "transit_above_usual", lanes=lanes)
    assert not fired(in_transit(4), "transit_above_usual", lanes=lanes)


def test_transit_too_few_samples_skips_and_logs():
    r = run(in_transit(9), "transit_above_usual", lanes={("WH A", "DC 1"): [1, 1, 1, 1]})
    assert r.flags == [] and r.logs and "need 5" in r.logs[0].message


def test_transit_not_checked_once_unloaded():
    f = replace(in_transit(9), delivered_ts=AS_OF)
    assert not fired(f, "transit_above_usual", lanes={("WH A", "DC 1"): [1] * 5})


def test_lane_samples_only_use_known_deliveries():
    early = ctx(facts(dispatch_date=AS_OF - timedelta(days=3), delivered_ts=AS_OF - timedelta(days=1)), po="A")
    later = ctx(facts(dispatch_date=AS_OF - timedelta(days=3), delivered_ts=AS_OF + timedelta(days=2)), po="B")
    assert R.lane_samples([early, later], AS_OF) == {("WH A", "DC 1"): [2]}


# --- appointment_moved_or_missed -----------------------------------------

def test_reschedule_fires():
    b = [Booking(date(2026, 11, 16), date(2026, 11, 19)), Booking(date(2026, 11, 18), date(2026, 11, 23))]
    assert fired(facts(bookings=b), "appointment_moved_or_missed")


def test_missed_appointment_fires_unless_unloaded():
    assert fired(facts(bookings=booked(AS_OF - timedelta(days=1))), "appointment_moved_or_missed")
    assert not fired(facts(bookings=booked(AS_OF - timedelta(days=1)), delivered_ts=AS_OF - timedelta(days=1)), "appointment_moved_or_missed")
    assert not fired(facts(bookings=booked(AS_OF)), "appointment_moved_or_missed")  # today is not yet missed


# --- shelf_life_below_minimum (default 60, override 75) -----------------

def packed(expiry):
    return facts(qty_packed=100, packed_date=AS_OF, batch_expiry=expiry, bookings=booked(date(2026, 11, 22)))


def test_shelf_life_boundary():
    assert fired(packed(date(2026, 11, 22) + timedelta(days=59)), "shelf_life_below_minimum")
    assert not fired(packed(date(2026, 11, 22) + timedelta(days=60)), "shelf_life_below_minimum")


def test_shelf_life_buyer_override():
    f = packed(date(2026, 11, 22) + timedelta(days=70))
    assert not fired(f, "shelf_life_below_minimum")
    assert fired(f, "shelf_life_below_minimum", buyer="Synthetic QC Buyer 1")


def test_shelf_life_missing_expiry_skips_and_logs():
    r = run(packed(None), "shelf_life_below_minimum")
    assert r.flags == [] and "no batch expiry" in r.logs[0].message


def test_shelf_life_not_checked_before_packing():
    r = run(facts(batch_expiry=None), "shelf_life_below_minimum")
    assert r.flags == [] and r.logs == []


# --- validity_ending_soon (default N = 2) --------------------------------

def test_validity_boundary():
    assert fired(facts(validity_date=AS_OF + timedelta(days=2)), "validity_ending_soon")
    assert not fired(facts(validity_date=AS_OF + timedelta(days=3)), "validity_ending_soon")


# --- general --------------------------------------------------------------

def test_closed_lines_are_never_flagged():
    f = facts(validity_date=AS_OF + timedelta(days=1), qty_reserved=10, reserved_date=AS_OF,
              grns=[Grn(AS_OF, 10, 10 * P)])
    r = R.evaluate_line(ctx(f), AS_OF, RULES, {})
    assert r.result.closed and r.flags == [] and r.status_label == "partly accepted"


def test_status_label_most_severe():
    f = facts(validity_date=AS_OF + timedelta(days=1), qty_reserved=80, reserved_date=AS_OF)
    r = R.evaluate_line(ctx(f), AS_OF, RULES, {})
    assert {x.rule_id for x in r.flags} == {"validity_ending_soon", "short_reserved_or_packed"}
    assert r.status_label == "at risk (short)"  # severity 3 beats 1


def test_synthetic_flags_closed_never_and_value_within_pending(loaded):
    conn, _, _ = loaded
    assert conn.execute("SELECT COUNT(*) FROM risk_flag f JOIN ledger l USING (po_line_id) WHERE l.closed = 1").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM risk_flag f JOIN ledger l USING (po_line_id) "
                        "WHERE f.value_at_risk_paise > l.pending_paise").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM risk_flag").fetchone()[0] > 0


def strip_future(f: LineFacts, d: date) -> LineFacts:
    """Independent re-implementation: blank every fact dated after d."""
    g = copy.deepcopy(f)
    k = lambda v: v is not None and to_ist_date(v) <= d  # noqa: E731
    if not k(g.reserved_date): g.qty_reserved, g.reserved_date = None, None  # noqa: E701
    if not k(g.packed_date): g.qty_packed, g.packed_date, g.batch_expiry = None, None, None  # noqa: E701
    if not k(g.dispatch_date): g.qty_dispatched, g.dispatch_date = None, None  # noqa: E701
    if not k(g.transit_ts): g.transit_ts = None  # noqa: E701
    if not k(g.delivered_ts): g.delivered_ts = None  # noqa: E701
    if not k(g.inbound_dispatch_date): g.inbound_dispatch_date = None  # noqa: E701
    if not k(g.inbound_received_date): g.inbound_received_date = None  # noqa: E701
    if not k(g.cancelled_date): g.cancelled_date, g.is_cancelled = None, False  # noqa: E701
    g.bookings = [b for b in g.bookings if k(b.booked_date or b.appointment_date)]
    g.grns = [x for x in g.grns if k(x.grn_date)]
    g.rejections = [x for x in g.rejections if k(x.rejected_date)]
    return g


@pytest.mark.parametrize("day", [date(2026, 10, 30), date(2026, 11, 6), date(2026, 11, 14), date(2026, 11, 21)])
def test_replay_uses_no_future_facts(loaded, day):
    conn, _, _ = loaded
    contexts = R.contexts_from_facts(build_line_facts(load_tables(conn), 10))
    # A cancellation recorded in the header before its date would leak; the
    # synthetic data has none, so is_cancelled is driven by dates only.
    full = R.evaluate_all(contexts, day)
    past_only = R.evaluate_all([replace(c, facts=strip_future(c.facts, day)) for c in contexts], day)
    sig = lambda risks: {k: sorted((f.rule_id, f.evidence, f.value_at_risk_paise) for f in v.flags) for k, v in risks.items()}  # noqa: E731
    assert sig(full) == sig(past_only)


def test_replay_script_reports(loaded):
    from scripts.replay_risk import replay
    conn, _, _ = loaded
    r = replay(conn)
    assert r["synthetic"] and r["lines_scored"] > 0
    assert 0 <= (r["recall"] or 0) <= 1 and 0 <= (r["precision"] or 0) <= 1
