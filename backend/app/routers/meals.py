"""Календарное время задаётся в местном времени семьи."""
from datetime import date, datetime, time
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import require_group_member
from ..models import Meal

router = APIRouter(prefix="/api/groups/{group_id}/meals", tags=["meals"],
                   dependencies=[Depends(require_group_member)])


class Plan(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    portions: int = Field(gt=0, le=1000, strict=True)
    planned_at: NaiveDatetime


def view(row):
    return dict(id=row.id, version=row.version, cancelled=row.cancelled,
                original=row.original, **row.current)


@router.get("")
def period(group_id: int, start: date, end: date, session: Session = Depends(get_session)):
    if not 0 <= (end - start).days <= 365:
        raise HTTPException(422, "Выберите период от одного до 366 дней")
    query = select(Meal).where(Meal.group_id == group_id,
        Meal.planned_at >= datetime.combine(start, time.min),
        Meal.planned_at <= datetime.combine(end, time.max)).order_by(Meal.planned_at, Meal.id)
    return [view(row) for row in session.scalars(query)]


@router.post("", status_code=201)
def create(group_id: int, body: Plan, session: Session = Depends(get_session)):
    data = body.model_dump(mode="json")
    row = Meal(group_id=group_id, planned_at=body.planned_at, original=data,
               current=data, version=1, cancelled=False)
    session.add(row)
    session.commit()
    return view(row)


def locked(session, group_id, meal_id, version):
    row = session.scalar(select(Meal).where(
        Meal.group_id == group_id, Meal.id == meal_id).with_for_update())
    if not row:
        raise HTTPException(404, "Блюдо не найдено")
    if row.version != version or row.cancelled:
        raise HTTPException(409, "План изменён. Обновите календарь")
    row.version += 1
    return row


@router.put("/{meal_id}")
def change(group_id: int, meal_id: int, version: int, body: Plan,
           session: Session = Depends(get_session)):
    row = locked(session, group_id, meal_id, version)
    row.current = body.model_dump(mode="json")
    row.planned_at = body.planned_at
    session.commit()
    return view(row)


@router.post("/{meal_id}/cancel")
def cancel(group_id: int, meal_id: int, version: int, session: Session = Depends(get_session)):
    row = locked(session, group_id, meal_id, version)
    row.cancelled = True
    session.commit()
    return view(row)
