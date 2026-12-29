"""Указатель публикации и неизменяемые после публикации снимки общего каталога."""
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Identity, JSON, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base
from .models import SCHEMA


class DishWorkspace(Base):
    __tablename__ = "dish_workspace"
    __table_args__ = (CheckConstraint("published >= 0 AND revision > 0"), {"schema": SCHEMA})
    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    published: Mapped[int]
    revision: Mapped[int]


class DishVersion(Base):
    __tablename__ = "dish_version"
    __table_args__ = (CheckConstraint("version > 0 AND stage IN ('draft','review','published')"),
                      {"schema": SCHEMA})
    dish_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.dish_workspace.id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    stage: Mapped[str] = mapped_column(String(12))
    content: Mapped[dict] = mapped_column(JSON)
    photo: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
