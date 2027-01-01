"""Self-service consent and verification; no client event ingestion or personal admin feed."""
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..dependencies import require_group_member
from ..models import UserGroup
from ..services import pilot, pilot_documents
from .family import Account, DB, no_store

router = APIRouter(prefix="/api", tags=["pilot"], dependencies=[Depends(no_store)])
family = APIRouter(prefix="/groups/{group_id}/pilot", dependencies=[Depends(require_group_member)])


class Empty(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


@router.get("/pilot/documents")
def public_documents():
    enabled = pilot.pilot_enabled()
    mode = ("dry_run" if pilot.settings.pilot_wave == "dry_run" else "live") if enabled else "disabled"
    return {**pilot_documents.bundle(public=True), "mode": mode}


Option = Literal["F1", "V1", "M1", "M2", "M3"]


class Revocation(Empty):
    code: Option


class Consent(Empty):
    accepted: bool
    eligible: bool
    research: bool
    optional: list[Option] = Field(max_length=5)
    version: str = Field(min_length=1, max_length=80)
    terms_digest: str = Field(pattern="^[a-f0-9]{64}$")

    @field_validator("optional")
    @classmethod
    def unique_codes(cls, codes):
        if len(codes) != len(set(codes)):
            raise ValueError("Разрешение указано повторно")
        return codes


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


@family.post("/revoke")
def revoke(group_id: int, body: Revocation, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "revoke", body)


@family.post("/withdraw")
def withdraw(group_id: int, body: Empty, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "withdraw")


@family.post("/confirm")
def confirm(group_id: int, body: Confirmation, session: DB, user_id: Account):
    return pilot.change(session, group_id, user_id, "confirm", body)


router.include_router(family)
