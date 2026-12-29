"""Self-service consent and verification; no client event ingestion or personal admin feed."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from ..dependencies import current_admin_id, require_group_member
from ..models import UserGroup
from ..services import pilot
from .family import Account, DB, no_store

router = APIRouter(prefix="/api", tags=["pilot"], dependencies=[Depends(no_store)])
family = APIRouter(prefix="/groups/{group_id}/pilot", dependencies=[Depends(require_group_member)])


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Consent(Empty):
    accepted: bool
    eligible: bool
    version: str = Field(min_length=1, max_length=80)
    terms_digest: str = Field(pattern="^[a-f0-9]{64}$")


class Confirmation(Empty):
    cycle_id: int = Field(gt=0, le=2147483647)
    confirmed_main: bool
    new_plan: bool
    assistance: Literal["none", "technical", "guided", "unknown"]


@family.get("")
def status(group_id: int, session: DB, user_id: Account):
    return pilot.status(session, session.get(UserGroup, group_id), user_id)


@family.post("/consent")
def consent(group_id: int, body: Consent, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "consent", body)


@family.post("/start")
def start(group_id: int, body: Empty, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "start")


@family.post("/withdraw")
def withdraw(group_id: int, body: Empty, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "withdraw")


@family.post("/confirm")
def confirm(group_id: int, body: Confirmation, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "confirm", body)


@router.get("/admin/pilot", dependencies=[Depends(current_admin_id)])
def aggregates(session: DB):
    return pilot.cohorts(session)


router.include_router(family)
