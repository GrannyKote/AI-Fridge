"""Shared API/CLI admission gate. No consent or observation writes."""
from datetime import timedelta, timezone

from sqlalchemy import func, select

from app.config import settings
from app.pilot_models import RecruitmentPlan
from app.family_models import FamilyInvitation, member_ids
from app.models import CreatedUser, User, UserGroup, UserGroupUser
from app.services.pilot import _terms, empty_family, pilot_enabled


def current_plan(session, *, lock=False):
    if settings.pilot_wave != "dry_run":
        return None
    if lock and session.get_bind().dialect.name == "postgresql":
        # The plan may not exist yet: serialize creation even with a concurrent
        # legacy CLI admission. PostgreSQL releases this lock on commit/rollback.
        session.execute(select(func.pg_advisory_xact_lock(5601, 1)))
    return session.get(RecruitmentPlan, (settings.pilot_wave, settings.pilot_build,
                                         settings.pilot_version), populate_existing=lock)


def require_open(plan):
    if plan.terms_digest != _terms():
        raise ValueError("Изменились условия участия. Проверьте версию волны.")
    if plan.paused:
        raise ValueError("Набор приостановлен.")
    if plan.assigned >= plan.target_n:
        raise ValueError("Лимит назначений исчерпан.")


def assign(session, group_id, *, wave, build, now, apply=False):
    """Validate and stage in the caller's transaction. Never commit here."""
    if (not pilot_enabled() or settings.is_demo or wave != settings.pilot_wave
            or build != settings.pilot_build):
        raise ValueError("Проверьте допуск к пилоту, волну, сборку и условия участия.")
    plan = current_plan(session, lock=True)
    if plan:
        require_open(plan)
    group = session.scalar(select(UserGroup).where(UserGroup.id == group_id).with_for_update())
    if (not group or group.data_mode != "real" or group.access_source != "DIRECT"
            or group.paid_until or group.pilot_withdrawn or group.pilot_assigned_wave
            or group.research_first_cycle):
        raise ValueError("Нужна новая личная группа без подписки и предыдущего участия.")
    ids = member_ids(session, group_id)
    if len(ids) != 1:
        raise ValueError("Исследовательский профиль должен принадлежать одному участнику.")
    user = session.get(User, next(iter(ids)))
    if not user or user.is_admin or session.scalar(select(UserGroupUser.id).where(
            UserGroupUser.id_user == user.id, UserGroupUser.id_user_group != group_id).limit(1)):
        raise ValueError("Нужен отдельный профиль участника без других семей и прав администратора.")
    created = session.scalar(select(func.min(CreatedUser.date_time)).where(
        func.lower(CreatedUser.login) == user.login.lower()))
    if created:
        # Registration writes datetime.now().astimezone(). The in-memory
        # SQLite fixture returns that local wall time without an offset.
        created = created.astimezone(timezone.utc)
    if not created or not now - timedelta(days=7) <= created <= now:
        raise ValueError("Для назначения нужна регистрация за последние семь суток.")
    if (session.scalar(select(FamilyInvitation.id).where(FamilyInvitation.group_id == group_id).limit(1))
            or not empty_family(session, group_id)):
        raise ValueError("Нужна пустая группа без истории операций и приглашений.")
    if not apply:
        return
    group.access_source = "RESEARCH"
    group.pilot_assigned_wave = wave
    # Registration may have started an ordinary commercial trial. It is not
    # T0: the participant still has to consent and explicitly enter the pilot.
    group.trial_start_at = group.trial_end_at = None
    if plan:
        # A withdrawal must never re-open a slot or require a retained roster.
        plan.assigned += 1
        plan.generation += 1
    session.flush()
