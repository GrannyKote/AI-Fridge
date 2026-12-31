"""Список покупок группы."""

import hashlib
import os
from uuid import uuid4
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from .expiry import estimate
from sqlalchemy.orm import Session

from ..models import (
    PantryImport,
    BaseProduct,
    Product,
    ProductCategory,
    PurchaseEvent,
    ListVersion,
    Meal,
    StoragePlace,
    UnitOfMeasurement,
    User,
    UserGroup,
    UserGroupProduct,
    UserGroupPurchase,
    UserGroupPurchaseProduct,
)
from ..schemas import PurchaseCheckout, PurchaseCreate
from . import catalog, ledger, packages, plan_check
from .pantry import money
from .receipt_operations import is_receipt, lock_receipt_key, recorded_purchase


def _product_statement():
    return (
        select(
            UserGroupPurchaseProduct.id,
            UserGroupPurchaseProduct.meal_source,
            User.login.label("author"),
            UserGroupPurchaseProduct.edits,
            UserGroupPurchaseProduct.product_name,
            Product.base_product_id,
            Product.variant_id,
            UserGroupPurchaseProduct.quantity,
            UserGroupPurchaseProduct.id_product_category,
            ProductCategory.name.label("category_name"),
            UnitOfMeasurement.name.label("unit"),
            # Срок хранения из справочника: подставится в срок годности при расчёте покупок.
            func.coalesce(Product.expires_in, BaseProduct.expires_in).label("expires_in"),
        )
        .outerjoin(Product, Product.id == UserGroupPurchaseProduct.id_product)
        .outerjoin(BaseProduct, BaseProduct.id == Product.base_product_id)
        .outerjoin(User, User.id == UserGroupPurchaseProduct.author_id)
        .outerjoin(
            ProductCategory,
            ProductCategory.id == UserGroupPurchaseProduct.id_product_category,
        )
        .outerjoin(
            UnitOfMeasurement,
            UnitOfMeasurement.id == UserGroupPurchaseProduct.id_unit_of_measurement,
        )
    )


ACTIVE = ("planned", "partial")


def _open_purchase(
    session: Session, group_id: int, *, lock: bool = False
) -> UserGroupPurchase | None:
    statement = (
        select(UserGroupPurchase)
        .where(
            UserGroupPurchase.id_user_group == group_id,
            UserGroupPurchase.status.in_(ACTIVE),
        )
        .order_by(UserGroupPurchase.id.desc())
        .limit(1)
    )
    if lock:
        statement = statement.with_for_update()
    return session.scalars(statement).first()


def _lock_group(session: Session, group_id: int) -> None:
    # Если списка ещё нет, блокировать можно только строку домохозяйства.
    if session.scalar(select(UserGroup.id).where(UserGroup.id == group_id).with_for_update()) is None:
        raise ValueError("Группа не найдена")


def _ensure_open_purchase(
    session: Session, group_id: int, created_at: datetime
) -> UserGroupPurchase:
    _lock_group(session, group_id)
    purchase = _open_purchase(session, group_id, lock=True)
    if purchase is not None:
        return purchase

    purchase = UserGroupPurchase(
        id_user_group=group_id,
        create_date_time=created_at,
    )
    session.add(purchase)
    session.flush()
    _event(session, purchase, "purchase_started", f"start_{purchase.id}")
    return purchase


def list_purchases(session: Session, group_id: int):
    purchase = _open_purchase(session, group_id)
    if purchase is None:
        return []

    statement = (
        _product_statement()
        .where(
            UserGroupPurchaseProduct.id_user_group == group_id,
            UserGroupPurchaseProduct.id_user_group_purchase == purchase.id,
            UserGroupPurchaseProduct.is_deleted.is_not(True),
            UserGroupPurchaseProduct.is_purchased.is_not(True),
        )
        .order_by(UserGroupPurchaseProduct.id)
    )
    return plan_check.annotate(session, group_id, session.execute(statement).mappings().all(), purchase.id)


