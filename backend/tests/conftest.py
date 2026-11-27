import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import db  # noqa: E402
from app.ledger import load_workbook  # noqa: E402
from scripts.generate_synthetic import AS_OF, generate, write  # noqa: E402


@pytest.fixture(scope="session")
def synthetic_workbook(tmp_path_factory):
    return write(generate(seed=7), tmp_path_factory.mktemp("wb") / "synthetic_orders.xlsx")


@pytest.fixture(scope="session")
def loaded(synthetic_workbook, tmp_path_factory):
    """A database loaded with the synthetic workbook. Yields (conn, db_path, workbook)."""
    path = tmp_path_factory.mktemp("db") / "test.db"
    conn = db.connect(path)
    load_workbook(synthetic_workbook, conn, as_of=AS_OF)
    yield conn, path, synthetic_workbook
    conn.close()
