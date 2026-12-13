"""SQLAlchemy ORM models for ClaimGuard."""
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.session import Base


def _uuid() -> str:
    return str(uuid.uuid4())


class AuditRecord(Base):
    __tablename__ = "audit_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    session_id: Mapped[str] = mapped_column(String(64), index=True)

    bill_filename: Mapped[str] = mapped_column(String(255))
    policy_filename: Mapped[str] = mapped_column(String(255))

    # Post-redaction bill text stored (never raw PII)
    redacted_bill_text: Mapped[str] = mapped_column(Text, default="")

    # Structured extraction + analysis stored as JSON columns
    line_items: Mapped[dict] = mapped_column(JSON, default=list)       # List[LineItem]
    coverage_result: Mapped[dict] = mapped_column(JSON, default=list)  # List[CoverageVerdict]

    total_billed: Mapped[float] = mapped_column(default=0.0)
    total_covered: Mapped[float] = mapped_column(default=0.0)
    total_excluded: Mapped[float] = mapped_column(default=0.0)

    human_review_flag: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    policy_filename: Mapped[str] = mapped_column(String(255), index=True)
    chunk_index: Mapped[int] = mapped_column(default=0)
    chunk_text: Mapped[str] = mapped_column(Text)
    # Embedding stored as JSON list of floats
    embedding: Mapped[list] = mapped_column(JSON, default=list)