def get_purchase(session: Session, group_id: int, item_id: int):
    statement = (
        _product_statement()
        .where(
            UserGroupPurchaseProduct.id == item_id,
            UserGroupPurchaseProduct.id_user_group == group_id,
            UserGroupPurchaseProduct.is_deleted.is_not(True),
            UserGroupPurchaseProduct.is_purchased.is_not(True),
        )
    )
    return session.execute(statement).mappings().first()


def create_purchase(
    session: Session, group_id: int, payload: PurchaseCreate, user_id: int, *, commit=True, manual=None
):
    unit = session.get(UnitOfMeasurement, payload.unit_id)
    if unit is None:
        raise ValueError("Единица измерения не найдена")

    name = catalog.capitalized_name(payload.name)
    product, category = catalog.ensure_product(
        session, name, payload.category, payload.product_id, user_id=user_id
    )
    now = datetime.now()
    purchase = _ensure_open_purchase(session, group_id, now)
    if payload.purchase_id is not None and purchase.id != payload.purchase_id:
        raise ValueError("Закупка изменилась. Обновите список перед добавлением товара.")

    source = payload.meal_source
    if source:
        from .units import scale
        def normalized(value):
            return " ".join(value.lower().split())
        meals = session.scalars(select(Meal).where(
            Meal.group_id == group_id, Meal.id.in_(source.versions), Meal.cancelled.is_(False)
        ).order_by(Meal.id).with_for_update()).all()
        if {m.id:m.version for m in meals} != source.versions:
            raise OperationConflict("План изменился. Обновите календарь")
        if not scale(unit.name) or scale(unit.name)[0] != source.unit or not all(any(
            normalized(i["name"]) == normalized(source.ingredient) and scale(i["unit"])[0] == source.unit
            for i in m.current.get("ingredients", [])
        ) for m in meals):
            raise ValueError("Проверьте ингредиент и единицу измерения")
        existing = session.scalars(select(UserGroupPurchaseProduct.meal_source).where(
            UserGroupPurchaseProduct.id_user_group_purchase == purchase.id,
            UserGroupPurchaseProduct.is_deleted.is_not(True),
            UserGroupPurchaseProduct.is_purchased.is_not(True),
        ))
        for entry in existing:
            if (entry and normalized(entry["ingredient"]) == normalized(source.ingredient)
                    and entry["unit"] == source.unit and set(map(int, entry["versions"])).intersection(source.versions)):
                raise OperationConflict("Ингредиент уже добавлен в список по этим блюдам")
    snapshot = None
    if source:
        snapshot = source.model_dump(mode="json")
        snapshot["meals"] = [dict(id=m.id, name=m.current["name"], planned_at=m.planned_at.isoformat())
                             for m in meals]
    item = UserGroupPurchaseProduct(
        author_id=user_id,
        meal_source=snapshot,
        id_user_group=group_id,
        id_product=product.id,
        product_name=name,
        id_unit_of_measurement=unit.id,
        quantity=Decimal(str(payload.quantity)),
        id_product_category=category.id,
        id_user_group_purchase=purchase.id,
        create_date_time=now,
    )
    # Заголовок заблокирован. Удалённые и купленные строки тоже учитываются.
    if session.scalar(select(UserGroupPurchaseProduct.id).where(
        UserGroupPurchaseProduct.id_user_group_purchase == purchase.id
    ).limit(1)) is None:
        _event(session, purchase, "first_line_added", f"list_{purchase.id}")
    session.add(item)
    session.flush()
    _activity(session, purchase, user_id, "menu" if source else "add", item.id, manual)
    if not commit:
        return item
    session.commit()

    return get_purchase(session, group_id, item.id)


def versions(session, group_id):
    return session.scalars(select(ListVersion).where(ListVersion.group_id == group_id)
                           .order_by(ListVersion.id.desc()).limit(10)).all()


