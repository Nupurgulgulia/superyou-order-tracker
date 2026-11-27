-- 001: canonical schema. Money is stored as integer paise so the bridge
-- identity can be checked exactly. Every source-derived row carries
-- src_file, src_sheet and src_row (1-based Excel row number).

CREATE TABLE dataset_meta (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE purchase_order (
    po_id                   TEXT PRIMARY KEY,
    buyer                   TEXT,
    channel                 TEXT,
    buyer_warehouse         TEXT,
    source_warehouse        TEXT,
    po_date                 TEXT,
    requested_delivery_date TEXT,
    validity_date           TEXT,
    total_value_paise       INTEGER,
    po_status               TEXT,
    cancelled_date          TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);

CREATE TABLE po_line (
    po_line_id         TEXT PRIMARY KEY,   -- po_id|sku
    po_id              TEXT NOT NULL,
    sku                TEXT NOT NULL,
    sku_name           TEXT,
    qty_ordered        INTEGER NOT NULL,
    unit_price_paise   INTEGER NOT NULL,
    value_ordered_paise INTEGER NOT NULL,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_po_line_po ON po_line(po_id);

CREATE TABLE fulfilment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id TEXT, sku TEXT, source_warehouse TEXT,
    qty_reserved INTEGER, reserved_date TEXT,
    qty_packed INTEGER, packed_date TEXT,
    batch TEXT, expiry TEXT,
    qty_dispatched INTEGER, dispatch_date TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_fulfilment_line ON fulfilment(po_id, sku);

CREATE TABLE shipment (
    shipment_id TEXT, po_id TEXT, transporter TEXT,
    dispatch_ts TEXT, eta TEXT, delivered_ts TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_shipment_po ON shipment(po_id);

-- One row per booking. More than one row for a PO means it was rescheduled.
CREATE TABLE appointment (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id TEXT, appointment_date TEXT, slot TEXT, booked_date TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_appointment_po ON appointment(po_id);

CREATE TABLE grn (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grn_no TEXT, po_id TEXT, sku TEXT, grn_date TEXT,
    qty_accepted INTEGER, value_accepted_paise INTEGER,
    qty_rejected INTEGER, rejection_code TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_grn_line ON grn(po_id, sku);

CREATE TABLE rejection (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id TEXT, sku TEXT, rejected_date TEXT, qty_rejected INTEGER, rejection_code TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_rejection_line ON rejection(po_id, sku);

CREATE TABLE remark (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_id TEXT, date TEXT, source TEXT, text TEXT,
    src_file TEXT, src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_remark_po ON remark(po_id);

-- The PO ledger: one row per PO line, values in paise.
-- raised = accepted + pending + lost holds on every row (enforced by CHECK).
CREATE TABLE ledger (
    po_line_id      TEXT PRIMARY KEY,
    po_id           TEXT NOT NULL,
    sku             TEXT NOT NULL,
    sku_name        TEXT,
    buyer           TEXT,
    channel         TEXT,
    warehouse       TEXT,
    buyer_warehouse TEXT,
    po_date         TEXT,
    appointment_date TEXT,
    grn_date        TEXT,
    week_po         TEXT,
    week_appointment TEXT,
    week_grn        TEXT,
    qty_ordered     INTEGER,
    qty_reserved    INTEGER,
    qty_packed      INTEGER,
    qty_dispatched  INTEGER,
    qty_accepted    INTEGER,
    qty_rejected    INTEGER,
    raised_paise    INTEGER NOT NULL,
    accepted_paise  INTEGER NOT NULL,
    pending_paise   INTEGER NOT NULL,
    lost_paise      INTEGER NOT NULL,
    current_status  TEXT NOT NULL,
    outcome         TEXT NOT NULL,     -- pending | accepted | partly accepted | lost
    closed          INTEGER NOT NULL,
    close_reason    TEXT,              -- grn | cancelled | fully rejected | expired
    reschedule_count INTEGER NOT NULL DEFAULT 0,
    src_file TEXT, src_sheet TEXT, src_row INTEGER,
    CHECK (raised_paise = accepted_paise + pending_paise + lost_paise)
);
CREATE INDEX ix_ledger_po ON ledger(po_id);

CREATE TABLE status_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_line_id    TEXT NOT NULL,
    status        TEXT NOT NULL,
    timestamp     TEXT,
    qty           INTEGER,
    value_paise   INTEGER,
    source_system TEXT,
    src_sheet TEXT, src_row INTEGER
);
CREATE INDEX ix_event_line ON status_event(po_line_id);

-- Extension point for Task 3 (AI tagger). Empty in this build.
CREATE TABLE loss_tag (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_line_id    TEXT NOT NULL,
    lost_paise    INTEGER NOT NULL,
    owner         TEXT,
    reason        TEXT,
    confidence    REAL,
    method        TEXT CHECK (method IN ('ai', 'human')),
    evidence_text TEXT,
    needs_review  INTEGER,
    created_at    TEXT
);

CREATE TABLE dq_issue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    severity  TEXT NOT NULL,     -- error | warning | info
    check_name TEXT NOT NULL,
    message   TEXT NOT NULL,
    action    TEXT,              -- what the loader did about it
    src_file TEXT, src_sheet TEXT, src_row INTEGER,
    po_id TEXT
);
