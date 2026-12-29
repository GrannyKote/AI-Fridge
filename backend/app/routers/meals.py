"""Календарное время задаётся в местном времени семьи."""
import base64
from hashlib import sha256
from io import BytesIO
from PIL import Image
from datetime import date, datetime, time, timezone, timedelta
from zoneinfo import ZoneInfo
from ..models import StockAction
from ..services.plan_check import stock_index
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, model_validator
from typing import Literal
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import current_user_id, require_group_member
from ..family_models import member_ids
from decimal import Decimal
from ..models import DishTemplate, DishIngredient, Meal, StockReview, UserGroup, UserGroupProduct, UserGroupProductConsumption
from ..services import dish_cost, ledger, pantry, units
from ..services.nutrition import nutrition
from ..services.meal_progress import cooking_cost
from ..services import weekly, shopping
from ..services.servings import ServingPlan, Prepared, PortionChange, adjust

router = APIRouter(prefix="/api/groups/{group_id}/meals", tags=["meals"],
                   dependencies=[Depends(require_group_member)])


class Review(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    unit: Literal["г", "мл", "шт"]
    state: Literal["confirmed", "unknown", "stale"]
    amount: float | None = Field(default=None, ge=0, le=1e12, allow_inf_nan=False)
    threshold: float | None = Field(default=None, gt=0, le=1e9, allow_inf_nan=False)
    best_before: date | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.amount is not None) != (self.state == "confirmed"):
            raise ValueError("Количество нужно только для подтверждённого остатка")
        if not self.amount and self.best_before:
            raise ValueError("Укажите срок только при наличии запаса")
        return self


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
    template_id: int | None = Field(default=None, strict=True, gt=0, le=2147483647)
    cooking_days: int | None = Field(default=None, strict=True, ge=1, le=7)
    instructions: str | None = Field(default=None, max_length=4000)
    photo: str | None = Field(default=None, max_length=200000)

    @model_validator(mode="after")
    def validate_recipe(self):
        if self.save_recipe and not self.ingredients:
            raise ValueError("Для рецепта нужны ингредиенты")
        if self.photo is not None:
            prefix = "data:image/jpeg;base64,"
            try:
                if not self.photo.startswith(prefix):
                    raise ValueError
                raw = base64.b64decode(self.photo[len(prefix):], validate=True)
                with Image.open(BytesIO(raw), formats=["JPEG"]) as img:
                    if max(img.size) > 480:
                        raise ValueError
                    # Не сохранять метаданные и дополнительные байты загруженного файла.
                    clean = BytesIO()
                    img.convert("RGB").save(clean, format="JPEG", quality=74)
                    self.photo = prefix + base64.b64encode(clean.getvalue()).decode("ascii")
                    if len(self.photo) > 200000:
                        raise ValueError
            except (ValueError, OSError, Image.DecompressionBombError, SyntaxError) as exc:
                raise ValueError("Нужна миниатюра JPEG до 480 пикселей") from exc
        return self

    def snapshot(self):
        data = self.model_dump(mode="json", exclude={"save_recipe"})
        for field in ("instructions", "photo", "template_id", "cooking_days"):
            if not data[field]:
                data.pop(field)
        data["base_portions"] = self.base_portions or self.portions
        return data


def view(row):
    data = row.current
    amounts = [None if i["amount"] is None else
               i["amount"] * data["portions"] / data["base_portions"]
               for i in data.get("ingredients", [])]
    return dict(id=row.id, version=row.version, cancelled=row.cancelled, cooked=bool(row.consumption),
                prepared_only=bool(row.consumption and row.consumption.get("prepared_only")),
                original=row.original, amounts=amounts, **data)


@router.post("/week")
def week(group_id: int, body: weekly.Week, request: Request, session: Session = Depends(get_session),
         user_id: int = Depends(current_user_id)):
    try:
        result = weekly.process(session, group_id, user_id, body)
        request.state.list_changed = result["added"] > 0
        return result
    except shopping.OperationConflict as error:
        session.rollback()
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error


