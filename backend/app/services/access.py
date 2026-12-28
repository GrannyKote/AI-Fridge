from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import update
from ..config import settings
from ..models import UserGroup


def start(session, groups):
    if not settings.commercial_access or settings.is_demo:
        return
    now = datetime.now(timezone.utc)
    ids = [g.id for g in groups if g.data_mode == "real"]
    if ids:
        session.execute(update(UserGroup).where(
            UserGroup.id.in_(ids), UserGroup.trial_start_at.is_(None)
        ).values(trial_start_at=now, trial_end_at=now + timedelta(hours=168)))


def decision(group, now):
    if group.data_mode != "real" or not settings.commercial_access:
        return "free"
    if group.trial_start_at and group.trial_start_at <= now < group.trial_end_at:
        return "trial"
    if group.access_source == "RESEARCH":
        first = group.research_first_cycle
        if (first and group.trial_start_at and group.trial_start_at <= first < group.trial_end_at
                and first <= now < first + timedelta(hours=336)):
            return "research"
        return "research_ended"
    if group.paid_until and now < group.paid_until:
        return "paid"
    return "manual"


def require_calculation(session, group_id):
    if not settings.commercial_access:
        return
    state = decision(session.get(UserGroup, group_id), datetime.now(timezone.utc))
    if state == "research_ended":
        raise HTTPException(403, "Период исследования завершён. Доступен ручной ввод.")
    if state == "manual":
        raise HTTPException(403, "Для нового расчёта требуется подписка. Ручной ввод остаётся доступным.")
