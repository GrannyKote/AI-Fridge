"""План питания не меняет остаток. Списываются только подтверждённые порции."""
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ServingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    total_g: int | None = Field(None, strict=True, gt=0, le=1000000)
    serving_g: int | None = Field(None, strict=True, gt=0, le=100000)
    daily: int = Field(1, strict=True, ge=1, le=1000)
    slot: Literal["Завтрак", "Обед", "Ужин", "Перекус", "Любое время"] = "Любое время"

    @model_validator(mode="after")
    def paired(self):
        if (self.total_g is None) != (self.serving_g is None):
            raise ValueError("Нужны вес блюда и вес одной порции")
        if self.total_g and self.count(0) > 1000:
            raise ValueError("Максимум 1000 порций")
        return self

    def count(self, fallback):
        if not self.total_g:
            return fallback
        return (self.total_g + self.serving_g - 1) // self.serving_g

    def stock(self, count, until, now):
        if count and (not until or until < now.date()):
            raise HTTPException(422, "Укажите срок годности не раньше сегодняшней даты")
        if self.count(count) != count:
            raise HTTPException(422, "Проверьте вес и число порций")
        return dict(remaining=count, remaining_g=self.total_g, serving_g=self.serving_g,
                    daily=self.daily, slot=self.slot, best_before=until.isoformat() if count else None,
                    start_day=now.date().isoformat(), initial=count, changes=[])


class Prepared(ServingPlan):
    name: str = Field(min_length=1, max_length=120)
    total_g: int = Field(strict=True, gt=0, le=1000000)
    serving_g: int = Field(strict=True, gt=0, le=100000)
    best_before: date


class PortionChange(ServingPlan):
    version: int = Field(strict=True, gt=0)
    action: Literal["count", "eat", "discard"]
    amount: int = Field(strict=True, ge=0, le=1000)
    best_before: date | None = None


def adjust(stock, body, now, user_id):
    left = stock.get("remaining")
    event = dict(action=body.action, amount=body.amount, at=now.isoformat(), user_id=user_id)
    if body.action == "count":
        if body.amount and stock.get("remaining_g") and not body.total_g:
            raise HTTPException(422, "Укажите оставшийся вес и размер порции")
        updated = body.stock(body.amount, body.best_before, now)
    else:
        if (body.best_before or body.model_fields_set - {"version", "action", "amount", "best_before"} or left is None
                or not 0 < body.amount <= left):
            raise HTTPException(422, "Проверьте количество оставшихся порций")
        if body.action == "eat" and (stock.get("best_before") or "") < now.date().isoformat():
            raise HTTPException(409, "Срок неизвестен или уже прошёл")
        updated = dict(stock, remaining=left - body.amount)
        if stock.get("remaining_g"):
            event["grams"] = min(stock["remaining_g"], body.amount * stock["serving_g"])
            updated["remaining_g"] -= event["grams"]
    updated["changes"] = [*stock.get("changes", []), event]
    return updated
