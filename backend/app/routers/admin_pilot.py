"""Owner-only recruitment for the configured rehearsal, not a live switch."""
from datetime import timezone
from hashlib import sha256

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..admin_access import AdminDB, admin_guard
from ..config import settings
from ..pilot_models import RecruitmentPlan
from ..services import pilot, pilot_ledger
from ..models import UserGroup
from ..services.pilot_assignment import assign, current_plan, require_open

router = APIRouter(prefix="/api/admin/pilot", dependencies=[admin_guard])
POLICY = {
    "admin_pilot_receipts": ("group", "group_id", None),
    "admin_pilot_status": ("pilot", None, None),
    "admin_pilot_plan": ("pilot", None, None),
    "admin_pilot_pause": ("pilot", None, None),
    "admin_pilot_resume": ("pilot", None, None),
    "admin_pilot_check": ("group", None, None),
    "admin_pilot_assign": ("group", None, None),
}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: str = Field(pattern="^[a-f0-9]{64}$")


class CreatePlan(Change):
    target_n: int = Field(ge=1, le=10000)


class Candidate(Change):
    group_id: int = Field(gt=0, le=2147483647)


class Admission(Candidate):
    confirm_screening: bool


def _status(plan):
    enabled = pilot.pilot_enabled()
    current = dict(wave=settings.pilot_wave, build=settings.pilot_build,
                   version=settings.pilot_version) if enabled else None
    writable = bool(enabled and settings.pilot_wave == "dry_run"
                    and (not plan or plan.terms_digest == pilot._terms()))
    # Bind a confirmation to this configuration and the exact observed state,
    # including pause/resume round trips and admissions through the CLI.
    stamp = (current, pilot._terms(), plan.generation if plan else None,
             plan.created_at.astimezone(timezone.utc).isoformat() if plan else None)
    return dict(current=current, writable=writable,
                revision=sha256(repr(stamp).encode()).hexdigest(),
                plan=dict(target_n=plan.target_n, assigned=plan.assigned,
                          paused=plan.paused) if plan else None)


def _locked(session, body, *, creating=False):
    if not pilot.pilot_enabled() or settings.pilot_wave != "dry_run":
        raise HTTPException(409, "Управление доступно только для настроенной репетиции.")
    plan = current_plan(session, lock=True)
    state = _status(plan)
    if not state["writable"] or state["revision"] != body.revision:
        raise HTTPException(409, "Параметры набора изменились. Обновите данные.")
    if creating and plan:
        raise HTTPException(409, "План уже зафиксирован.")
    if not creating and not plan:
        raise HTTPException(409, "Сначала зафиксируйте план.")
    return plan


@router.get("/receipts/{group_id}")
def admin_pilot_receipts(group_id: int, session: AdminDB):
    group = session.get(UserGroup, group_id)
    if (not group or settings.is_demo or group.access_source != "RESEARCH"
            or group.data_mode != "real"):
        raise HTTPException(404, "Журнал недоступен.")
    return pilot_ledger.receipt(session, group_id)


@router.get("/status")
def admin_pilot_status(session: AdminDB):
    return _status(current_plan(session) if pilot.pilot_enabled() else None)


@router.post("/plan")
def admin_pilot_plan(session: AdminDB, body: CreatePlan):
    _locked(session, body, creating=True)
    plan = RecruitmentPlan(wave=settings.pilot_wave, build=settings.pilot_build,
                           version=settings.pilot_version, terms_digest=pilot._terms(),
                           target_n=body.target_n, assigned=0, paused=False, generation=1,
                           created_at=pilot.now())
    session.add(plan)
    session.flush()
    return _status(plan)


def _toggle(session, body, paused):
    plan = _locked(session, body)
    if plan.paused == paused:
        raise HTTPException(409, "Набор уже в этом состоянии.")
    plan.paused = paused
    plan.generation += 1
    return _status(plan)


@router.post("/pause")
def admin_pilot_pause(session: AdminDB, body: Change):
    return _toggle(session, body, True)


@router.post("/resume")
def admin_pilot_resume(session: AdminDB, body: Change):
    return _toggle(session, body, False)


def _candidate(session, body, *, apply):
    session.info["audit"].object_id = body.group_id
    plan = _locked(session, body)
    try:
        require_open(plan)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    try:
        assign(session, body.group_id, wave=plan.wave, build=plan.build,
               now=pilot.now(), apply=apply)
    except ValueError as error:
        if apply:
            raise HTTPException(409, str(error)) from error
        return dict(eligible=False, reason=str(error))
    return _status(plan) if apply else dict(eligible=True, reason=None)


@router.post("/check")
def admin_pilot_check(session: AdminDB, body: Candidate):
    return _candidate(session, body, apply=False)


@router.post("/assign")
def admin_pilot_assign(session: AdminDB, body: Admission):
    if not body.confirm_screening:
        raise HTTPException(422, "Подтвердите проверку критериев отбора.")
    return _candidate(session, body, apply=True)
