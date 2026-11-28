"""Read-only warehouse-system adapter.

SuperYou gives read-only access to its warehouse system. Which system that is
(Unicommerce? something else?) is not confirmed, so this module defines the
interface and a file-based stub. A real connector subclasses WarehouseSource
and is passed to ledger.load_workbook(..., warehouse_source=...). The ledger,
status engine and bridge do not change.

Contract:
- READ ONLY. There are no write, update or delete methods, and an
  implementation must never write to its source. The file stub opens the
  workbook read-only; a test checks the file is byte-for-byte unchanged.
- Each method returns rows in the canonical shape that ingest.validate()
  expects (canonical field names from mapping.yaml, plus src_file, src_sheet
  and src_row), so every row is validated and traceable like Excel rows.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from . import config
from .ingest import read_workbook

Row = dict[str, Any]
WAREHOUSE_TABLES = ("fulfilment", "shipment", "inbound")


class WarehouseSource(ABC):
    """Read-only access to the warehouse system's stock and shipment records."""

    name: str = "warehouse source"

    @abstractmethod
    def fulfilment_rows(self) -> list[Row]:
        """Reservation, packing, batch, expiry and dispatch per PO line."""

    @abstractmethod
    def shipment_rows(self) -> list[Row]:
        """Transporter, dispatch, ETA and delivery per shipment."""

    @abstractmethod
    def inbound_rows(self) -> list[Row]:
        """Manufacturer -> SuperYou warehouse receipts linked to PO lines.
        [ASSUMPTION: confirm with SuperYou that the system holds this]"""

    def read_tables(self) -> dict[str, list[Row]]:
        return {"fulfilment": self.fulfilment_rows(), "shipment": self.shipment_rows(), "inbound": self.inbound_rows()}


class FileWarehouseSource(WarehouseSource):
    """Stub: reads the warehouse tables from a (synthetic) workbook, read-only,
    using the same mapping.yaml as the Excel loader."""

    name = "file stub"

    def __init__(self, path: Path | str, mapping: dict | None = None):
        self.path = Path(path)
        mapping = mapping or config.mapping()
        # Keep only the warehouse tables so nothing else is read from here.
        self._mapping = {**mapping, "tables": {k: v for k, v in mapping["tables"].items() if k in WAREHOUSE_TABLES}}
        self._tables: dict[str, list[Row]] | None = None

    def _load(self) -> dict[str, list[Row]]:
        if self._tables is None:
            self._tables = read_workbook(self.path, self._mapping).tables   # pandas opens the file read-only
        return self._tables

    def fulfilment_rows(self) -> list[Row]:
        return [dict(r) for r in self._load().get("fulfilment", [])]

    def shipment_rows(self) -> list[Row]:
        return [dict(r) for r in self._load().get("shipment", [])]

    def inbound_rows(self) -> list[Row]:
        return [dict(r) for r in self._load().get("inbound", [])]