@router.get("/catalog")
def catalog(group_id: int, session: Session = Depends(get_session)):
    """Общие рецепты и оценка по ценам только текущей семьи."""
    dishes = {}
    prices = dish_cost.price_index(session, group_id)
    for d, item in session.execute(select(DishTemplate, DishIngredient)
            .join(DishIngredient, DishIngredient.dish_id == DishTemplate.id)
            .order_by(DishTemplate.id, DishIngredient.position)):
        row = dishes.setdefault(d.id, dict(id=d.id, name=d.name, category=d.category,
                                          minutes=d.minutes, difficulty=d.difficulty, steps=d.steps,
                                          base_portions=d.base_portions, ingredients=[]))
        row["ingredients"].append(dict(name=item.name, amount=float(item.amount), unit=item.unit))
    for row in dishes.values():
        row["nutrition"] = nutrition(row["ingredients"], row["base_portions"])
        row["cost"] = dish_cost.estimate(prices, row["ingredients"], row["base_portions"])
    return list(dishes.values())


@router.get("/history")
def cooking_history(group_id: int, start: date, end: date, session: Session = Depends(get_session)):
    if not 0 <= (end - start).days <= 365 or end == date.max:
        raise HTTPException(422, "Выберите период от одного до 366 дней")
    zone = ZoneInfo("Europe/Moscow")
    query = (select(Meal, StockAction.created_at)
        .join(StockAction, StockAction.meal_id == Meal.id)
        .where(Meal.group_id == group_id, StockAction.group_id == group_id,
               StockAction.kind == "meal", StockAction.undone_at.is_(None),
               StockAction.created_at >= datetime.combine(start, time.min, zone),
               StockAction.created_at < datetime.combine(end + timedelta(days=1), time.min, zone))
        .order_by(StockAction.created_at.desc(), StockAction.id.desc()))
    return [dict(id=m.id, name=m.current["name"], portions=m.current["portions"],
                 planned_at=m.planned_at, cooked_at=at.astimezone(zone),
                 ingredients=m.current["ingredients"],
                 amounts=[float(q) for q in m.consumption["amounts"]])
            for m, at in session.execute(query) if m.consumption]


def check_serving_members(session, group_id, ids):
    if ids and not ids <= member_ids(session, group_id):
        raise HTTPException(422, "Выберите участников текущей семьи")


def portion_view(row, today=None):
    stock = row.consumption.get("portions", {})
    today = today or datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()
    eaten = 0
    discarded = 0
    eaten_by = {}
    for event in stock.get("changes", []):
        if event.get("at", "")[:10] != today:
            continue
        if event["action"] == "discard":
            discarded += event["amount"]
        if event["action"] != "eat":
            continue
        eaten += event["amount"]
        person = event.get("eat_for")
        if person is not None:
            eaten_by[person] = eaten_by.get(person, 0) + event["amount"]
    return dict(id=row.id, name=row.current["name"], version=row.version,
                cooked_at=row.consumption["time"], planned=row.current["portions"],
                remaining_g=stock.get("remaining_g"), serving_g=stock.get("serving_g"),
                daily=stock.get("daily", 1), slot=stock.get("slot", "Любое время"),
                start_day=stock.get("start_day"), initial=stock.get("initial"),
                today=today, eaten_today=eaten, eaten_by_today=eaten_by, discarded_today=discarded,
                allocations=stock.get("allocations", []),
                remaining=stock.get("remaining"), best_before=stock.get("best_before"))


@router.get("/leftovers")
def leftovers(group_id: int, session: Session = Depends(get_session), include_today: bool = False):
    """Для сводки сохраняем сегодняшние отметки даже после последней порции."""
    today = datetime.now(ZoneInfo("Europe/Moscow")).date().isoformat()
    rows = session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.consumption.is_not(None), Meal.cancelled.is_(False)))
    result = (portion_view(row, today) for row in rows if row.consumption)
    return sorted((r for r in result if r["remaining"] != 0 or
                   (include_today and (r["eaten_today"] or r["discarded_today"]))),
                  key=lambda r: r["cooked_at"], reverse=True)


def original_weights(consumption):
    if "yield_g" in consumption:
        return consumption["yield_g"], consumption.get("serving_g")
    # До появления снимка выход известен только при полном журнале без сверок.
    stock = consumption.get("portions", {})
    grams = stock.get("remaining_g")
    if grams is None:
        return None, None
    for event in stock.get("changes", []):
        if event["action"] not in ("eat", "discard") or not event.get("grams"):
            return None, None
        grams += event["grams"]
    return grams or None, stock.get("serving_g")