def approve(session, group_id, purchase_id, pending_ids, user_id):
    purchase = _open_purchase(session, group_id, lock=True)
    if not purchase or purchase.id != purchase_id or not pending_ids:
        return None
    rows = list_purchases(session, group_id)
    if [r["id"] for r in rows] != sorted(pending_ids):
        return None
    items = [dict(id=r["id"], name=r["product_name"], unit=r["unit"],
                  quantity=str(r["quantity"]), source=r["meal_source"],
                  plan_check=r.get("plan_check")) for r in rows]
    latest = versions(session, group_id)
    if latest and latest[0].purchase_id == purchase_id and latest[0].items == items:
        return latest[0]
    snapshot = ListVersion(group_id=group_id, purchase_id=purchase_id, items=items,
        approved_at=datetime.now(timezone.utc), author=session.get(User,user_id).login)
    session.add(snapshot)
    _activity(session, purchase, user_id, "approve")
    session.commit()
    return snapshot


def repeat_list(session, group_id, version_id, expected, user_id):
    _lock_group(session, group_id)
    version = session.scalar(select(ListVersion).where(
        ListVersion.group_id == group_id, ListVersion.id == version_id))
    current = purchase_state(session, group_id)
    if not version or not current or current.id != expected or current.status == "partial":
        return None
    purchase = _ensure_open_purchase(session, group_id, datetime.now())
    if session.scalar(select(UserGroupPurchaseProduct.id).where(
            UserGroupPurchaseProduct.id_user_group_purchase == purchase.id).limit(1)):
        return None
    originals = session.scalars(select(UserGroupPurchaseProduct).where(
        UserGroupPurchaseProduct.id_user_group == group_id,
        UserGroupPurchaseProduct.id_user_group_purchase == version.purchase_id,
        UserGroupPurchaseProduct.id.in_([i["id"] for i in version.items])
    ).order_by(UserGroupPurchaseProduct.id)).all()
    if not originals or len(originals) != len(version.items):
        return None
    for old, saved in zip(originals, version.items, strict=True):
        session.add(UserGroupPurchaseProduct(
            id_user_group=group_id, id_user_group_purchase=purchase.id, author_id=user_id,
            id_product=old.id_product, product_name=saved["name"], quantity=Decimal(saved["quantity"]),
            id_unit_of_measurement=old.id_unit_of_measurement,
            id_product_category=old.id_product_category, create_date_time=datetime.now()))
    _event(session, purchase, "first_line_added", f"list_{purchase.id}", source="repeat")
    _activity(session, purchase, user_id, "repeat")
    session.commit()
    return purchase


def _has_pending(session: Session, purchase_id: int) -> bool:
    session.flush()
    return session.scalar(
        select(UserGroupPurchaseProduct.id)
        .where(
            UserGroupPurchaseProduct.id_user_group_purchase == purchase_id,
            UserGroupPurchaseProduct.is_deleted.is_not(True),
            UserGroupPurchaseProduct.is_purchased.is_not(True),
        )
        .limit(1)
    ) is not None


def revise_quantity(session, group_id, item_id, user_id, quantity, *, manual=None):
    purchase = _open_purchase(session, group_id, lock=True)
    old = session.get(UserGroupPurchaseProduct, item_id)
    if (not purchase or not old or old.id_user_group != group_id or old.is_deleted or
            old.is_purchased or old.id_user_group_purchase != purchase.id):
        raise OperationConflict("Строка уже изменилась. Проверьте актуальный список.")
    value = Decimal(str(quantity))
    if value == old.quantity:
        if manual:
            _activity(session, purchase, user_id, "noop", manual=manual)
        return get_purchase(session, group_id, item_id)
    # Новый ID инвалидирует старые запросы удаления, закрытия и зачисления.
    old.is_deleted = True
    change = dict(author=session.get(User, user_id).login, previous=str(old.quantity),
                  quantity=str(value), at=datetime.now(timezone.utc).isoformat())
    new = UserGroupPurchaseProduct(
        id_user_group=group_id, id_user_group_purchase=purchase.id, id_product=old.id_product,
        product_name=old.product_name, id_unit_of_measurement=old.id_unit_of_measurement,
        id_product_category=old.id_product_category, quantity=value, create_date_time=datetime.now(),
        author_id=old.author_id, edits=[*(old.edits or []), change], meal_source=old.meal_source)
    session.add(new)
    _activity(session, purchase, user_id, "revise", old.id, manual)
    session.commit()
    return get_purchase(session, group_id, new.id)


