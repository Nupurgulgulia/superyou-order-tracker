-- 002: risk flags, loss components, rebuilt loss_tag, tag audit.
-- Ledger values are never edited; these tables only add derived data and
-- review decisions. Money stays integer paise.

CREATE TABLE risk_flag (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_line_id          TEXT NOT NULL,
    as_of               TEXT NOT NULL,
    rule_id             TEXT NOT NULL,
    label               TEXT NOT NULL,      -- "At risk: late" | "At risk: short"
    severity            INTEGER NOT NULL,   -- higher = more severe
    evidence            TEXT NOT NULL,      -- plain language
    value_at_risk_paise INTEGER NOT NULL CHECK (value_at_risk_paise >= 0),
    days_to_appointment INTEGER
);
CREATE INDEX ix_risk_flag_line ON risk_flag(po_line_id);

-- Rules that could not be evaluated for a line (for example too few lane
-- samples or a missing batch expiry). Skips are logged, never silent.
CREATE TABLE risk_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    po_line_id TEXT, as_of TEXT, rule_id TEXT NOT NULL, message TEXT NOT NULL
);

-- Deterministic split of each closed line's lost value. Sums to lost_paise.
CREATE TABLE loss_component (
    component_id TEXT PRIMARY KEY,          -- <po_line_id>#<kind>
    po_line_id   TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('not_supplied','refused','cancelled_expired','residual')),
    qty          INTEGER,
    value_paise  INTEGER NOT NULL CHECK (value_paise > 0),
    source_code  TEXT,
    src_sheet    TEXT,
    src_row      INTEGER
);
CREATE INDEX ix_component_line ON loss_component(po_line_id);

-- Rebuild loss_tag: SQLite cannot alter a CHECK constraint.
CREATE TABLE loss_tag_new (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    component_id   TEXT NOT NULL UNIQUE,
    po_line_id     TEXT NOT NULL,
    lost_paise     INTEGER NOT NULL,
    owner          TEXT NOT NULL,
    reason         TEXT NOT NULL,
    confidence     REAL,
    method         TEXT NOT NULL CHECK (method IN ('rule', 'ai', 'human')),
    tagger         TEXT,                     -- structured | keyword | llm | human
    evidence_text  TEXT,
    needs_review   INTEGER NOT NULL DEFAULT 0,
    status         TEXT NOT NULL DEFAULT 'auto' CHECK (status IN ('auto', 'needs_review', 'reviewed')),
    reviewer_note  TEXT,
    reviewed_at    TEXT,
    model_name     TEXT,
    prompt_version TEXT,
    created_at     TEXT
);
INSERT INTO loss_tag_new (component_id, po_line_id, lost_paise, owner, reason, confidence, method, tagger,
                          evidence_text, needs_review, status, created_at)
    SELECT po_line_id || '#legacy' || id, po_line_id, lost_paise, COALESCE(owner, 'unknown'), COALESCE(reason, 'unknown'),
           confidence, COALESCE(method, 'human'), method, evidence_text, COALESCE(needs_review, 0),
           CASE WHEN needs_review THEN 'needs_review' ELSE 'auto' END, created_at
    FROM loss_tag;
DROP TABLE loss_tag;
ALTER TABLE loss_tag_new RENAME TO loss_tag;
CREATE INDEX ix_loss_tag_line ON loss_tag(po_line_id);

CREATE TABLE tag_audit (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    tag_id       INTEGER,
    component_id TEXT NOT NULL,
    action       TEXT NOT NULL,      -- confirm | change | mark_unknown
    old_owner TEXT, old_reason TEXT, new_owner TEXT, new_reason TEXT,
    note         TEXT,
    actor        TEXT,
    at           TEXT NOT NULL
);
