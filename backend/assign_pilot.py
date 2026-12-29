"""Operator-only preassignment, not participant consent or a research start.

Default: validate and roll back. To persist, the operator must pass both
--apply and --confirm-screening after independently checking eligibility.
"""
import argparse
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.family_models import FamilyInvitation, member_ids
from app.models import CreatedUser, User, UserGroup, UserGroupUser
from app.services.pilot import empty_family, pilot_enabled


def assign(session, group_id, *, wave, build, now, apply=False):
    """Validate and stage in the caller's transaction. Never commit here."""
    if (not pilot_enabled() or settings.is_demo or wave != settings.pilot_wave
            or build != settings.pilot_build):
        raise ValueError("Проверьте допуск к пилоту, волну, сборку и условия участия.")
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
    session.flush()


def main():
    parser = argparse.ArgumentParser(description="Проверить назначение пустого профиля в пилот.")
    parser.add_argument("--group-id", type=int, required=True)
    parser.add_argument("--wave", required=True, choices=("dry_run", "preliminary", "main"))
    parser.add_argument("--build", required=True)
    parser.add_argument("--apply", action="store_true", help="Сохранить назначение.")
    parser.add_argument("--confirm-screening", action="store_true",
                        help="Проверены критерии отбора, отсутствие дублей и полномочия оператора.")
    args = parser.parse_args()
    if args.apply and not args.confirm_screening:
        parser.error("Для назначения необходимо подтвердить проверку критериев отбора.")
    with SessionLocal() as session:
        try:
            assign(session, args.group_id, wave=args.wave, build=args.build,
                   now=datetime.now(timezone.utc), apply=args.apply)
        except ValueError as error:
            parser.error(str(error))
        if args.apply:
            session.commit()
            print("Профиль назначен. Согласие и первый исследовательский вход ещё не зарегистрированы.")
        else:
            session.rollback()
            print("Проверка пройдена. Изменения не сохранены.")


if __name__ == "__main__":
    main()
