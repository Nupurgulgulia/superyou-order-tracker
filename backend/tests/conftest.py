import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import db  # noqa: E402
from app.ledger import load_workbook  # noqa: E402
from scripts.generate_synthetic import AS_OF, generate_with_gold, write  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_workbook(tmp_path_factory):
    sheets, gold = generate_with_gold(seed=7)
    return write(sheets, tmp_path_factory.mktemp("wb") / "synthetic_orders.xlsx", gold)


@pytest.fixture(scope="session")
def loaded(synthetic_workbook, tmp_path_factory):
    """A database loaded with the synthetic workbook. Yields (conn, db_path, workbook)."""
    path = tmp_path_factory.mktemp("db") / "test.db"
    conn = db.connect(path)
    load_workbook(synthetic_workbook, conn, as_of=AS_OF)
    yield conn, path, synthetic_workbook
    conn.close()
