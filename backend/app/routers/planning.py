"""Общий месячный лимит и личный отзыв, не изменяющий список покупок."""
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import BigInteger, Column, Date, DateTime, Integer, String, Table, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from ..database import Base
from ..dependencies import require_group_member
from ..family_models import member_ids, owner_id
from ..models import SCHEMA, UserGroupProduct, UserGroupPurchaseProduct
from .family import Account, DB, no_store, require_owner

router = APIRouter(prefix="/api/groups/{group_id}", tags=["planning"],
                   dependencies=[Depends(require_group_member), Depends(no_store)])

budget = Table(
    "monthly_budget", Base.metadata,
    Column("group_id", Integer, primary_key=True),
    Column("month", Date, primary_key=True),
    Column("amount_kopecks", BigInteger),
    Column("version", Integer, nullable=False), schema=SCHEMA,
)
feedback = Table(
    "prediction_feedback", Base.metadata,
    Column("group_id", Integer, primary_key=True),
    Column("user_id", Integer, primary_key=True),
    Column("product_id", Integer, primary_key=True),
    Column("rating", String(16), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False), schema=SCHEMA,
)
Month = Annotated[str, Path(pattern=r"^[12][0-9]{3}-(0[1-9]|1[0-2])$")]


class BudgetChange(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    amount_kopecks: int | None = Field(gt=0, le=99_999_999_999)
    version: int = Field(ge=0, le=2_147_483_646)


class Opinion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: Literal["useful", "unneeded", "wrong_stock"] | None


def budget_state(group_id, month, session, can_edit):
    row = session.execute(select(budget).where(
        budget.c.group_id == group_id, budget.c.month == date.fromisoformat(month + "-01")
    )).first()
    return dict(month=month, can_edit=can_edit, amount_kopecks=row.amount_kopecks if row else None,
                version=row.version if row else 0)


@router.get("/budget/{month}")
def read_budget(group_id: int, month: Month, session: DB, user_id: Account):
    owner = owner_id(session, group_id, member_ids(session, group_id))
    return budget_state(group_id, month, session, user_id == owner)


@router.put("/budget/{month}")
def change_budget(group_id: int, month: Month, body: BudgetChange, session: DB, user_id: Account):
    # Блокировка семьи защищает и первое создание лимита. После сброса версия не обнуляется.
    require_owner(session, group_id, user_id)
    state = budget_state(group_id, month, session, True)
    if state["version"] != body.version:
        raise HTTPException(409, "Бюджет уже изменён. Обновите сумму и проверьте её перед сохранением.")
    if state["amount_kopecks"] != body.amount_kopecks:
        values = dict(amount_kopecks=body.amount_kopecks, version=body.version + 1)
        session.execute(insert(budget).values(
            group_id=group_id, month=date.fromisoformat(month + "-01"), **values
        ).on_conflict_do_update(index_elements=["group_id", "month"], set_=values))
        session.commit()
        state.update(values)
    return state


@router.get("/prediction-feedback")
def ratings(group_id: int, session: DB, user_id: Account):
    return dict(session.execute(select(feedback.c.product_id, feedback.c.rating).where(
        feedback.c.group_id == group_id, feedback.c.user_id == user_id
    )).all())


@router.put("/prediction-feedback/{product_id}")
def rate(group_id: int, product_id: Annotated[int, Path(gt=0, le=2_147_483_647)],
         body: Opinion, session: DB, user_id: Account):
    key = dict(group_id=group_id, user_id=user_id, product_id=product_id)
    if body.rating is None:
        session.execute(delete(feedback).filter_by(**key))
    else:
        if not any(session.scalar(select(table.id).where(
            table.id_user_group == group_id, table.id_product == product_id,
            table.is_deleted.is_not(True)
        ).limit(1)) is not None for table in (UserGroupProduct, UserGroupPurchaseProduct)):
            raise HTTPException(404, "Продукта нет в истории семьи")
        values = dict(rating=body.rating, updated_at=func.now())
        session.execute(insert(feedback).values(**key, **values).on_conflict_do_update(
            index_elements=list(key), set_=values))
    session.commit()
    return dict(product_id=product_id, rating=body.rating)
