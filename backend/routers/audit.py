"""
/audit router — main claim triage endpoint.
"""
from __future__ import annotations

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from backend.database.models import AuditRecord
from backend.database.schemas import AuditResponse
from backend.database.session import get_db
from backend.services import pii_redactor, bill_extractor, coverage_analyzer
from backend.services.policy_retriever import seed_policy
from backend.utils.pdf_parser import extract_text_from_pdf, pdf_has_extractable_text, get_page_images

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/audit", tags=["audit"])

SUPPORTED_IMAGE_TYPES = {"image/jpeg", "image/jpg", "image/png", "image/webp"}

_EXT_TO_MIME = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


def _resolve_mime(content_type: str | None, filename: str | None) -> str:
    mime = (content_type or "").lower().strip()
    if mime == "image/jpg":
        return "image/jpeg"
    if mime in ("application/pdf", *SUPPORTED_IMAGE_TYPES):
        return mime
    if filename:
        lower = filename.lower()
        for ext, mapped in _EXT_TO_MIME.items():
            if lower.endswith(ext):
                return mapped
    return mime


@router.post("", response_model=AuditResponse)
async def run_audit(
    bill_file: Annotated[UploadFile, File(description="Hospital bill (PDF or image)")],
    policy_file: Annotated[UploadFile, File(description="Insurance policy PDF")],
    session_id: Annotated[str, Form()] = "",
    confidence_threshold: Annotated[float | None, Form()] = None,
    db: Session = Depends(get_db),
):
    """
    Full audit pipeline:
    1. PII redact bill
    2. Seed policy embeddings
    3. Extract line items via Gemini
    4. Analyze coverage per item
    5. Persist and return structured result
    """
    if not session_id:
        session_id = str(uuid.uuid4())

    bill_bytes = await bill_file.read()
    policy_bytes = await policy_file.read()

    # ── 1. Extract & redact bill text ────────────────────────────────────────
    bill_content_type = _resolve_mime(bill_file.content_type, bill_file.filename)
    logger.info(
        "Audit request: bill=%s (%s, %d bytes), policy=%s (%d bytes)",
        bill_file.filename, bill_content_type, len(bill_bytes),
        policy_file.filename, len(policy_bytes),
    )

    if bill_content_type == "application/pdf":
        line_items = []
        redacted_text = ""
        if pdf_has_extractable_text(bill_bytes):
            raw_text = extract_text_from_pdf(bill_bytes)
            redacted_text, _ = pii_redactor.redact(raw_text)
            line_items = bill_extractor.extract_line_items_from_text(redacted_text)
        # Fallback for scanned PDFs or hybrid PDFs where tables are embedded images
        if not line_items:
            logger.info("PDF text extraction yielded 0 items for %s; falling back to page images.", bill_file.filename)
            page_images = get_page_images(bill_bytes, max_pages=5)
            if not page_images:
                raise HTTPException(400, "Could not render PDF pages to image.")
            if not redacted_text:
                redacted_text = "[scanned image — text not extractable for PII check]"
            line_items = bill_extractor.extract_line_items_from_images(page_images, "image/jpeg")
    elif bill_content_type in SUPPORTED_IMAGE_TYPES:
        redacted_text = "[image upload — text not extractable for PII check]"
        line_items = bill_extractor.extract_line_items_from_image(bill_bytes, bill_content_type)
    else:
        raise HTTPException(400, f"Unsupported bill file type: {bill_content_type}")

    if not line_items:
        raise HTTPException(422, "No line items could be extracted from the bill.")

    # ── 2. Seed / refresh policy embeddings ──────────────────────────────────
    policy_filename = policy_file.filename or "uploaded_policy.pdf"
    seed_policy(policy_bytes, policy_filename, db)

    # ── 3. Coverage analysis ──────────────────────────────────────────────────
    verdicts = coverage_analyzer.analyze_coverage(
        line_items,
        policy_filename,
        db,
        confidence_threshold=confidence_threshold,
    )
    totals = coverage_analyzer.compute_totals(line_items, verdicts)

    # ── 4. Persist ────────────────────────────────────────────────────────────
    record = AuditRecord(
        session_id=session_id,
        bill_filename=bill_file.filename or "bill",
        policy_filename=policy_filename,
        redacted_bill_text=redacted_text,
        line_items=[i.model_dump() for i in line_items],
        coverage_result=[v.model_dump() for v in verdicts],
        **totals,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    return AuditResponse(
        audit_id=record.id,
        session_id=record.session_id,
        bill_filename=record.bill_filename,
        policy_filename=record.policy_filename,
        line_items=line_items,
        coverage=verdicts,
        created_at=record.created_at,
        **totals,
    )
