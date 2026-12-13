"""
Coverage Analyzer Service
-------------------------
For all extracted line items, retrieves relevant policy excerpts and asks
Gemini Flash in a single batched call to decide:
covered / excluded / sub_limit / human_review.
Also applies a confidence threshold to flag items for human review.
"""
from __future__ import annotations

import json
import re

from sqlalchemy.orm import Session

from backend.config import settings
from backend.database.schemas import CoverageVerdict, LineItem
from backend.services.policy_retriever import retrieve_top_chunks
from backend.utils.gemini_client import generate_json, get_client

_client = get_client()


_BATCH_VERDICT_PROMPT = """You are a health insurance claims adjudicator.

Given a JSON array of hospital bill line items and each item's relevant excerpts from the
insurance policy, determine whether EACH item is covered.

ITEMS WITH POLICY EXCERPTS:
{items_payload}

Respond ONLY with a valid JSON array (no markdown) with ONE object per input item, in the same order:
[
  {{
    "index": <integer index from input>,
    "verdict": "<covered|excluded|sub_limit|human_review>",
    "reason": "<one sentence plain-English explanation>",
    "policy_excerpt": "<the single most relevant policy sentence>",
    "confidence": <float 0.0-1.0>
  }}
]

Guidelines:
- "excluded" -> item is explicitly non-payable (e.g. consumables like gloves,
  cotton, syringes; toiletries; registration/admission fees).
- "sub_limit" -> item is covered but the amount exceeds a policy cap
  (e.g. room rent > Rs 5,000/day, cataract > Rs 40,000).
- "covered" -> item is a payable procedure/service within policy limits.
- "human_review" -> policy excerpts are insufficient to decide.
- confidence: how certain you are (1.0 = totally certain).
"""


def analyze_coverage(
    line_items: list[LineItem],
    policy_filename: str,
    db: Session,
    confidence_threshold: float | None = None,
) -> list[CoverageVerdict]:
    """Run batched coverage analysis across all line items in a single LLM call."""
    if not line_items:
        return []

    threshold = settings.confidence_threshold if confidence_threshold is None else confidence_threshold

    payload = []
    for idx, item in enumerate(line_items):
        query = f"{item.description} {item.cpt_code or ''} {item.category or ''}"
        chunks = retrieve_top_chunks(query, policy_filename, db)
        payload.append({
            "index": idx,
            "item": item.model_dump(),
            "policy_excerpts": chunks if chunks else ["No relevant policy clauses found."],
        })

    prompt = _BATCH_VERDICT_PROMPT.format(items_payload=json.dumps(payload, indent=2))

    by_index: dict[int, dict] = {}
    try:
        raw = generate_json(_client, prompt)
        cleaned = re.sub(r"```(?:json)?|```", "", raw).strip()
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            list_val = next((v for v in parsed.values() if isinstance(v, list)), None)
            parsed = list_val if list_val is not None else [parsed]
        for pos, entry in enumerate(parsed):
            entry_idx = int(entry.get("index", pos))
            by_index[entry_idx] = entry
    except Exception as exc:  # noqa: BLE001
        err_msg = f"LLM parsing error: {exc}"
        return [
            CoverageVerdict(
                item=item,
                verdict="human_review",
                reason=err_msg,
                policy_excerpt="",
                confidence=0.0,
            )
            for item in line_items
        ]

    verdicts: list[CoverageVerdict] = []
    for idx, item in enumerate(line_items):
        data = by_index.get(idx) or {
            "verdict": "human_review",
            "reason": "Item omitted from model response.",
            "policy_excerpt": "",
            "confidence": 0.0,
        }
        confidence = float(data.get("confidence", 0.0))
        verdict = data.get("verdict", "human_review")
        reason = data.get("reason", "")

        if verdict not in ("covered", "excluded", "sub_limit", "human_review"):
            verdict = "human_review"

        if confidence < threshold and verdict != "human_review":
            verdict = "human_review"
            reason += f" [Auto-flagged: confidence {confidence:.2f} < threshold {threshold}]"

        verdicts.append(
            CoverageVerdict(
                item=item,
                verdict=verdict,
                reason=reason,
                policy_excerpt=data.get("policy_excerpt", ""),
                confidence=confidence,
            )
        )

    return verdicts


def compute_totals(line_items: list[LineItem], verdicts: list[CoverageVerdict]) -> dict:
    total_billed = sum(i.amount * i.quantity for i in line_items)
    total_covered = sum(
        v.item.amount * v.item.quantity for v in verdicts if v.verdict == "covered"
    )
    total_excluded = sum(
        v.item.amount * v.item.quantity
        for v in verdicts if v.verdict in ("excluded", "sub_limit")
    )
    human_review_flag = any(v.verdict == "human_review" for v in verdicts)
    return {
        "total_billed": round(total_billed, 2),
        "total_covered": round(total_covered, 2),
        "total_excluded": round(total_excluded, 2),
        "human_review_flag": human_review_flag,
    }