@router.get("/recent")
def recent(group_id: int, session: Session = Depends(get_session)):
    """Подсказки для нового блюда, в том числе когда старые порции закончились."""
    query = (select(Meal.id, Meal.current["name"].as_string(), Meal.consumption)
             .where(Meal.group_id == group_id, Meal.consumption.is_not(None), Meal.cancelled.is_(False))
             .order_by(Meal.consumption["time"].as_string().desc().nulls_last(), Meal.id.desc()))
    result = {}
    for key, name, consumption in session.execute(query.execution_options(yield_per=20)):
        if not consumption or not name:
            continue
        normalized = " ".join(name.casefold().split())
        if normalized in result:
            continue
        total, serving = original_weights(consumption)
        result[normalized] = dict(id=key, name=name, total_g=total, serving_g=serving)
        if len(result) == 5:
            break
    return list(result.values())


@router.post("/prepared", status_code=201)
def prepared(group_id: int, body: Prepared, session: Session = Depends(get_session)):
    operation = {}
    if body.operation_id:
        # Одинаковые нажатия из одной формы сериализуются даже в разных процессах.
        session.scalar(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update())
        previous = session.scalar(select(Meal).where(
            Meal.group_id == group_id, Meal.consumption["operation_id"].as_string() == body.operation_id))
        fingerprint = sha256(body.model_dump_json().encode()).hexdigest()
        if previous:
            if previous.consumption.get("fingerprint") != fingerprint:
                raise HTTPException(409, "Блюдо уже добавлено. Проверьте календарь перед изменением.")
            return portion_view(previous)
        operation = dict(operation_id=body.operation_id, fingerprint=fingerprint)
    check_serving_members(session, group_id, {p.user_id for p in body.allocations})
    now = datetime.now(ZoneInfo("Europe/Moscow"))
    count = body.count(0)
    stock = body.stock(count, body.best_before, now, existing=True)
    planned = now.replace(tzinfo=None)
    data = Plan(name=body.name, portions=count, planned_at=planned).snapshot()
    row = Meal(group_id=group_id, planned_at=planned, original=data, current=data, version=1,
               cancelled=False, consumption=dict(time=now.isoformat(), prepared_only=True,
               records=[], amounts=[], portions=stock, yield_g=body.total_g, serving_g=body.serving_g,
               **operation))
    session.add(row)
    session.commit()
    return portion_view(row)


@router.post("/{meal_id}/portions")
def portions(group_id: int, meal_id: int, body: PortionChange, session: Session = Depends(get_session),
             user_id: int = Depends(current_user_id)):
    row = session.scalar(select(Meal).where(Meal.id == meal_id, Meal.group_id == group_id).with_for_update())
    if not row:
        raise HTTPException(404, "Блюдо не найдено")
    if row.cancelled or not row.consumption or row.version != body.version:
        raise HTTPException(409, "Учет порций изменился. Обновите список")
    stock = row.consumption.get("portions", {})
    now = datetime.now(ZoneInfo("Europe/Moscow"))
    # Не списывать продукты второй раз: они уже израсходованы при готовке.
    updated = adjust(stock, body, now, user_id)
    if body.action == "count":
        check_serving_members(session, group_id, {p["user_id"] for p in updated["allocations"]})
    elif body.eat_for is not None:
        check_serving_members(session, group_id, {body.eat_for})
    row.consumption = dict(row.consumption, portions=updated)
    row.version += 1
    session.commit()
    return portion_view(row)


@router.get("/recipes")
def recipes(group_id: int, session: Session = Depends(get_session)):
    rows = session.execute(select(Meal.id, Meal.recipe).where(
        Meal.group_id == group_id, Meal.recipe.is_not(None)).order_by(Meal.id.desc()))
    return [dict(meal_id=key, **recipe) for key, recipe in rows if recipe]


class Schedule(BaseModel):
    dates: list[date] = Field(min_length=1, max_length=31)
    at: time
    portions: int = Field(strict=True, gt=0, le=1000)


