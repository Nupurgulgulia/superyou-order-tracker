-- 003: manufacturer -> SuperYou warehouse leg (inbound replenishment).
-- [ASSUMPTION: confirm with SuperYou] One row per PO line whose stock had to
-- come from the contract manufacturer; lines served from stock have none.
CREATE TABLE inbound (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id TEXT, sku TEXT, manufacturer TEXT,
    cm_dispatch_date TEXT, expected_receipt_date TEXT, received_date TEXT,
    qty_inbound INTEGER, warehouse TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_inbound_line ON inbound(po_id, sku);