def delete_purchase_product(session: Session, group_id: int, item_id: int, user_id=None, *, manual=None) -> bool:
    purchase = _open_purchase(session, group_id, lock=True)
    if purchase is None:
        return False
    item = session.get(UserGroupPurchaseProduct, item_id)
    if item is None or item.id_user_group != group_id or item.is_deleted or item.is_purchased:
        return False

    if item.id_user_group_purchase != purchase.id:
        return False

    item.is_deleted = True
    _activity(session, purchase, user_id, "remove", item.id, manual)
    if not _has_pending(session, purchase.id):
        purchase.plan_date = None
    session.commit()
    return True


def get_purchase_header(session: Session, group_id: int) -> UserGroupPurchase | None:
    statement = (
        select(UserGroupPurchase)
        .where(
            UserGroupPurchase.id_user_group == group_id,
            UserGroupPurchase.plan_date.is_not(None),
            UserGroupPurchase.status.in_(ACTIVE),
        )
        .order_by(UserGroupPurchase.plan_date, UserGroupPurchase.id.desc())
        .limit(1)
    )
    return session.scalars(statement).first()


def purchase_state(session: Session, group_id: int) -> UserGroupPurchase | None:
    return session.scalar(
        select(UserGroupPurchase)
        .where(UserGroupPurchase.id_user_group == group_id)
        .order_by(UserGroupPurchase.status.in_(ACTIVE).desc(), UserGroupPurchase.id.desc())
        .limit(1)
    )


def cancel_purchase(session: Session, group_id: int, purchase_id: int, user_id=None) -> UserGroupPurchase | None:
    purchase = _open_purchase(session, group_id, lock=True)
    if purchase is None or purchase.id != purchase_id:
        return None
    purchase.status = "cancelled"
    _activity(session, purchase, user_id, "cancel")
    _event(session, purchase, "purchase_cancelled", f"cancel_{purchase.id}")
    session.commit()
    return purchase


def finish_purchase(session: Session, group_id: int, purchase_id: int,
                    pending_ids: list[int], *, start_new: bool = False, user_id=None) -> UserGroupPurchase | None:
    if start_new:
        _lock_group(session, group_id)
    purchase = _open_purchase(session, group_id, lock=True)
    if purchase is None or purchase.id != purchase_id or purchase.status != "partial":
        return None
    # Участник подтверждает отказ только от тех строк, которые видел.
    pending = session.scalars(
        select(UserGroupPurchaseProduct.id).where(
            UserGroupPurchaseProduct.id_user_group == group_id,
            UserGroupPurchaseProduct.id_user_group_purchase == purchase.id,
            UserGroupPurchaseProduct.is_deleted.is_not(True),
            UserGroupPurchaseProduct.is_purchased.is_not(True),
        )
    ).all()
    if sorted(pending) != sorted(pending_ids):
        return None
    purchase.status = "completed"
    purchase.actual_date = datetime.now()
    _activity(session, purchase, user_id, "finish")
    _event(session, purchase, "purchase_closed", f"finish_{purchase.id}",
           source="next" if start_new else "finish")
    if start_new:
        # Освободить уникальный индекс активного списка до INSERT, без промежуточного commit.
        session.flush()
        purchase = UserGroupPurchase(id_user_group=group_id, create_date_time=purchase.actual_date)
        session.add(purchase)
        session.flush()
        _event(session, purchase, "purchase_started", f"start_{purchase.id}", source="next")
        _activity(session, purchase, user_id, "next")
    session.commit()
    return purchase


