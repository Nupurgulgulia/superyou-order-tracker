"""Extension point for Task 2: risk rules ("At risk: late" / "At risk: short").

Not built in this step. Rules and thresholds will live in config/rules.yaml
and be set from the first month of real data (CLAUDE.md section 7).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass
class RiskFlag:
    po_line_id: str
    flag: str          # "At risk: late" | "At risk: short"
    rule: str          # rule id from rules.yaml
    evidence: str      # plain-language reason, shown as text


class RiskRule(Protocol):
    id: str

    def evaluate(self, ledger_row: dict, events: list[dict], as_of: date) -> RiskFlag | None: ...


def load_rules() -> list[RiskRule]:
    """Returns no rules in this build."""
    return []
