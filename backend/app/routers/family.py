from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, PositiveInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import current_user_id, require_group_member
from ..family_models import (
    FamilyInvitation, FamilyOwner, FamilyProfile, PurchaseAssignee,
    family_members, member_ids, owner_id,
)
from ..models import User, UserGroup, UserGroupUser
from ..schemas import GroupOut
from ..services.shopping import _open_purchase
from ..services.users import list_groups


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/api", tags=["family"], dependencies=[Depends(no_store)])
family = APIRouter(prefix="/groups/{group_id}/family", dependencies=[Depends(require_group_member)])
DB = Annotated[Session, Depends(get_session)]
Account = Annotated[int, Depends(current_user_id)]
ALLERGENS = (
    "арахис", "глютен", "горчица", "кунжут", "молоко", "орехи",
    "ракообразные", "рыба", "сельдерей", "соя", "сульфиты", "яйца",
)


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class InvitationCode(Payload):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{22}$")


class Join(InvitationCode):
    group_id: PositiveInt


class Assignment(Payload):
    purchase_id: PositiveInt
    assignee_id: PositiveInt | None


class Preferences(Payload):
    preferences: list[str] = Field(max_length=40)
    exclusions: list[str] = Field(max_length=40)
    allergens: list[str] = Field(max_length=len(ALLERGENS))

    @field_validator("preferences", "exclusions", "allergens")
    @classmethod
    def labels(cls, values, info):
        result = {}
        for item in values:
            label = " ".join(item.split())
            key = label.casefold()
            if not label or len(label) > 80 or not label.isprintable() or "," in label:
                raise ValueError("Укажите названия до 80 символов без запятых")
            if info.field_name == "allergens":
                if key not in ALLERGENS:
                    raise ValueError("Выберите аллерген из списка")
                label = key
            result.setdefault(key, label)
        return list(result.values())


def now():
    return datetime.now(timezone.utc)


def active_invitations(group_id: int):
    return select(FamilyInvitation).where(
        FamilyInvitation.group_id == group_id,
        FamilyInvitation.expires_at > now(),
        FamilyInvitation.revoked_at.is_(None),
        FamilyInvitation.accepted_by.is_(None),
    )


def lock_group(session: Session, group_id: int):
    group = session.scalar(select(UserGroup).where(UserGroup.id == group_id).with_for_update())
    if not group:
        raise HTTPException(404, "Семья не найдена")
    return group


def require_owner(session: Session, group_id: int, user_id: int):
    lock_group(session, group_id)
    ids = member_ids(session, group_id)
    if owner_id(session, group_id, ids) != user_id:
        raise HTTPException(403, "Нужны права владельца семьи")
    return ids


@router.get("/families", response_model=list[GroupOut])
def groups(session: DB, user_id: Account):
    return list({g.id: g for g in list_groups(session, user_id)}.values())


@family.get("")
def details(group_id: int, session: DB, user_id: Account):
    members = family_members(session, group_id)
    invitations = []
    if any(m["user_id"] == user_id and m["role"] == "owner" for m in members):
        rows = session.scalars(active_invitations(group_id).order_by(FamilyInvitation.id.desc()))
        invitations = [{"id": row.id, "expires_at": row.expires_at} for row in rows]
    purchase = _open_purchase(session, group_id)
    current = None
    if purchase:
        assignee = session.get(PurchaseAssignee, (group_id, purchase.id))
        ids = {m["user_id"] for m in members}
        current = {"id": purchase.id, "assignee_id":
                   assignee.user_id if assignee and assignee.user_id in ids else None}
    return dict(group_id=group_id, members=members, purchase=current, invitations=invitations,
                allergen_options=ALLERGENS)


