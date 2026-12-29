"""План питания не меняет остаток. Списываются только подтверждённые порции."""
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

Slot = Literal["Завтрак", "Обед", "Ужин", "Перекус", "Любое время"]


class Allocation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: int = Field(strict=True, gt=0)
    daily: int = Field(strict=True, ge=1, le=1000)
    slot: Slot


class ServingPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    total_g: int | None = Field(None, strict=True, gt=0, le=1000000)
    serving_g: int | None = Field(None, strict=True, gt=0, le=100000)
    daily: int = Field(1, strict=True, ge=1, le=1000)
    slot: Slot = "Любое время"
    allocations: list[Allocation] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def paired(self):
        if (self.total_g is None) != (self.serving_g is None):
            raise ValueError("Нужны вес блюда и вес одной порции")
        if self.total_g and self.count(0) > 1000:
            raise ValueError("Максимум 1000 порций")
        if len({part.user_id for part in self.allocations}) != len(self.allocations):
            raise ValueError("Выберите каждого члена семьи только один раз")
        if self.allocations and sum(part.daily for part in self.allocations) != self.daily:
            raise ValueError("Сумма личных порций должна совпадать с общим планом на день")
        return self

    def count(self, fallback):
        if not self.total_g:
            return fallback
        return (self.total_g + self.serving_g - 1) // self.serving_g

    def stock(self, count, until, now, *, existing=False):
        if count and not until:
            raise HTTPException(422, "Укажите срок годности")
        if count and not existing and until < now.date():
            raise HTTPException(422, "Укажите срок годности не раньше сегодняшней даты")
        if self.count(count) != count:
            raise HTTPException(422, "Проверьте вес и число порций")
        return dict(remaining=count, remaining_g=self.total_g, serving_g=self.serving_g,
                    daily=self.daily, slot=self.slot, best_before=until.isoformat() if count else None,
                    allocations=[part.model_dump() for part in self.allocations],
                    start_day=now.date().isoformat(), initial=count, changes=[])


class Prepared(ServingPlan):
    name: str = Field(min_length=1, max_length=120)
    operation_id: str | None = Field(None, pattern=r"^[a-zA-Z0-9_-]{16,80}$")
    total_g: int = Field(strict=True, gt=0, le=1000000)
    serving_g: int = Field(strict=True, gt=0, le=100000)
    best_before: date


class PortionChange(ServingPlan):
    version: int = Field(strict=True, gt=0)
    action: Literal["count", "eat", "discard"]
    amount: int = Field(strict=True, ge=0, le=1000)
    best_before: date | None = None
    eat_for: int | None = Field(None, strict=True, gt=0)
    saved_by_reminder: bool = Field(False, strict=True)

    @model_validator(mode="after")
    def check_eating_fields(self):
        if self.action != "eat" and self.eat_for is not None:
            raise ValueError("Указать, кто съел порции, можно только при приёме пищи")
        if self.action != "eat" and self.saved_by_reminder:
            raise ValueError("Отметить напоминание можно только при приёме пищи")
        return self


def adjust(stock, body, now, user_id):
    left = stock.get("remaining")
    event = dict(action=body.action, amount=body.amount, at=now.isoformat(), user_id=user_id)
    if body.action == "count":
        if body.amount and stock.get("remaining_g") and not body.total_g:
            raise HTTPException(422, "Укажите оставшийся вес и размер порции")
        updated = body.stock(body.amount, body.best_before, now, existing=True)
        # Старый клиент меняет остаток, но не должен снимать личные назначения.
        if "allocations" not in body.model_fields_set and stock.get("allocations"):
            if "daily" in body.model_fields_set and body.daily != stock["daily"]:
                raise HTTPException(422, "Измените личные порции вместе с общим планом")
            updated.update(allocations=stock["allocations"], daily=stock["daily"])
            if "slot" not in body.model_fields_set:
                updated["slot"] = stock["slot"]
    else:
        allowed = {"version", "action", "amount", "best_before", "saved_by_reminder", "eat_for"}
        if (body.best_before or body.model_fields_set - allowed or left is None
                or not 0 < body.amount <= left):
            raise HTTPException(422, "Проверьте количество оставшихся порций")
        event.update(best_before=stock.get("best_before"), grams=None)
        if body.action == "eat":
            if stock.get("allocations") and body.eat_for not in {p["user_id"] for p in stock["allocations"]}:
                raise HTTPException(422, "Выберите участника личного плана")
            # Срок влияет на рекомендации, но не запрещает записать факт приёма пищи.
            if not event["best_before"]:
                raise HTTPException(409, "Срок неизвестен. Уточните дату в карточке блюда")
            if body.saved_by_reminder and (date.fromisoformat(event["best_before"]) - now.date()).days not in (0, 1):
                raise HTTPException(422, "Срок годности должен истекать сегодня или завтра")
            event.update(eat_for=body.eat_for, saved_by_reminder=body.saved_by_reminder)
        updated = dict(stock, remaining=left - body.amount)
        if stock.get("remaining_g"):
            event["grams"] = min(stock["remaining_g"], body.amount * stock["serving_g"])
            updated["remaining_g"] -= event["grams"]
    updated["changes"] = [*stock.get("changes", []), event]
    return updated