def set_plan_date(session: Session, group_id: int, plan_date: date, user_id=None) -> UserGroupPurchase:
    purchase = _ensure_open_purchase(session, group_id, datetime.now())
    if purchase.plan_date != plan_date:
        _activity(session, purchase, user_id, "date")
    purchase.plan_date = plan_date
    session.commit()
    session.refresh(purchase)
    return purchase


class OperationConflict(ValueError):
    pass


def _event(session, purchase, kind, operation_id, fingerprint=None, source="manual"):
    session.add(PurchaseEvent(
        household_id=purchase.id_user_group, cycle_id=purchase.id, kind=kind,
        operation_id=operation_id, fingerprint=fingerprint, source=source,
        server_time=datetime.now(timezone.utc), build=os.getenv("APP_BUILD", "local")[:80],
    ))


def _activity(session, purchase, user_id, action, item_id=None, manual=None):
    """Только установленный автор. Для очереди это же событие служит квитанцией."""
    if user_id is None:
        return
    source = f"{action}:{item_id}" if item_id is not None else action
    if manual:
        operation, digest = manual
        _event(session, purchase, "list_manual", operation, digest, source=source)
    else:
        _event(session, purchase, "list_action", f"{user_id}:{uuid4().hex}", source=source)


def checkout_purchase(session: Session, group_id: int, payload: PurchaseCheckout, user_id=None) -> None:
    operation = payload.operation_id or str(uuid4())
    # Старые подтверждения без новых признаков сохраняют прежний отпечаток.
    legacy = all(not i.unplanned and i.replacement_id is None for i in payload.items)
    fields = {"unplanned","replacement_id"} if legacy else set()
    if not any(i.extra for i in payload.items):
        fields.add("extra")
    if not any(i.plan_quantity is not None for i in payload.items):
        fields.add("plan_quantity")
    omit = {"items":{"__all__":fields}}
    digest = hashlib.sha256(payload.model_dump_json(exclude=omit).encode()).hexdigest()
    if payload.operation_id:
        # У checkout нет флага receipt. Любой допустимый для PantryImportRequest
        # ключ может принадлежать чеку, в том числе без префикса.
        if len(operation) >= 16:
            lock_receipt_key(session, group_id, operation)
            imported = session.get(PantryImport, (group_id, operation))
            if imported is not None and is_receipt(operation, marked=imported.receipt_action_id is not None):
                raise OperationConflict(
                    "Этот чек уже добавляли напрямую в кладовую. Список не изменён. Проверьте историю кладовой."
                )
        # Блокировка группы сохраняется даже после закрытия последнего списка.
        _lock_group(session, group_id)
        prior = recorded_purchase(session, group_id, operation)
        if prior:
            if prior.fingerprint != digest:
                raise OperationConflict("Это подтверждение уже использовано с другими данными")
            return
    # Сериализуем подтверждения одного списка до чтения признака is_purchased.
    purchase = _open_purchase(session, group_id, lock=True)
    if purchase is None:
        raise ValueError("Нет открытого списка покупок")

    # Все выбранные цели проверяются до зачисления первой партии: второй
    # товар в этом же запросе не должен увидеть уже изменившийся запас.
    targets = {i.id: i.plan_quantity for i in payload.items if i.plan_quantity is not None}
    if targets:
        suggestions = {r["id"]: r.get("plan_quantity") for r in list_purchases(session, group_id)}
        if any(suggestions.get(rid) != value for rid, value in targets.items()):
            raise OperationConflict("Расчёт изменился. Обновите список и выберите количество ещё раз.")

    seen: set[int] = set()
    now = datetime.now()

    for item in payload.items:
        if item.id in seen:
            raise ValueError("Товар в списке повторяется")
        seen.add(item.id)

        if item.extra:
            extra = item.extra
            if not payload.operation_id or not user_id or not item.unplanned or item.id >= 0 or item.replacement_id:
                raise ValueError("Проверьте внеплановую покупку")
            if extra.purchase_id != purchase.id:
                raise OperationConflict("Закупка изменилась. Обновите список")
            product, category = catalog.ensure_product(session, extra.name, extra.category,
                                                       extra.product_id, user_id=user_id)
            # Не добавляем временную строку в план, даже если куплена часть упаковки.
            row = UserGroupPurchaseProduct(id_user_group=group_id, id_user_group_purchase=purchase.id,
                id_product=product.id, product_name=product.name, id_product_category=category.id,
                id_unit_of_measurement=extra.unit_id)
        else:
            row = session.get(UserGroupPurchaseProduct, item.id)
        if (
            row is None
            or row.id_user_group != group_id
            or row.id_user_group_purchase != purchase.id
            or row.is_deleted
            or row.is_purchased
        ):
            raise ValueError("Товар не найден в списке покупок")

        place = session.get(StoragePlace, item.storage_place_id)
        if place is None:
            raise ValueError("Место хранения не найдено")

        unit = session.get(UnitOfMeasurement, row.id_unit_of_measurement)
        if unit is None:
            raise ValueError("Не найдена единица позиции покупки")
        product_id, product_name = row.id_product, row.product_name
        if item.unplanned and (row.meal_source or item.replacement_id):
            raise ValueError("Внеплановый товар добавьте отдельной ручной строкой")
        if item.replacement_id:
            original = session.get(Product, row.id_product)
            substitute = session.get(Product, item.replacement_id)
            if (not original or not substitute or substitute.id == row.id_product or
                    substitute.id_product_category != row.id_product_category or
                    (original.base_product_id and original.base_product_id != substitute.base_product_id)):
                raise ValueError("Замена не соответствует исходному продукту")
            if substitute.id_unit_of_measurement:
                from .units import convert
                target = session.get(UnitOfMeasurement, substitute.id_unit_of_measurement)
                if not target:
                    raise ValueError("Неизвестная единица замены")
                convert(Decimal(1), target.name, unit.name)
            product_id, product_name = substitute.id, substitute.name
        actual, details = packages.received(session, product_id, unit.name, item)
        if actual is None:
            raise ValueError("Укажите купленное количество или фасовку")
        lot = UserGroupProduct(
                **details,
                id_user_group=group_id,
                id_product=product_id,
                product_name=catalog.capitalized_name(product_name),
                id_unit_of_measurement=row.id_unit_of_measurement,
                quantity=actual,
                price=money(item.price),
                best_before=item.best_before,
                estimated_best_before=estimate(session, session.get(Product, product_id), product_name, item.best_before),
                id_product_category=row.id_product_category,
                id_storage_place=place.id,
            )
        session.add(lot)
        session.flush()
        ledger.record(session, group_id, "purchase", [
            dict(lot=lot.id, amount=str(actual), line=row.id, unplanned=item.unplanned,
                 replaced=row.product_name if item.replacement_id else None)
        ], cycle_id=purchase.id)
        if item.extra:
            continue
        row.is_purchased = True
        # У остатка новый ID: повтор исходного запроса не зачислит его второй раз.
        target = Decimal(str(targets[item.id])) if item.id in targets else row.quantity
        if actual < target:
            session.add(UserGroupPurchaseProduct(
                author_id=row.author_id,
                edits=row.edits,
                meal_source=row.meal_source,
                id_user_group=group_id,
                id_user_group_purchase=purchase.id,
                id_product=row.id_product,
                product_name=row.product_name,
                id_unit_of_measurement=row.id_unit_of_measurement,
                id_product_category=row.id_product_category,
                quantity=target - actual,
                create_date_time=now,
            ))

    if _has_pending(session, purchase.id):
        purchase.status = "partial"
    else:
        purchase.status = "completed"
        purchase.actual_date = now
    _event(session, purchase, "purchase_recorded", operation, digest)
    _activity(session, purchase, user_id, "checkout" if purchase.status == "partial" else "complete")
    if purchase.status == "completed":
        _event(session, purchase, "purchase_closed", operation, source="checkout")
    session.commit()