@family.post("/invitations", status_code=201)
def invite(group_id: int, session: DB, user_id: Account):
    require_owner(session, group_id, user_id)
    if session.get(UserGroup, group_id).access_source == "RESEARCH":
        raise HTTPException(403, "В исследовательский профиль нельзя приглашать других участников.")
    if not session.get(FamilyOwner, group_id):
        session.add(FamilyOwner(group_id=group_id, user_id=user_id))
    if len(session.scalars(active_invitations(group_id).limit(10)).all()) >= 10:
        raise HTTPException(409, "Отзовите одно из десяти действующих приглашений")
    code = token_urlsafe(16)
    row = FamilyInvitation(group_id=group_id, created_by=user_id,
                           digest=sha256(code.encode()).hexdigest(),
                           expires_at=now() + timedelta(hours=24))
    session.add(row)
    session.commit()
    return {"code": code, "id": row.id, "expires_at": row.expires_at}


@family.delete("/invitations/{invitation_id}", status_code=204)
def revoke(group_id: int, invitation_id: int, session: DB, user_id: Account):
    require_owner(session, group_id, user_id)
    row = session.scalar(active_invitations(group_id).where(
        FamilyInvitation.id == invitation_id
    ).with_for_update())
    if not row:
        raise HTTPException(404, "Приглашение уже недействительно")
    row.revoked_at = now()
    session.commit()


def valid_invite(session: Session, code: str, user_id: int, expected_group: int | None = None):
    digest = sha256(code.encode()).hexdigest()
    invalid = HTTPException(404, "Приглашение недействительно или срок истёк")
    group_id = session.scalar(select(FamilyInvitation.group_id).where(
        FamilyInvitation.digest == digest
    ))
    if not group_id or (expected_group is not None and group_id != expected_group):
        raise invalid
    # Все изменения проходят через одну блокировку группы. После ожидания
    # перечитываем срок, однократность кода, владельца и членство пользователя.
    group = lock_group(session, group_id)
    if group.access_source == "RESEARCH":
        raise invalid
    row = session.scalar(active_invitations(group_id).where(
        FamilyInvitation.digest == digest
    ).with_for_update())
    ids = member_ids(session, group_id)
    if not row or owner_id(session, group_id, ids) != row.created_by:
        raise invalid
    if user_id in ids:
        raise HTTPException(409, "Вы уже состоите в этой семье")
    if not session.get(User, user_id):
        raise HTTPException(401, "Нужен вход в приложение")
    return group, row


@router.post("/families/preview")
def preview(body: InvitationCode, session: DB, user_id: Account):
    group, row = valid_invite(session, body.code, user_id)
    return {"group_id": group.id, "name": group.name, "expires_at": row.expires_at,
            "invited_by": session.get(User, row.created_by).login}


@router.post("/families/join", response_model=list[GroupOut])
def join(body: Join, session: DB, user_id: Account):
    group, row = valid_invite(session, body.code, user_id, body.group_id)
    row.accepted_by = user_id
    session.add(UserGroupUser(id_user=user_id, id_user_group=group.id))
    session.commit()
    return groups(session, user_id)


@family.put("/preferences")
def preferences(group_id: int, body: Preferences, session: DB, user_id: Account):
    lock_group(session, group_id)
    if user_id not in member_ids(session, group_id):
        raise HTTPException(403, "Нет доступа к группе")
    session.merge(FamilyProfile(group_id=group_id, user_id=user_id, **body.model_dump()))
    session.commit()
    return body


@family.put("/assignee")
def assign(group_id: int, body: Assignment, session: DB, user_id: Account):
    ids = require_owner(session, group_id, user_id)
    purchase = _open_purchase(session, group_id, lock=True)
    if not purchase or purchase.id != body.purchase_id:
        raise HTTPException(409, "Закупка изменилась. Обновите данные семьи")
    if body.assignee_id is None:
        row = session.get(PurchaseAssignee, (group_id, purchase.id))
        if row:
            session.delete(row)
    elif body.assignee_id in ids:
        session.merge(PurchaseAssignee(group_id=group_id, purchase_id=purchase.id,
                                       user_id=body.assignee_id))
    else:
        raise HTTPException(422, "Выберите участника этой семьи")
    session.commit()
    return {"id": purchase.id, "assignee_id": body.assignee_id}


router.include_router(family)
