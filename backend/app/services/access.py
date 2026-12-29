from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import update
from ..config import settings
from ..models import UserGroup

FIRST_WINDOW = timedelta(hours=168)
SECOND_WINDOW = timedelta(hours=336)


def _utc(stamp):
    # PostgreSQL returns aware instants. SQLite drops the offset of UTC values.
    return stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def start(session, groups):
    if not settings.commercial_access or settings.is_demo:
        return
    now = datetime.now(timezone.utc)
    # Ordinary login loads every membership, not just the chosen profile.
    # It must never count as entry to a research cohort.
    ids = [g.id for g in groups if g.data_mode == "real" and g.access_source != "RESEARCH"]
    if ids:
        session.execute(update(UserGroup).where(
            UserGroup.id.in_(ids), UserGroup.trial_start_at.is_(None),
            UserGroup.access_source != "RESEARCH",
        ).values(trial_start_at=now, trial_end_at=now + FIRST_WINDOW))


def start_research(group, now):
    """Called only by explicit pilot entry after consent checks and row lock.

    The caller commits these timestamps alongside the research start event.
    The database keeps the 168 h invariant; any extension is derived from T1.
    """
    if (settings.is_demo or group.data_mode != "real" or group.access_source != "RESEARCH"
            or group.pilot_withdrawn):
        raise HTTPException(403, "Исследовательский вход недоступен для этой семьи.")
    if group.trial_start_at is not None:
        return _utc(group.trial_start_at)
    if group.trial_end_at is not None or group.research_first_cycle is not None:
        raise HTTPException(409, "Проверьте даты исследовательского профиля.")
    group.trial_start_at = _utc(now)
    group.trial_end_at = group.trial_start_at + FIRST_WINDOW
    return group.trial_start_at


def decision(group, now):
    if group.data_mode != "real":
        return "free"
    now = _utc(now)
    if group.access_source == "RESEARCH":
        if group.pilot_withdrawn or settings.is_demo:
            return "research_ended"
        if group.trial_start_at is None or now < _utc(group.trial_start_at):
            return "research_pending"
        start_at = _utc(group.trial_start_at)
        # Both pilot endpoints are inclusive, unlike the commercial trial.
        deadline = start_at + FIRST_WINDOW
        first = group.research_first_cycle
        if first is not None and start_at <= _utc(first) <= deadline:
            deadline = _utc(first) + SECOND_WINDOW
        return "research" if now <= deadline else "research_ended"
    if not settings.commercial_access:
        return "free"
    if (group.trial_start_at and group.trial_end_at
            and _utc(group.trial_start_at) <= now < _utc(group.trial_end_at)):
        return "trial"
    if group.paid_until and now < _utc(group.paid_until):
        return "paid"
    return "manual"


def require_calculation(session, group_id):
    state = decision(session.get(UserGroup, group_id), datetime.now(timezone.utc))
    if state == "research_pending":
        raise HTTPException(403, "Сначала подтвердите условия и начните исследование в настройках.")
    if state == "research_ended":
        raise HTTPException(403, "Период исследования завершён. Доступен ручной ввод.")
    if state == "manual":
        raise HTTPException(403, "Для нового расчёта требуется подписка. Ручной ввод остаётся доступным.")
