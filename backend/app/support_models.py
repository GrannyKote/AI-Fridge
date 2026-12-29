"""Одна запись на обращение после первой правки сотрудником."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import SCHEMA


class SupportTicket(Base):
    __tablename__ = "support_ticket"
    __table_args__ = (
        CheckConstraint("status IN ('new','in_progress','waiting','resolved')", name="ck_support_status"),
        CheckConstraint("priority IN ('low','normal','high','urgent')", name="ck_support_priority"),
        CheckConstraint("version > 0", name="ck_support_version"),
        Index("ix_support_assignee", "assignee_id"),
        {"schema": SCHEMA},
    )

    feedback_id: Mapped[int] = mapped_column(
        ForeignKey(f"{SCHEMA}.feedback.id", ondelete="CASCADE"), primary_key=True, autoincrement=False)
    status: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(12))
    assignee_id: Mapped[int | None] = mapped_column(ForeignKey(f"{SCHEMA}.user.id", ondelete="SET NULL"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    version: Mapped[int]