@router.post("/recipes/{recipe_id}/schedule", status_code=201)
def schedule(group_id: int, recipe_id: int, body: Schedule, session: Session = Depends(get_session)):
    if body.at.tzinfo or body.at.second or body.at.microsecond or len(set(body.dates)) != len(body.dates):
        raise HTTPException(422, "Укажите разные дни и местное время с точностью до минут")
    session.scalar(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update())
    source = session.scalar(select(Meal).where(Meal.id == recipe_id, Meal.group_id == group_id))
    if not source or not source.recipe:
        raise HTTPException(404, "Рецепт не найден")
    times = [datetime.combine(d, body.at) for d in sorted(body.dates)]
    existing = session.scalars(select(Meal).where(
        Meal.group_id == group_id, Meal.cancelled.is_(False), Meal.planned_at.in_(times)))
    conflicts = [m.planned_at.strftime("%d.%m.%Y") for m in existing
                 if m.current["name"].casefold() == source.recipe["name"].casefold()]
    if conflicts:
        raise HTTPException(409, "Блюдо уже есть в плане: " + ", ".join(conflicts))
    rows = []
    for when in times:
        data = dict(source.recipe, planned_at=when.isoformat(), portions=body.portions)
        rows.append(Meal(group_id=group_id, planned_at=when, original=data, current=data,
                         version=1, cancelled=False))
    session.add_all(rows)
    session.commit()
    return [view(row) for row in rows]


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
    if row.version != version or row.cancelled or row.consumption:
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


class Usage(ServingPlan):
    amounts: list[Decimal] = Field(min_length=1, max_length=150)
    best_before: date

    @model_validator(mode="after")
    def validate_amounts(self):
        if any(n < 0 or n > 10**12 for n in self.amounts) or not any(self.amounts):
            raise ValueError("Укажите фактический расход")
        return self


@router.post("/{meal_id}/consume")
def consume(group_id: int, meal_id: int, version: int, body: Usage,
            session: Session = Depends(get_session)):
    check_serving_members(session, group_id, {p.user_id for p in body.allocations})
    row = locked(session, group_id, meal_id, version)
    ingredients = row.current.get("ingredients", [])
    if len(body.amounts) != len(ingredients):
        raise HTTPException(422, "Проверьте состав блюда")
    # Один порядок блокировок для параллельного приготовления разных блюд.
    session.execute(select(UserGroupProduct.id).where(
        UserGroupProduct.id_user_group == group_id, UserGroupProduct.is_over.is_not(True),
        UserGroupProduct.is_deleted.is_not(True)).order_by(UserGroupProduct.id).with_for_update()).all()
    lots = pantry.list_products(session, group_id)
    available = {lot["id"]: Decimal(lot["remaining"]) for lot in lots}
    local = datetime.now(ZoneInfo("Europe/Moscow"))
    stock = body.stock(body.count(row.current["portions"]), body.best_before, local)
    now = local.replace(tzinfo=None)
    def key(s):
        return " ".join(s.lower().split())
    for item, required in zip(ingredients, body.amounts):
        if not required:
            continue
        base, factor = units.scale(item["unit"])
        left = required * factor
        candidates = [lot for lot in lots if not lot["needs_review"] and key(lot["product_name"]) == key(item["name"])
                      and lot["best_before"] and lot["best_before"] >= now.date() and units.scale(lot["unit"])
                      and units.scale(lot["unit"])[0] == base and available[lot["id"]] > 0]
        if len({lot["id_product"] for lot in candidates}) > 1:
            raise HTTPException(409, "Уточните продукт в кладовой: " + item["name"])
        for lot in candidates:
            scale = units.scale(lot["unit"])[1]
            take = min(available[lot["id"]], left / scale)
            available[lot["id"]] -= take
            left -= take * scale
            if not left:
                break
        if left:
            raise HTTPException(409, "Недостаточно подходящего запаса: " + item["name"])
    records = []
    for lot in lots:
        amount = Decimal(lot["remaining"]) - available[lot["id"]]
        if amount > 0:
            entry = UserGroupProductConsumption(id_user_group_product=lot["id"], quantity=amount, date_time=now)
            session.add(entry)
            session.flush()
            pantry._update_flags(session, lot["id"])
            records.append(dict(id=entry.id, lot=lot["id"], amount=str(amount)))
    row.consumption = dict(time=local.isoformat(), records=records, portions=stock,
                           serving_g=body.serving_g, **cooking_cost(session, group_id, records, body.total_g),
                           amounts=[str(n) for n in body.amounts])
    ledger.record(session, group_id, "meal", records, meal_id=meal_id)
    session.commit()
    return view(row)
