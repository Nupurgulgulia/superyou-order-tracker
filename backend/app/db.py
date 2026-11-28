"""SQLite connection and a minimal forward-only migration runner."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import config

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    path = Path(path) if path else config.database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Apply any migration files not yet recorded. Returns names applied."""
    conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
    applied = []
    for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if f.name in done:
            continue
        conn.executescript(f.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations(name) VALUES (?)", (f.name,))
        applied.append(f.name)
    conn.commit()
    return applied


DATA_TABLES = (
    "dataset_meta", "purchase_order", "po_line", "fulfilment", "shipment", "appointment",
    "grn", "rejection", "remark", "ledger", "status_event", "loss_tag", "dq_issue",
    "risk_flag", "risk_log", "loss_component", "tag_audit", "inbound",
)


def clear_dataset(conn: sqlite3.Connection) -> None:
    """Remove the loaded dataset. Only one dataset (synthetic OR real) is held at a time."""
    for t in DATA_TABLES:
        conn.execute(f"DELETE FROM {t}")
    conn.commit()
