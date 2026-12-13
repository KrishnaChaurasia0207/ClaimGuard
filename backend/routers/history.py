"""History router — retrieve past audits for a session."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database.models import AuditRecord
from backend.database.schemas import HistoryItem
from backend.database.session import get_db

router = APIRouter(prefix="/history", tags=["history"])


@router.get("", response_model=list[HistoryItem])
def get_history(
    session_id: str = Query(..., description="Session ID to filter by"),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    records = (
        db.query(AuditRecord)
        .filter(AuditRecord.session_id == session_id)
        .order_by(AuditRecord.created_at.desc())
        .limit(limit)
        .all()
    )
    return [HistoryItem.model_validate(r) for r in records]
