"""Status engine: turns the facts known about one PO line into a dated
status trail and the Raised / Accepted / Pending / Lost split.

Pure functions only (no database), so the rules are easy to test.

Definitions applied (CLAUDE.md section 3):
- Accepted value = value on GRNs. A GRN covers the accepted part only.
- A line is closed when a GRN is issued, the PO is cancelled, the whole line
  is refused at unloading (no GRN), or the PO is past its validity date.
- Lost = ordered - accepted once closed. Pending = ordered - accepted while open.
- Raised = Accepted + Pending + Lost, exactly, in paise.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .weeks import to_ist_date

# Canonical statuses (CLAUDE.md section 4). Rank breaks ties on the same date.
# Manufacturer -> SuperYou warehouse leg [ASSUMPTION: confirm with SuperYou]
MANUFACTURER_DISPATCHED = "Manufacturer dispatched"
IN_TRANSIT_TO_WH = "In transit to warehouse"
RECEIVED_AT_WH = "Received at SuperYou warehouse"
PO_RECEIVED = "PO received"
STOCK_RESERVED = "Stock reserved"
PICKED_PACKED = "Picked and packed"
DISPATCHED = "Dispatched"
IN_TRANSIT = "In transit"
RESCHEDULED = "Rescheduled"
APPOINTMENT_SET = "Appointment set"
UNLOADED = "Unloaded"
PART_REJECTED = "Part rejected"
FULLY_REJECTED = "Fully rejected"
GRN_ISSUED = "GRN issued"
CANCELLED = "Cancelled"
CLOSED = "Closed"

STATUS_RANK = {
    MANUFACTURER_DISPATCHED: -3, IN_TRANSIT_TO_WH: -2, RECEIVED_AT_WH: -1,
    PO_RECEIVED: 0, STOCK_RESERVED: 1, PICKED_PACKED: 2, DISPATCHED: 3, IN_TRANSIT: 4,
    RESCHEDULED: 5, APPOINTMENT_SET: 6, UNLOADED: 7, PART_REJECTED: 8, FULLY_REJECTED: 8,
    GRN_ISSUED: 9, CANCELLED: 10, CLOSED: 11,
}
ALL_STATUSES = tuple(STATUS_RANK)

# Main path shown on the Order screen, in order.
INBOUND_PATH = (MANUFACTURER_DISPATCHED, IN_TRANSIT_TO_WH, RECEIVED_AT_WH)
MAIN_PATH = INBOUND_PATH + (PO_RECEIVED, STOCK_RESERVED, PICKED_PACKED, DISPATCHED, IN_TRANSIT,
             APPOINTMENT_SET, UNLOADED, GRN_ISSUED, CLOSED)

# Outcome labels (text, never colour alone)
OUT_PENDING = "pending"
OUT_ACCEPTED = "accepted"
OUT_PARTLY = "partly accepted"
OUT_LOST = "lost"

CLOSE_GRN = "grn"
CLOSE_CANCELLED = "cancelled"
CLOSE_REJECTED = "fully rejected"
CLOSE_EXPIRED = "expired"

# settings.yaml grn_closure
GRN_FIRST = "first_grn"                           # a line closes at its first GRN
GRN_ALL_IN_VALIDITY = "all_grns_within_validity"  # open for more GRNs until fully accepted or validity ends
GRN_CLOSURES = (GRN_FIRST, GRN_ALL_IN_VALIDITY)


@dataclass
class Grn:
    grn_date: date | datetime | str
    qty_accepted: int
    value_accepted_paise: int
    qty_rejected: int = 0
    src_sheet: str | None = None
    src_row: int | None = None


@dataclass
class Rejection:
    rejected_date: date | datetime | str
    qty_rejected: int
    src_sheet: str | None = None
    src_row: int | None = None


@dataclass
class Booking:
    booked_date: date | datetime | str | None
    appointment_date: date | datetime | str
    src_sheet: str | None = None
    src_row: int | None = None


@dataclass
class LineFacts:
    qty_ordered: int
    unit_price_paise: int
    value_ordered_paise: int
    po_date: date | datetime | str | None
    validity_date: date | datetime | str | None = None
    cancelled_date: date | datetime | str | None = None
    is_cancelled: bool = False
    qty_reserved: int | None = None
    reserved_date: date | datetime | str | None = None
    qty_packed: int | None = None
    packed_date: date | datetime | str | None = None
    qty_dispatched: int | None = None
    dispatch_date: date | datetime | str | None = None
    transit_ts: date | datetime | str | None = None
    delivered_ts: date | datetime | str | None = None
    bookings: list[Booking] = field(default_factory=list)
    grns: list[Grn] = field(default_factory=list)
    rejections: list[Rejection] = field(default_factory=list)
    src: dict = field(default_factory=dict)  # sheet/row hints per stage
    batch_expiry: date | datetime | str | None = None  # earliest batch expiry; known once packed
    # Manufacturer -> SuperYou warehouse leg (None when served from stock)
    inbound_dispatch_date: date | datetime | str | None = None
    inbound_expected_date: date | datetime | str | None = None
    inbound_received_date: date | datetime | str | None = None
    qty_inbound: int | None = None
    grn_closure: str = GRN_FIRST


@dataclass
class Event:
    status: str
    when: date
    qty: int | None = None
    value_paise: int | None = None
    source_system: str = "Excel"
    src_sheet: str | None = None
    src_row: int | None = None


@dataclass
class LineResult:
    events: list[Event]
    current_status: str
    outcome: str
    closed: bool
    close_reason: str | None
    raised_paise: int
    accepted_paise: int
    pending_paise: int
    lost_paise: int
    qty_accepted: int
    qty_rejected: int
    appointment_date: date | None
    grn_date: date | None
    reschedule_count: int


def _d(v) -> date | None:
    return to_ist_date(v)


def evaluate(f: LineFacts, as_of: date) -> LineResult:
    price = f.unit_price_paise
    events: list[Event] = []

    def add(status, when, qty=None, value=None, sheet=None, row=None):
        when = _d(when)
        if when is None or when > as_of:
            return  # facts dated after "today" are not yet known
        events.append(Event(status, when, qty, value, "Excel", sheet, row))

    s = f.src
    if f.inbound_dispatch_date is not None:
        iq = f.qty_inbound
        ival = iq * price if iq is not None else None
        add(MANUFACTURER_DISPATCHED, f.inbound_dispatch_date, iq, ival, *s.get("inbound", (None, None)))
        add(IN_TRANSIT_TO_WH, f.inbound_dispatch_date, iq, ival, *s.get("inbound", (None, None)))
    if f.inbound_received_date is not None:
        add(RECEIVED_AT_WH, f.inbound_received_date, f.qty_inbound, (f.qty_inbound or 0) * price, *s.get("inbound", (None, None)))
    add(PO_RECEIVED, f.po_date, f.qty_ordered, f.value_ordered_paise, *s.get("po_line", (None, None)))
    if f.qty_reserved is not None:
        add(STOCK_RESERVED, f.reserved_date, f.qty_reserved, f.qty_reserved * price, *s.get("fulfilment", (None, None)))
    if f.qty_packed is not None:
        add(PICKED_PACKED, f.packed_date, f.qty_packed, f.qty_packed * price, *s.get("fulfilment", (None, None)))
    if f.qty_dispatched is not None:
        add(DISPATCHED, f.dispatch_date, f.qty_dispatched, f.qty_dispatched * price, *s.get("fulfilment", (None, None)))
        add(IN_TRANSIT, f.transit_ts or f.dispatch_date, f.qty_dispatched, f.qty_dispatched * price, *s.get("shipment", (None, None)))

    # Appointments: first booking = Appointment set; each later booking is a
    # reschedule loop: Rescheduled -> Appointment set.
    bookings = sorted((b for b in f.bookings if _d(b.booked_date or b.appointment_date) and _d(b.booked_date or b.appointment_date) <= as_of),
                      key=lambda b: (_d(b.booked_date or b.appointment_date), b.src_row or 0))
    for i, b in enumerate(bookings):
        when = b.booked_date or b.appointment_date
        if i > 0:
            add(RESCHEDULED, when, sheet=b.src_sheet, row=b.src_row)
        add(APPOINTMENT_SET, when, sheet=b.src_sheet, row=b.src_row)
    appointment_date = _d(bookings[-1].appointment_date) if bookings else None
    reschedule_count = max(0, len(bookings) - 1)

    if f.delivered_ts is not None:
        add(UNLOADED, f.delivered_ts, f.qty_dispatched, (f.qty_dispatched or 0) * price, *s.get("shipment", (None, None)))

    grns = [g for g in f.grns if _d(g.grn_date) and _d(g.grn_date) <= as_of]
    rejections = [r for r in f.rejections if _d(r.rejected_date) and _d(r.rejected_date) <= as_of]
    accepted = sum(int(g.value_accepted_paise or 0) for g in grns)
    qty_accepted = sum(int(g.qty_accepted or 0) for g in grns)
    qty_rejected = sum(int(g.qty_rejected or 0) for g in grns) + sum(int(r.qty_rejected or 0) for r in rejections)

    for g in sorted(grns, key=lambda g: _d(g.grn_date)):
        if g.qty_rejected:
            add(PART_REJECTED, g.grn_date, g.qty_rejected, g.qty_rejected * price, g.src_sheet, g.src_row)
        add(GRN_ISSUED, g.grn_date, g.qty_accepted, g.value_accepted_paise, g.src_sheet, g.src_row)
    if not grns:
        for r in rejections:
            add(FULLY_REJECTED, r.rejected_date, r.qty_rejected, r.qty_rejected * price, r.src_sheet, r.src_row)

    # Closure, in order of precedence.
    cancelled_on = _d(f.cancelled_date)
    validity = _d(f.validity_date)
    close_reason, close_date = None, None
    fully_accepted = accepted >= int(f.value_ordered_paise)
    past_validity = bool(validity and as_of > validity)
    if grns and (f.grn_closure != GRN_ALL_IN_VALIDITY or fully_accepted or past_validity):
        last_grn = max(_d(g.grn_date) for g in grns)
        close_reason = CLOSE_GRN
        close_date = max(last_grn, validity + timedelta(days=1)) if (f.grn_closure == GRN_ALL_IN_VALIDITY and not fully_accepted) else last_grn
    elif grns:
        pass  # all_grns_within_validity: still inside validity, more GRNs may come; the gap stays pending
    # A cancellation date gates the status flag, so replaying an earlier
    # as-of date never sees a cancellation that had not happened yet.
    elif (f.is_cancelled and cancelled_on is None) or (cancelled_on and cancelled_on <= as_of):
        close_reason = CLOSE_CANCELLED
        close_date = cancelled_on if cancelled_on and cancelled_on <= as_of else _d(f.po_date)
        add(CANCELLED, close_date, sheet=s.get("purchase_order", (None, None))[0], row=s.get("purchase_order", (None, None))[1])
    elif rejections and not grns:
        close_reason, close_date = CLOSE_REJECTED, max(_d(r.rejected_date) for r in rejections)
    elif validity and as_of > validity:
        close_reason, close_date = CLOSE_EXPIRED, validity + timedelta(days=1)

    closed = close_reason is not None
    if closed:
        add(CLOSED, close_date, qty_accepted, accepted)

    raised = int(f.value_ordered_paise)
    gap = raised - accepted
    pending = 0 if closed else gap
    lost = gap if closed else 0

    if not closed:
        outcome = OUT_PENDING
    elif accepted <= 0:
        outcome = OUT_LOST
    elif lost <= 0:
        outcome = OUT_ACCEPTED
    else:
        outcome = OUT_PARTLY

    events.sort(key=lambda e: (e.when, STATUS_RANK[e.status]))
    current = events[-1].status if events else PO_RECEIVED
    grn_date = max((_d(g.grn_date) for g in grns), default=None)

    assert raised == accepted + pending + lost
    return LineResult(events, current, outcome, closed, close_reason, raised, accepted, pending, lost,
                      qty_accepted, qty_rejected, appointment_date, grn_date, reschedule_count)
