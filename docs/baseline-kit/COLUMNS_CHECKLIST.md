# Columns and definitions to confirm with SuperYou

Tick each item when SuperYou has confirmed it, and note the real column name next to it. Then map the column in `backend/config/mapping.yaml`, or in `mapping_flat.yaml` if the export is one flat sheet.

## Purchase order (one row per PO)

- [ ] PO number: unique per PO? Do amended POs get a new number?
- [ ] Buyer and channel: is the channel a column, or derived from the buyer?
- [ ] Buyer warehouse (delivery DC)
- [ ] SuperYou dispatching warehouse: on the PO, or only in the warehouse system?
- [ ] PO date: the date the PO was raised (timezone?)
- [ ] Requested delivery date
- [ ] PO validity or expiry date: if missing, what window applies?
- [ ] PO status and cancellation date
- [ ] PO total value: with or without tax? (The tracker uses quantity × price per line, not the header total.)

## PO line (one row per SKU per PO)

- [ ] SKU code, consistent with the warehouse system?
- [ ] Ordered quantity: units or cases? Case size?
- [ ] Unit price: before or after tax and discounts?
- [ ] Line value, if present

## Fulfilment and shipment (warehouse system)

- [ ] Reserved, packed and dispatched quantity per line, with dates
- [ ] Batch and batch expiry per line
- [ ] Shipment or vehicle ID, transporter, dispatch and delivery timestamps
- [ ] Manufacturer to SuperYou warehouse receipts: can they be linked to PO lines, or only to SKU and batch?

## Appointment

- [ ] Appointment date and slot, from which source for each buyer?
- [ ] Reschedules: is every booking kept, or only the latest?

## GRN and rejection

- [ ] GRN number, date, accepted quantity and accepted value per line
- [ ] Several GRNs per line or PO: how often, and which closes the line?
- [ ] Rejected quantity and rejection reason codes on the GRN: the full code list
- [ ] Full refusals with no GRN: where are they recorded?
- [ ] Returns after a GRN: are they netted off accepted value?

## Remarks

- [ ] Where delivery remarks come from (GRN, transporter note, buyer portal, email)
- [ ] Languages and shorthand used; any personal data (names, phones) in them?

## Definitions

- [ ] Week basis: PO date (default), appointment date, or GRN date
- [ ] As-of date for the baseline
- [ ] Closure rule: first GRN (default), or all GRNs within validity
- [ ] Owners and reasons for lost value (`backend/config/taxonomy.yaml`), mapped to real teams
- [ ] Buyer shelf-life minimums (`backend/config/rules.yaml`)
