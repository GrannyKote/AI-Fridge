"""Только чтение; отчёт доступен всем участникам своей семьи."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import require_group_member
from ..services.insights import report
from ..services.meal_progress import progress
from .family import no_store

router = APIRouter(prefix="/api", tags=["insights"],
                   dependencies=[Depends(require_group_member), Depends(no_store)])


@router.get("/groups/{group_id}/insights")
def insights(group_id: int, start: date, end: date, session: Session = Depends(get_session)) -> dict:
    """Даты включительно по Москве. Суммы в рублях, missing — число строк без цены."""
    days = (end - start).days + 1
    # Нужен запас для предыдущего периода, границы недели и перевода часовых поясов.
    if not 1 <= days <= 366 or start.year < 3 or end.year == date.max.year:
        raise HTTPException(422, "Выберите допустимый период от одного до 366 дней")
    return report(session, group_id, start, end)


@router.get("/groups/{group_id}/insights/meals")
def meal_progress(group_id: int, day: date | None = None,
                  session: Session = Depends(get_session)) -> dict:
    """Неделя по дню плана, потребление по дню отметки, риск по остатку на сегодня."""
    if day and not 2 <= day.year <= 9998:
        raise HTTPException(422, "Проверьте дату недели")
    return progress(session, group_id, day)
