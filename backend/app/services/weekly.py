"""Проверка и атомарное подтверждение меню. Клиент передаёт только выбор, не состав."""
import json
from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, NaiveDatetime, PositiveInt
from sqlalchemy import select

from ..family_models import family_members
from ..models import (DishIngredient, DishTemplate, Meal, Product, ProductCategory, PurchaseEvent,
                      StockReview, UnitOfMeasurement, UserGroupProduct)
from ..schemas import PurchaseCreate
from . import pantry, plan_check as checks, shopping, units
from .nutrition import nutrition


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    template_id: int = Field(gt=0, le=2147483647, strict=True)
    portions: int = Field(gt=0, le=1000, strict=True)
    days: int = Field(default=1, gt=0, le=7, strict=True)
    planned_at: NaiveDatetime


class Week(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    entries: list[Entry] = Field(min_length=1, max_length=7)
    action: Literal["preview", "save", "shop"]
    revision: str | None = Field(default=None, max_length=64)
    member_ids: list[PositiveInt] | None = Field(default=None, min_length=1, max_length=100)


def _drafts(db, group, body, members):
    ids = {m["user_id"] for m in members}
    selected = set(body.member_ids or ids)
    if not selected or not selected <= ids:
        raise shopping.OperationConflict("Состав семьи изменился. Обновите подбор")
    people = [m for m in members if m["user_id"] in selected]
    avoid = {a for m in people for a in m["allergens"]}
    excluded = {checks.key(x).replace("ё", "е") for m in people for x in m["exclusions"]}
    templates = {}
    query = (select(DishTemplate, DishIngredient).join(DishIngredient)
             .where(DishTemplate.id.in_([e.template_id for e in body.entries]))
             .order_by(DishTemplate.id, DishIngredient.position))
    for d, i in db.execute(query):
        data = templates.setdefault(d.id, dict(template_id=d.id, name=d.name,
            instructions="\n".join(d.steps), base_portions=d.base_portions, ingredients=[]))
        data["ingredients"].append(dict(name=i.name, amount=float(i.amount), unit=i.unit))
    drafts = {}
    occupied = set()
    for n, e in enumerate(body.entries, 1):
        offset = (e.planned_at.date() - body.start).days
        days = set(range(offset, offset + e.days))
        if offset < 0 or offset + e.days > 7 or days & occupied:
            raise ValueError("Проверьте даты и пересечение дней готовки")
        occupied.update(days)
        template = templates.get(e.template_id)
        if not template:
            raise ValueError("Блюдо отсутствует в каталоге")
        items = template["ingredients"]
        info = nutrition(items, template["base_portions"])
        if (avoid and (info["missing"] or avoid.intersection(info["allergens"]))) or any(
                token in checks.key(i["name"]).replace("ё", "е") for i in items for token in excluded):
            raise shopping.OperationConflict("Проверьте ограничения участников: " + template["name"])
        snapshot = dict(template, portions=e.portions, cooking_days=e.days,
                        planned_at=e.planned_at.isoformat())
        drafts[-n] = Meal(group_id=group, planned_at=e.planned_at, original=snapshot,
                          current=snapshot, cancelled=False, version=1)
    return drafts


def _needs(db, group, meals, drafts, pending, purchase_id, stock, reviews, today):
    # Существующие планы участвуют только для тех же ингредиентов. При наличии
    # открытой позиции не перезаписываем вручную выбранное количество.
    groups, dimensions = {}, {}
    blocked = {checks.key(r["product_name"]) for r in pending}
    blocked.update(checks.key(r["meal_source"]["ingredient"]) for r in pending if r["meal_source"])
    for mid, meal in meals.items():
        for i in meal.current.get("ingredients", []):
            name = checks.key(i["name"])
            if mid not in drafts and name not in groups:
                continue
            unit = units.scale(i["unit"])[0]
            dimensions.setdefault(name, set()).add(unit)
            source = groups.setdefault(name, dict(ingredient=i["name"], unit=unit, versions={}))
            source["versions"][mid] = meal.version
    rows = [dict(id=n, meal_source=s) for n, s in enumerate(groups.values())]
    completed = checks._completed(db, group, purchase_id) if purchase_id else []
    supply = checks._supply_for(db, group, purchase_id, completed)
    sums = checks._calculate(rows, meals, today.isoformat(), supply)
    items, skipped, sources = [], [], []
    for row in rows:
        source = row["meal_source"]
        label, unit = source["ingredient"], source["unit"]
        name = checks.key(label)
        _, missing = sums[row["id"]]
        notices = []
        if name in blocked:
            skipped.append(label + ": уже в списке, сверьте количество")
            continue
        if len(dimensions[name]) != 1 or len(source["versions"]) > 500:
            skipped.append(label + ": проверьте единицы и число связанных блюд")
            continue
        if missing is None:
            parts, _ = checks.requirements(source, meals)
            if not parts or name in stock or name in reviews:
                skipped.append(label + ": проверьте состав, остаток, единицы и срок")
                continue
            missing = sum(q for _, q in parts)
            notices.append("Нет записи о запасе. Показана полная потребность")
        if any(mid > 0 for mid in source["versions"]):
            notices.append("Учтены и ранее запланированные блюда")
        if round(missing, 9) > 0:
            items.append(dict(name=label, quantity=float(round(missing, 9)), unit=unit,
                              notice=". ".join(notices) or None))
            sources.append(source)
    return items, skipped, sources


def _shop(db, group, user, drafts, items, sources, lots):
    unit_ids = dict(db.execute(select(UnitOfMeasurement.name, UnitOfMeasurement.id)).all())
    products = {}
    names = {item["name"] for item in items}
    for pid, name, cat in db.execute(select(Product.id, Product.name, ProductCategory.name)
            .join(ProductCategory, Product.id_product_category == ProductCategory.id)
            .where(Product.name.in_(names), Product.id_user_created.is_(None)).order_by(Product.id)):
        products.setdefault(checks.key(name), (pid, cat))
    for lot in lots:
        products[checks.key(lot["product_name"])] = (lot["id_product"], lot["category_name"])
    for item, source in zip(items, sources):
        pid, category = products.get(checks.key(item["name"]), (None, "По рецепту"))
        if item["unit"] not in unit_ids:
            raise ValueError("Проверьте единицы измерения")
        versions = {drafts[mid].id if mid < 0 else mid: v for mid, v in source["versions"].items()}
        payload = PurchaseCreate(name=item["name"], quantity=item["quantity"],
            unit_id=unit_ids[item["unit"]], product_id=pid, category=category,
            meal_source=dict(source, versions=versions))
        shopping.create_purchase(db, group, payload, user, commit=False)


def process(db, group, user, body):
    today = datetime.now(ZoneInfo("Europe/Moscow")).date()
    if not 0 <= (body.start - today).days <= 365:
        raise ValueError("Начните меню сегодня или в течение следующего года")
    writing = body.action != "preview"
    if writing:
        shopping._lock_group(db, group)
    purchase = shopping._open_purchase(db, group, lock=writing)
    members = family_members(db, group)
    drafts = _drafts(db, group, body, members)
    query = select(Meal).where(Meal.group_id == group, Meal.cancelled.is_(False),
        Meal.consumption.is_(None), Meal.planned_at >= today,
        Meal.planned_at < body.start + timedelta(days=7)).order_by(Meal.id)
    existing = db.scalars(query.with_for_update() if writing else query).all()
    slots = {(m.planned_at, m.current.get("template_id")) for m in existing}
    if any((m.planned_at, m.current["template_id"]) in slots for m in drafts.values()):
        raise shopping.OperationConflict("Такое блюдо уже есть в календаре на это время")
    if writing:
        db.execute(select(UserGroupProduct.id).where(UserGroupProduct.id_user_group == group,
            UserGroupProduct.is_over.is_not(True), UserGroupProduct.is_deleted.is_not(True))
            .order_by(UserGroupProduct.id).with_for_update()).all()
    lots = pantry.list_products(db, group)
    stock = checks._index(lots)
    reviews = {checks.key(r.detail["name"]): r.id for r in db.scalars(
        select(StockReview).where(StockReview.group_id == group).order_by(StockReview.id))}
    pending = shopping.list_purchases(db, group)
    meals = {**drafts, **{m.id:m for m in existing}}
    pid = purchase.id if purchase else None
    items, skipped, sources = _needs(db, group, meals, drafts, pending, pid, stock, reviews, today)
    last = db.scalar(select(Meal.id).where(Meal.group_id == group).order_by(Meal.id.desc()).limit(1))
    # Дата, согласование или смена цикла могут измениться даже при том же
    # наборе строк. Прежнее подтверждение для них уже не подходит.
    event = db.scalar(select(PurchaseEvent.id).where(PurchaseEvent.household_id == group,
        PurchaseEvent.source != "noop").order_by(PurchaseEvent.id.desc()).limit(1))
    header = (purchase.plan_date, purchase.status) if purchase else None
    state = [group, last, today, event, header, body.start, members, sorted(body.member_ids or []),
             [d.current for d in drafts.values()], [(m.id, m.version) for m in existing],
             stock, reviews, pid, [(r["id"], r["quantity"], r["edits"]) for r in pending],
             items, skipped]
    revision = sha256(json.dumps(state, default=str, sort_keys=True).encode()).hexdigest()
    result = dict(items=items, skipped=skipped, revision=revision, created=0, added=0)
    if not writing:
        return result
    if body.revision != revision:
        raise shopping.OperationConflict("Семья, запасы, меню или покупки изменились. Пересчитайте меню")
    db.add_all(drafts.values())
    db.flush()
    if body.action == "shop" and items:
        _shop(db, group, user, drafts, items, sources, lots)
        result["added"] = len(items)
    db.commit()
    result["created"] = len(drafts)
    return result
