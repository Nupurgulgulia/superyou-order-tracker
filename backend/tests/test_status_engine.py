"""Status engine and the GRN rule (full, part, none)."""
from datetime import date, datetime

import pytest

from app import status_engine as S
from app.status_engine import Booking, Grn, LineFacts, Rejection, evaluate

AS_OF = date(2026, 11, 27)
PRICE = 50_00  # Rs 50.00 in paise


def facts(**kw):
    base = dict(qty_ordered=100, unit_price_paise=PRICE, value_ordered_paise=100 * PRICE,
                po_date=date(2026, 11, 2), validity_date=date(2026, 11, 12))
    base.update(kw)
    return LineFacts(**base)


def delivered(**kw):
    return facts(qty_reserved=100, reserved_date=date(2026, 11, 2), qty_packed=100, packed_date=date(2026, 11, 3),
                 qty_dispatched=100, dispatch_date=date(2026, 11, 3), transit_ts=datetime(2026, 11, 3, 20),
                 delivered_ts=datetime(2026, 11, 6, 10), bookings=[Booking(date(2026, 11, 3), date(2026, 11, 6))], **kw)


def statuses(res):
    return [e.status for e in res.events]


# --- GRN rule -------------------------------------------------------------

def test_grn_full_acceptance():
    r = evaluate(delivered(grns=[Grn(date(2026, 11, 7), 100, 100 * PRICE)]), AS_OF)
    assert (r.accepted_paise, r.pending_paise, r.lost_paise) == (100 * PRICE, 0, 0)
    assert r.outcome == S.OUT_ACCEPTED and r.closed and r.close_reason == S.CLOSE_GRN


def test_grn_part_rejected_refused_part_is_lost():
    r = evaluate(delivered(grns=[Grn(date(2026, 11, 7), 80, 80 * PRICE, qty_rejected=20)]), AS_OF)
    assert r.accepted_paise == 80 * PRICE
    assert r.lost_paise == 20 * PRICE and r.pending_paise == 0
    assert r.outcome == S.OUT_PARTLY
    assert S.PART_REJECTED in statuses(r) and S.GRN_ISSUED in statuses(r)
    assert statuses(r).index(S.PART_REJECTED) < statuses(r).index(S.GRN_ISSUED)


def test_no_grn_fully_rejected_whole_value_lost():
    r = evaluate(delivered(rejections=[Rejection(date(2026, 11, 6), 100)]), AS_OF)
    assert r.accepted_paise == 0 and r.lost_paise == 100 * PRICE and r.pending_paise == 0
    assert r.outcome == S.OUT_LOST and r.close_reason == S.CLOSE_REJECTED
    assert S.FULLY_REJECTED in statuses(r) and S.GRN_ISSUED not in statuses(r)


def test_short_supply_then_full_grn_on_what_arrived():
    r = evaluate(facts(qty_dispatched=60, dispatch_date=date(2026, 11, 3), grns=[Grn(date(2026, 11, 7), 60, 60 * PRICE)]), AS_OF)
    assert r.accepted_paise == 60 * PRICE and r.lost_paise == 40 * PRICE and r.outcome == S.OUT_PARTLY


def test_several_grns_are_summed():
    r = evaluate(delivered(grns=[Grn(date(2026, 11, 7), 50, 50 * PRICE), Grn(date(2026, 11, 8), 30, 30 * PRICE)]), AS_OF)
    assert r.accepted_paise == 80 * PRICE and r.lost_paise == 20 * PRICE and r.grn_date == date(2026, 11, 8)


# --- status engine --------------------------------------------------------

def test_happy_path_order():
    r = evaluate(delivered(grns=[Grn(date(2026, 11, 7), 100, 100 * PRICE)]), AS_OF)
    # Dispatch, transit and booking all fall on 3 Nov; same-day events are
    # ordered by stage rank, so In transit precedes Appointment set.
    assert statuses(r) == [S.PO_RECEIVED, S.STOCK_RESERVED, S.PICKED_PACKED, S.DISPATCHED, S.IN_TRANSIT,
                           S.APPOINTMENT_SET, S.UNLOADED, S.GRN_ISSUED, S.CLOSED]
    assert r.current_status == S.CLOSED


def test_open_line_is_pending_not_lost():
    r = evaluate(facts(validity_date=date(2026, 12, 5), qty_reserved=100, reserved_date=date(2026, 11, 25)), AS_OF)
    assert not r.closed and r.pending_paise == 100 * PRICE and r.lost_paise == 0
    assert r.outcome == S.OUT_PENDING and r.current_status == S.STOCK_RESERVED


def test_cancelled_po_closes_as_lost():
    r = evaluate(facts(is_cancelled=True, cancelled_date=date(2026, 11, 3)), AS_OF)
    assert r.close_reason == S.CLOSE_CANCELLED and r.lost_paise == 100 * PRICE
    assert statuses(r)[-2:] == [S.CANCELLED, S.CLOSED]


def test_past_validity_without_grn_is_expired_and_lost():
    r = evaluate(facts(validity_date=date(2026, 11, 12)), AS_OF)
    assert r.close_reason == S.CLOSE_EXPIRED and r.lost_paise == 100 * PRICE
    closed = [e for e in r.events if e.status == S.CLOSED][0]
    assert closed.when == date(2026, 11, 13)


def test_inside_validity_without_grn_stays_pending():
    r = evaluate(facts(validity_date=date(2026, 11, 27)), AS_OF)  # last valid day == as_of
    assert not r.closed and r.pending_paise == 100 * PRICE


def test_reschedule_loop_is_traceable():
    b = [Booking(date(2026, 11, 3), date(2026, 11, 6)), Booking(date(2026, 11, 5), date(2026, 11, 8)),
         Booking(date(2026, 11, 7), date(2026, 11, 9))]
    r = evaluate(facts(bookings=b, validity_date=date(2026, 12, 1)), AS_OF)
    seq = [s for s in statuses(r) if s in (S.APPOINTMENT_SET, S.RESCHEDULED)]
    assert seq == [S.APPOINTMENT_SET, S.RESCHEDULED, S.APPOINTMENT_SET, S.RESCHEDULED, S.APPOINTMENT_SET]
    assert r.reschedule_count == 2 and r.appointment_date == date(2026, 11, 9)


def test_facts_after_as_of_are_ignored():
    r = evaluate(delivered(grns=[Grn(date(2026, 11, 7), 100, 100 * PRICE)]), date(2026, 11, 5))
    assert S.GRN_ISSUED not in statuses(r) and S.UNLOADED not in statuses(r)
    assert r.pending_paise == 100 * PRICE


@pytest.mark.parametrize("case", ["full", "part", "none", "open", "cancel", "expired"])
def test_identity_holds_for_every_kind_of_line(case):
    f = {
        "full": delivered(grns=[Grn(date(2026, 11, 7), 100, 100 * PRICE)]),
        "part": delivered(grns=[Grn(date(2026, 11, 7), 73, 73 * PRICE, 27)]),
        "none": delivered(rejections=[Rejection(date(2026, 11, 6), 100)]),
        "open": facts(validity_date=date(2026, 12, 9)),
        "cancel": facts(is_cancelled=True),
        "expired": facts(),
    }[case]
    r = evaluate(f, AS_OF)
    assert r.raised_paise == r.accepted_paise + r.pending_paise + r.lost_paise
    assert (r.pending_paise == 0) or (r.lost_paise == 0)  # never both: pending and lost are not merged
