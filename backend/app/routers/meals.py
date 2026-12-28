"""Календарное время задаётся в местном времени семьи."""
from datetime import date, datetime, time, timezone
from hashlib import sha256
import json
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, model_validator
from typing import Literal
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import require_group_member
from ..models import Meal, StockReview
from ..services import pantry

router = APIRouter(prefix="/api/groups/{group_id}/meals", tags=["meals"],
                   dependencies=[Depends(require_group_member)])


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    unit: Literal["г", "мл", "шт"]
    state: Literal["confirmed", "unknown", "stale"]
    amount: float | None = Field(default=None, ge=0, le=1e12, allow_inf_nan=False)
    best_before: date | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.amount is not None) != (self.state == "confirmed"):
            raise ValueError("Количество нужно только для подтверждённого остатка")
        if not self.amount and self.best_before:
            raise ValueError("Укажите срок только при наличии запаса")
        return self


def stock_index(session, group_id):
    result = {}
    for r in pantry.list_products(session, group_id):
        key = " ".join(r["product_name"].lower().split())
        result.setdefault(key, []).append((r["id"], r["unit"], str(r["remaining"]),
                                            str(r["best_before"]), r["id_product"]))
    return {k: sha256(json.dumps(v).encode()).hexdigest() for k, v in result.items()}


def review_view(row, index):
    key = " ".join(row.detail["name"].lower().split())
    return dict(id=row.id, checked_at=row.checked_at, **row.detail,
                changed=row.stock_snapshot != index.get(key, ""))


@router.get("/reviews")
def reviews(group_id: int, session: Session = Depends(get_session)):
    index = stock_index(session, group_id)
    return [review_view(r, index) for r in session.scalars(select(StockReview).where(
        StockReview.group_id == group_id).order_by(StockReview.id.desc()))]


@router.post("/reviews", status_code=201)
def review(group_id: int, body: Review, session: Session = Depends(get_session)):
    index = stock_index(session, group_id)
    key = " ".join(body.name.lower().split())
    row = StockReview(group_id=group_id, checked_at=datetime.now(timezone.utc),
                      detail=body.model_dump(mode="json"), stock_snapshot=index.get(key, ""))
    session.add(row)
    session.commit()
    return review_view(row, index)


class Ingredient(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    amount: float | None = Field(default=None, gt=0, le=1e9, allow_inf_nan=False)
    unit: Literal["г", "кг", "мл", "л", "шт"]


class Plan(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    portions: int = Field(gt=0, le=1000, strict=True)
    planned_at: NaiveDatetime
    ingredients: list[Ingredient] = Field(default_factory=list, max_length=150)
    base_portions: int | None = Field(default=None, gt=0, le=1000, strict=True)
    save_recipe: bool = False

    @model_validator(mode="after")
    def validate_recipe(self):
        if self.save_recipe and not self.ingredients:
            raise ValueError("Для рецепта нужны ингредиенты")
        return self

    def snapshot(self):
        data = self.model_dump(mode="json", exclude={"save_recipe"})
        data["base_portions"] = self.base_portions or self.portions
        return data


def view(row):
    data = row.current
    amounts = [None if i["amount"] is None else
               i["amount"] * data["portions"] / data["base_portions"]
               for i in data.get("ingredients", [])]
    return dict(id=row.id, version=row.version, cancelled=row.cancelled,
                original=row.original, amounts=amounts, **data)


@router.get("/recipes")
def recipes(group_id: int, session: Session = Depends(get_session)):
    rows = session.execute(select(Meal.id, Meal.recipe).where(
        Meal.group_id == group_id, Meal.recipe.is_not(None)).order_by(Meal.id.desc()))
    return [dict(meal_id=key, **recipe) for key, recipe in rows if recipe]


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
    data = body.snapshot()
    row = Meal(group_id=group_id, planned_at=body.planned_at, original=data,
               current=data, version=1, cancelled=False,
               recipe=data if body.save_recipe else None)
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
    row.current = body.snapshot()
    if body.save_recipe:
        if row.recipe:
            raise HTTPException(409, "Рецепт уже сохранён. Создайте новое блюдо для другой версии")
        row.recipe = row.current
    row.planned_at = body.planned_at
    session.commit()
    return view(row)


@router.post("/{meal_id}/cancel")
def cancel(group_id: int, meal_id: int, version: int, session: Session = Depends(get_session)):
    row = locked(session, group_id, meal_id, version)
    row.cancelled = True
    session.commit()
    return view(row)
