"""Research-only rows. No free text from the household or copies of shopping data."""
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import SCHEMA


class RecruitmentPlan(Base):
    """Only aggregate admissions, never a second participant roster."""
    __tablename__ = "pilot_recruitment_plan"
    __table_args__ = {"schema": SCHEMA}
    wave: Mapped[str] = mapped_column(String(16), primary_key=True)
    build: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(80), primary_key=True)
    terms_digest: Mapped[str] = mapped_column(String(64))
    target_n: Mapped[int]
    assigned: Mapped[int]
    paused: Mapped[bool]
    generation: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class DocumentSet(Base):
    __tablename__ = "pilot_document_set"
    __table_args__ = (UniqueConstraint("wave", "build", "version", name="uq_pilot_doc_version"),
                      {"schema": SCHEMA})
    digest: Mapped[str] = mapped_column(String(64), primary_key=True)
    wave: Mapped[str] = mapped_column(String(16))
    build: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(80))
    documents: Mapped[list] = mapped_column(JSON)


class PilotDecision(Base):
    __tablename__ = "pilot_decision"
    __table_args__ = (UniqueConstraint("group_id", "code", "decision", name="uq_pilot_decision"),
                      {"schema": SCHEMA})
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id", ondelete="CASCADE"))
    bundle_digest: Mapped[str] = mapped_column(ForeignKey(f"{SCHEMA}.pilot_document_set.digest"))
    code: Mapped[str] = mapped_column(String(16))
    decision: Mapped[str] = mapped_column(String(16))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Enrollment(Base):
    __tablename__ = "pilot_enrollment"
    __table_args__ = {"schema": SCHEMA}
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"), unique=True)
    wave: Mapped[str] = mapped_column(String(16))
    build: Mapped[str] = mapped_column(String(80))
    version: Mapped[str] = mapped_column(String(80))
    terms_digest: Mapped[str] = mapped_column(String(64))
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PilotEvent(Base):
    __tablename__ = "pilot_event"
    __table_args__ = (UniqueConstraint("group_id", "kind", "source_id"), {"schema": SCHEMA})
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(
        ForeignKey(f"{SCHEMA}.pilot_enrollment.group_id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(24))
    source_id: Mapped[int]
    cycle_id: Mapped[int | None]
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    assistance: Mapped[str | None] = mapped_column(String(12))


class Withdrawals(Base):
    __tablename__ = "pilot_withdrawals"
    __table_args__ = {"schema": SCHEMA}
    wave: Mapped[str] = mapped_column(String(16), primary_key=True)
    build: Mapped[str] = mapped_column(String(80), primary_key=True)
    version: Mapped[str] = mapped_column(String(80), primary_key=True)
    started_count: Mapped[int]
