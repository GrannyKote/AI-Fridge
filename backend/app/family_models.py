"""Права и вкусы принадлежат паре (семья, пользователь), не учётной записи."""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, JSON, String, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from .database import Base
from .models import SCHEMA, User, UserGroupUser


class FamilyOwner(Base):
    __tablename__ = "family_owner"
    __table_args__ = {"schema": SCHEMA}

    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))


class FamilyProfile(Base):
    __tablename__ = "family_profile"
    __table_args__ = {"schema": SCHEMA}

    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"), primary_key=True)
    preferences: Mapped[list[str]] = mapped_column(JSON)
    exclusions: Mapped[list[str]] = mapped_column(JSON)
    allergens: Mapped[list[str]] = mapped_column(JSON)


class FamilyInvitation(Base):
    __tablename__ = "family_invitation"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[int | None] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))


class PurchaseAssignee(Base):
    __tablename__ = "purchase_assignee"
    __table_args__ = (
        ForeignKeyConstraint(
            ["purchase_id", "group_id"],
            [f"{SCHEMA}.user_group_purchase.id", f"{SCHEMA}.user_group_purchase.id_user_group"],
            ondelete="CASCADE",
        ),
        {"schema": SCHEMA},
    )

    group_id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))


def member_ids(session: Session, group_id: int) -> set[int]:
    return set(session.scalars(select(UserGroupUser.id_user).where(
        UserGroupUser.id_user_group == group_id
    )))


def owner_id(session: Session, group_id: int, ids: set[int]) -> int | None:
    owner = session.get(FamilyOwner, group_id)
    if owner:
        return owner.user_id if owner.user_id in ids else None
    # У старых групп нет признака создателя. Не назначаем первого попавшегося.
    return next(iter(ids)) if len(ids) == 1 else None


def family_members(session: Session, group_id: int) -> list[dict]:
    """Вызывать после проверки доступа к group_id. Старые группы не требуют профилей."""
    ids = member_ids(session, group_id)
    owner = owner_id(session, group_id, ids)
    profiles = {p.user_id: p for p in session.scalars(
        select(FamilyProfile).where(FamilyProfile.group_id == group_id)
    )}
    users = session.scalars(select(User).where(User.id.in_(ids)).order_by(User.id))
    result = []
    for user in users:
        profile = profiles.get(user.id)
        result.append({
            "user_id": user.id,
            "login": user.login,
            "role": "owner" if user.id == owner else "member",
            "preferences": profile.preferences if profile else [],
            "exclusions": profile.exclusions if profile else [],
            "allergens": profile.allergens if profile else [],
        })
    return result
