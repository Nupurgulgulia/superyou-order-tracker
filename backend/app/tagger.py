"""Extension point for Task 3: loss tagger (owner + reason per lost rupee).

Not built in this step. Design constraints already fixed (CLAUDE.md section 8):
- Provider-agnostic: any implementation of LossTagger can be plugged in.
- OFF by default, because order data is under NDA. Enabling it must be an
  explicit config change after confirming what the NDA allows.
- Only remark text and light context (PO, SKU, quantity gap, dates) go to a
  model. Rupee values and totals never do; the model never edits them.
- Output per shortfall: owner, reason, confidence, evidence, needs_review.
  Tags without quoted evidence go to review. "Unknown" is allowed.
Results go to the loss_tag table.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

ENABLED = False  # never switch on without NDA clearance

OWNERS = ("contract manufacturer", "SuperYou warehouse", "transporter", "buyer warehouse",
          "buyer or platform team", "PO or data error", "unknown")
REASONS = ("short stock or under-supply", "expiry or shelf life", "damage", "missed or changed appointment",
           "quantity mismatch", "label barcode or document error", "PO cancelled or expired", "unknown")


@dataclass
class TagInput:
    po_line_id: str
    sku: str
    qty_ordered: int
    qty_accepted: int
    remark_texts: list[str]     # redacted before sending
    dates: dict[str, str]


@dataclass
class TagOutput:
    owner: str
    reason: str
    confidence: float
    evidence: str
    needs_review: bool


class LossTagger(Protocol):
    def tag(self, item: TagInput) -> list[TagOutput]: ...
