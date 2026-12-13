"""Pydantic schemas for request / response validation."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ── Line items extracted from the bill ───────────────────────────────────────

class LineItem(BaseModel):
    description: str
    amount: float
    quantity: int = 1
    cpt_code: str | None = None
    category: str | None = None          # e.g. "Pharmacy", "Procedure", "Room"
    confidence_note: str | None = None   # "low" if LLM was uncertain


# ── Coverage verdict per line item ────────────────────────────────────────────

class CoverageVerdict(BaseModel):
    item: LineItem
    verdict: Literal["covered", "excluded", "sub_limit", "human_review"]
    reason: str
    policy_excerpt: str = ""             # the policy chunk that justified verdict
    confidence: float = Field(ge=0.0, le=1.0)


# ── API request / response ────────────────────────────────────────────────────

class AuditResponse(BaseModel):
    audit_id: str
    session_id: str
    bill_filename: str
    policy_filename: str
    line_items: list[LineItem]
    coverage: list[CoverageVerdict]
    total_billed: float
    total_covered: float
    total_excluded: float
    human_review_flag: bool
    created_at: datetime


class HistoryItem(BaseModel):
    audit_id: str
    bill_filename: str
    policy_filename: str
    total_billed: float
    total_covered: float
    total_excluded: float
    human_review_flag: bool
    created_at: datetime

    model_config = {"from_attributes": True}
