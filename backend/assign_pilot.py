"""Operator-only preassignment, not participant consent or a research start.

Default: validate and roll back. To persist, the operator must pass both
--apply and --confirm-screening after independently checking eligibility.
"""
import argparse
from datetime import datetime, timezone

from app.database import SessionLocal
from app.services.pilot_assignment import assign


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
