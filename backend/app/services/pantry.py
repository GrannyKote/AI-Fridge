import hashlib
import json
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .expiry import estimate
from ..models import (
    BaseProduct,
    Brand,
    PantryImport,
    ProductPackage,
    Product,
    ProductAlias,
    ProductCategory,
    StockAction,
    StoragePlace,
    UnitOfMeasurement,
    UserGroupProduct,
    UserGroupProductConsumption,
    UserGroupProductWaste,
)
from ..schemas import PantryItemCreate
from . import catalog, ledger, packages, receipt_names, storage, units
from .receipt_operations import is_receipt, lock_receipt_key, recorded_purchase


def list_categories(session: Session) -> Sequence[ProductCategory]:
    return session.scalars(select(ProductCategory).order_by(ProductCategory.id)).all()


def list_units(session: Session) -> Sequence[UnitOfMeasurement]:
    return session.scalars(select(UnitOfMeasurement).order_by(UnitOfMeasurement.id)).all()


def list_places(session: Session) -> Sequence[StoragePlace]:
    return session.scalars(select(StoragePlace).order_by(StoragePlace.id)).all()


def search_products(session: Session, query: str, limit: int = 5):
    prefix = catalog.name_key(query)
    key = catalog.sql_key(Product.name)
    statement = (
        select(
            Product.id,
            Product.name,
            Product.base_product_id,
            Product.variant_id,
            Product.id_product_category.label("category_id"),
            ProductCategory.name.label("category"),
            func.coalesce(Product.expires_in, BaseProduct.expires_in).label("expires_in"),
            Product.id_storage_place.label("storage_place_id"),
            Product.id_unit_of_measurement.label("unit_id"),
            Product.quantity,
        )
        .outerjoin(BaseProduct, BaseProduct.id == Product.base_product_id)
        .outerjoin(ProductCategory, ProductCategory.id == Product.id_product_category)
        .order_by((key == prefix).desc(), key, Product.id)
        .limit(limit)
    )

    if prefix:
        # Экранируем спецсимволы LIKE, чтобы они искались буквально.
        for symbol in ("\\", "%", "_"):
            prefix = prefix.replace(symbol, f"\\{symbol}")
        alias_match = select(ProductAlias.id).where(
            ProductAlias.name_key == receipt_names.alias_key(query),
            ProductAlias.base_product_id == Product.base_product_id,
            or_(ProductAlias.variant_id.is_(None), ProductAlias.variant_id == Product.variant_id),
        ).exists()
        statement = statement.where(or_(key.like(f"{prefix}%", escape="\\"), alias_match))

    return session.execute(statement).mappings().all()


def _written_off(model) -> Decimal:
    """Сколько уже списано по строке кладовой: съедено или выброшено."""
    return (
        select(func.coalesce(func.sum(model.quantity), 0))
        .where(model.id_user_group_product == UserGroupProduct.id, model.undone_at.is_(None))
        .scalar_subquery()
    )


def _products_statement():
    remaining = (
        UserGroupProduct.quantity
        - _written_off(UserGroupProductConsumption)
        - _written_off(UserGroupProductWaste)
    )

    return (
        select(
            UserGroupProduct.id,
            UserGroupProduct.needs_review,
            UserGroupProduct.id_product,
            Product.base_product_id,
            Product.variant_id,
            UserGroupProduct.product_name,
            Brand.name.label("brand"),
            UserGroupProduct.package_id,
            UserGroupProduct.package_count,
            ProductPackage.kind.label("package_kind"),
            ProductPackage.size.label("package_size"),
            ProductPackage.unit.label("package_unit"),
            UserGroupProduct.quantity,
            UserGroupProduct.price,
            UserGroupProduct.best_before,
            UserGroupProduct.estimated_best_before,
            UserGroupProduct.id_product_category,
            UserGroupProduct.id_unit_of_measurement,
            UserGroupProduct.id_storage_place,
            UserGroupProduct.is_consumed,
            UserGroupProduct.is_wasted,
            UserGroupProduct.is_deleted,
            UserGroupProduct.is_over,
            remaining.label("remaining"),
            ProductCategory.name.label("category_name"),
            StoragePlace.name.label("storage_place"),
            UnitOfMeasurement.name.label("unit"),
            # За сколько дней до конца срока предупреждать — настройка самого продукта.
            Product.first_reminder_days,
            Product.second_reminder_days,
            UserGroupProduct.first_reminder_shown,
            UserGroupProduct.first_reminder_seen,
            UserGroupProduct.second_reminder_shown,
            UserGroupProduct.second_reminder_seen,
        )
        .outerjoin(Product, Product.id == UserGroupProduct.id_product)
        .outerjoin(Brand, Brand.id == UserGroupProduct.brand_id)
        .outerjoin(ProductPackage, ProductPackage.id == UserGroupProduct.package_id)
        .outerjoin(
            ProductCategory,
            ProductCategory.id == UserGroupProduct.id_product_category,
        )
        .outerjoin(
            StoragePlace,
            StoragePlace.id == UserGroupProduct.id_storage_place,
        )
        .outerjoin(
            UnitOfMeasurement,
            UnitOfMeasurement.id == UserGroupProduct.id_unit_of_measurement,
        )
    )


def list_products(session: Session, group_id: int):
    statement = (
        _products_statement()
        .where(
            UserGroupProduct.id_user_group == group_id,
            # Списанные до нуля и ошибочно заведённые строки не показываем.
            UserGroupProduct.is_over.is_not(True),
            UserGroupProduct.is_deleted.is_not(True),
        )
        .order_by(UserGroupProduct.best_before, UserGroupProduct.id)
    )
    return session.execute(statement).mappings().all()


def base_stock(session: Session, group_id: int):
    """Сводка по сроку и размерности, не решение о пригодности для блюда."""
    totals = {}
    today = date.today()
    for row in list_products(session, group_id):
        base = row["base_product_id"]
        scale = units.scale(row["unit"])
        if (row["needs_review"] or base is None or not scale or row["remaining"] <= 0
                or not row["best_before"] or row["best_before"] < today):
            continue
        unit, factor = scale
        key = (base, unit)
        amounts = totals.setdefault(key, {})
        variant = row["variant_id"]
        amounts[variant] = amounts.get(variant, Decimal(0)) + row["remaining"] * factor
    return [
        dict(base_product_id=base, unit=unit, quantity=sum(amounts.values()),
             variants=[dict(variant_id=v, quantity=q) for v, q in amounts.items()])
        for (base, unit), amounts in totals.items()
    ]


def get_product(session: Session, group_id: int, item_id: int):
    statement = _products_statement().where(
        UserGroupProduct.id == item_id,
        UserGroupProduct.id_user_group == group_id,
    )
    return session.execute(statement).mappings().first()


def move_storage_places(
    session: Session, group_id: int, item_ids: list[int], storage_place_id: int
) -> list[dict]:
    """Переносит выбранные строки кладовой в другое место хранения."""
    if session.get(StoragePlace, storage_place_id) is None:
        raise ValueError("Место хранения не найдено")

    ids = list(dict.fromkeys(item_ids))
    session.execute(
        update(UserGroupProduct)
        .where(
            UserGroupProduct.id.in_(ids),
            UserGroupProduct.id_user_group == group_id,
            UserGroupProduct.is_over.is_not(True),
            UserGroupProduct.is_deleted.is_not(True),
        )
        .values(id_storage_place=storage_place_id)
    )
    session.commit()

    updated = []
    for item_id in ids:
        row = get_product(session, group_id, item_id)
        if row is not None:
            updated.append(row)
    return updated


def _lot_key(row) -> tuple:
    """Одинаковые для UI позиции: имя, продукт, срок, единица и место."""
    return (
        row["id"] if row.get("package_id") or row.get("brand") else None,
        row["id_product"],
        str(row["product_name"] or "").strip().lower(),
        row["best_before"],
        row.get("estimated_best_before"),
        row["id_unit_of_measurement"],
        row["id_storage_place"],
    )


def _merge_lot(rows: list[dict]) -> dict:
    rows = sorted(rows, key=lambda row: row["id"])
    first = dict(rows[0])
    first["needs_review"] = any(row["needs_review"] for row in rows)
    first["quantity"] = sum((row["quantity"] for row in rows), Decimal(0))
    first["remaining"] = sum((row["remaining"] for row in rows), Decimal(0))
    prices = [row["price"] for row in rows if row["price"] is not None]
    first["price"] = sum(prices, Decimal(0)) if prices else None
    first["is_over"] = all(row["is_over"] for row in rows)
    first["is_consumed"] = all(row["is_consumed"] for row in rows)
    first["is_wasted"] = all(row["is_wasted"] for row in rows)
    first["is_deleted"] = all(bool(row["is_deleted"]) for row in rows)
    return first


def merge_lots(rows) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        item = dict(row)
        groups.setdefault(_lot_key(item), []).append(item)
    return [_merge_lot(items) for items in groups.values()]


def _open_lot(session: Session, group_id: int, seed) -> list[dict]:
    key = _lot_key(seed)
    return sorted(
        (dict(row) for row in list_products(session, group_id) if _lot_key(row) == key),
        key=lambda row: row["id"],
    )


def _lot_result(session: Session, group_id: int, seed):
    remaining = _open_lot(session, group_id, seed)
    if remaining:
        return _merge_lot(remaining)
    return get_product(session, group_id, seed["id"])


def money(value: float | None) -> Decimal | None:
    """Цена необязательна, а float переводим в Decimal через строку — без потери копеек."""
    return None if value is None else Decimal(str(value))


def resolve_unit_and_quantity(
    session: Session,
    *,
    product: Product | None,
    unit_id: int | None,
    quantity: float | Decimal | None,
) -> tuple[UnitOfMeasurement, Decimal]:
    """Явные unit_id/quantity из запроса или значения по умолчанию из справочника product."""
    resolved_unit_id = unit_id
    if (
        resolved_unit_id is None
        and product is not None
        and product.id_unit_of_measurement is not None
    ):
        resolved_unit_id = product.id_unit_of_measurement

    unit = (
        session.get(UnitOfMeasurement, resolved_unit_id) if resolved_unit_id is not None else None
    )
    if unit is None:
        raise ValueError("Единица измерения не найдена")

    resolved_quantity = quantity
    if resolved_quantity is None and product is not None and product.quantity is not None:
        resolved_quantity = product.quantity
        if product.id_unit_of_measurement != unit.id:
            source = (session.get(UnitOfMeasurement, product.id_unit_of_measurement)
                      if product.id_unit_of_measurement is not None else None)
            if source is None:
                raise ValueError("Укажите количество: исходная единица неизвестна")
            resolved_quantity = units.convert(resolved_quantity, source.name, unit.name)
    if resolved_quantity is None or not Decimal(str(resolved_quantity)).is_finite() or resolved_quantity <= 0:
        raise ValueError("Укажите количество больше нуля")

    return unit, Decimal(str(resolved_quantity))


def create_pantry_item(
    session: Session, group_id: int, payload: PantryItemCreate, user_id: int, *, commit: bool = True
) -> dict | None:
    """Кладёт продукт в кладовую, заводя справочники, если их ещё нет."""
    name = catalog.capitalized_name(payload.name)
    product, category = catalog.ensure_product(
        session, name, payload.category, payload.product_id, user_id=user_id
    )
    target = None
    if payload.package:
        target_id = payload.unit_id if payload.unit_id is not None else product.id_unit_of_measurement
        target = session.get(UnitOfMeasurement, target_id) if target_id is not None else None
        if target is None:
            raise ValueError("Укажите единицу общего количества")
    total, details = packages.received(session, product.id, target.name if target else None, payload)
    unit, quantity = resolve_unit_and_quantity(
        session,
        product=product,
        unit_id=payload.unit_id,
        quantity=total,
    )

    item = UserGroupProduct(
        **details,
        id_user_group=group_id,
        id_product=product.id,
        product_name=name,
        id_unit_of_measurement=unit.id,
        quantity=quantity,
        price=money(payload.price),
        best_before=payload.best_before,
        estimated_best_before=estimate(session, product, name, payload.best_before, payload.purchased_at),
        id_product_category=category.id,
        id_storage_place=storage.resolve_storage_place_id(
            session,
            product=product,
            name=name,
            category=category.name,
            explicit_id=payload.storage_place_id,
        ),
    )
    session.add(item)
    session.flush()
    line = dict(lot=item.id, amount=str(quantity))
    if not commit:
        return line
    ledger.record(session, group_id, "manual", [line])
    session.commit()

    return get_product(session, group_id, item.id)


class ImportConflict(Exception):
    pass


class ReceiptUndone(ImportConflict):
    def __init__(self, action_id):
        super().__init__("Зачисление чека отменено")
        self.action_id = action_id


def import_products(session: Session, group_id: int, operation_id: str,
                    items: Sequence[PantryItemCreate], user_id: int, *, receipt=False,
                    restore_action_id: int | None = None) -> bool:
    """True при повторе. Ключ, справочники, партии и журнал фиксируются вместе."""
    data = [item.model_dump(mode="json", exclude_unset=True) for item in items]
    fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    if is_receipt(operation_id, marked=receipt):
        lock_receipt_key(session, group_id, operation_id)
        if recorded_purchase(session, group_id, operation_id):
            raise ImportConflict("Этот чек уже оформляли через список покупок. Проверьте историю кладовой.")
    # При гонке INSERT ждёт COMMIT конкурента или сам занимает ключ после ROLLBACK.
    claimed = session.scalar(insert(PantryImport).values(
        group_id=group_id, operation_id=operation_id, fingerprint=fingerprint,
    ).on_conflict_do_nothing().returning(PantryImport.operation_id))
    if claimed is not None and restore_action_id is not None:
        raise ImportConflict("Не найдено отменённое зачисление этого чека")
    if claimed is None:
        # Сериализуем подтверждения и сверяем отмену под той же блокировкой, что ledger.undo.
        previous = session.get(PantryImport, (group_id, operation_id), with_for_update=True)
        action = None
        if previous.receipt_action_id is not None:
            action = session.scalar(select(StockAction).where(
                StockAction.group_id == group_id, StockAction.id == previous.receipt_action_id
            ).with_for_update())
            if action is None:
                raise ImportConflict("Не найдена операция чека. Проверьте историю кладовой")
        if action is not None and action.undone_at is not None:
            if not receipt or restore_action_id != action.id:
                raise ReceiptUndone(action.id)
            # После явного подтверждения допускаем исправленный состав.
        else:
            if restore_action_id is not None and action is None:
                raise ImportConflict("Нет связи с отменённым чеком. Проверьте историю кладовой")
            if previous.fingerprint != fingerprint:
                raise ImportConflict("С этим ключом уже импортированы другие данные")
            return True

    # ensure_product блокирует категории до конца транзакции. Берём их в одном порядке.
    batch = []
    for item in sorted(items, key=lambda row: catalog.name_key(row.category)):
        if item.storage_place_id is not None and session.get(StoragePlace, item.storage_place_id) is None:
            raise ValueError("Место хранения не найдено")
        line = create_pantry_item(session, group_id, item, user_id, commit=False)
        if receipt:
            lot = session.get(UserGroupProduct, line["lot"])
            line.update(receipt=True, price=item.price, place=lot.id_storage_place,
                        expiry=lot.best_before.isoformat() if lot.best_before else None)
            batch.append(line)
        else:
            ledger.record(session, group_id, "manual", [line])
    if batch:
        action = ledger.record(session, group_id, "manual", batch)
        session.flush()
        record = session.get(PantryImport, (group_id, operation_id))
        record.receipt_action_id = action.id
        record.fingerprint = fingerprint
    session.commit()
    return False


def _names_differ(old: str, new: str) -> bool:
    return catalog.name_key(old) != catalog.name_key(new)


def _mark_lot_mistake(session: Session, group_id: int, lot: list[dict]) -> None:
    for item in lot:
        record = session.get(UserGroupProduct, item["id"])
        if record is not None and record.id_user_group == group_id:
            record.is_deleted = True


def _set_lot_remaining(session: Session, lot: list[dict], new_remaining: Decimal) -> None:
    current = sum((Decimal(item["remaining"]) for item in lot), Decimal(0))

    if new_remaining == current:
        return

    if new_remaining > current:
        record = session.get(UserGroupProduct, lot[0]["id"])
        record.quantity = Decimal(record.quantity) + (new_remaining - current)
        session.flush()
        _update_flags(session, lot[0]["id"])
        return

    to_remove = current - new_remaining
    for row in reversed(lot):
        if to_remove <= 0:
            break

        remaining = Decimal(row["remaining"])
        if remaining <= 0:
            continue

        take = min(remaining, to_remove)
        record = session.get(UserGroupProduct, row["id"])
        record.quantity = Decimal(record.quantity) - take
        to_remove -= take
        session.flush()
        _update_flags(session, row["id"])


def review_lot(session, group_id, item_id, payload):
    session.execute(select(UserGroupProduct.id).where(
        UserGroupProduct.id_user_group == group_id, UserGroupProduct.is_deleted.is_not(True),
        UserGroupProduct.is_over.is_not(True)).order_by(UserGroupProduct.id).with_for_update()).all()
    seed = get_product(session, group_id, item_id)
    if not seed or seed["is_deleted"] or seed["is_over"]:
        raise ValueError("Партия недоступна")
    lot = _open_lot(session, group_id, seed)
    merged = _merge_lot(lot)
    if (merged["needs_review"] != payload.expected_review or
            float(merged["remaining"]) != float(payload.expected)):
        raise ValueError("Остаток изменился. Обновите кладовую")
    unknown = payload.remaining is None
    if unknown and merged["needs_review"]:
        raise ValueError("Партия уже ожидает сверки")
    if not unknown:
        _set_lot_remaining(session, lot, payload.remaining)
    lines = []
    for row in lot:
        record = session.get(UserGroupProduct, row["id"])
        record.needs_review = unknown
        actual = record.quantity - (row["quantity"] - row["remaining"])
        lines.append(dict(lot=row["id"], previous=str(row["remaining"]),
                          amount=None if unknown else str(actual)))
    ledger.record(session, group_id, "unknown" if unknown else "correction", lines)
    session.commit()
    return dict(needs_review=unknown, remaining=payload.remaining)


def update_pantry_item(
    session: Session, group_id: int, item_id: int, payload: PantryItemCreate, user_id: int
) -> dict | None:
    """Обновляет лот кладовой; при смене названия старый лот помечается ошибочным."""
    seed = get_product(session, group_id, item_id)

    if seed is None or seed["is_deleted"] or seed["is_over"]:
        return None

    lot = _open_lot(session, group_id, seed)
    new_name = catalog.capitalized_name(payload.name)

    if _names_differ(seed["product_name"], new_name):
        if seed["package_id"]:
            raise ValueError("Для другого товара создайте отдельную партию")
        if seed["brand"] and "brand" not in payload.model_fields_set:
            payload = payload.model_copy(update={"brand": seed["brand"]})
        _mark_lot_mistake(session, group_id, lot)
        return create_pantry_item(session, group_id, payload, user_id)

    product, category = catalog.ensure_product(
        session, new_name, payload.category, payload.product_id, user_id=user_id
    )
    if payload.package is not None:
        raise ValueError("При правке укажите остаток, а не новую фасовку")
    if seed["package_id"] and product.id != seed["id_product"]:
        raise ValueError("Нельзя перенести фасовку на другой товар")
    if "brand" in payload.model_fields_set and len(lot) > 1:
        raise ValueError("Уточните бренд для отдельной партии")
    unit, new_remaining = resolve_unit_and_quantity(
        session,
        product=product,
        unit_id=payload.unit_id,
        quantity=payload.quantity,
    )
    if unit.id != seed["id_unit_of_measurement"]:
        # У расхода и списания нет собственного unit_id. Не меняем смысл истории.
        if any(row["quantity"] != row["remaining"] for row in lot):
            raise ValueError("У партии уже есть расход или списание. Сохраните исходную единицу.")
        lot = [dict(row, remaining=units.convert(row["remaining"], seed["unit"], unit.name))
               for row in lot]
    price = money(payload.price)
    storage_place_id = storage.resolve_storage_place_id(
        session,
        product=product,
        name=new_name,
        category=category.name,
        explicit_id=payload.storage_place_id,
    )

    for index, row in enumerate(lot):
        record = session.get(UserGroupProduct, row["id"])
        record.id_product = product.id
        record.product_name = new_name
        if "brand" in payload.model_fields_set:
            record.brand_id = packages.brand_id(session, payload.brand)
        if unit.id != seed["id_unit_of_measurement"]:
            record.quantity = row["remaining"]
        record.id_unit_of_measurement = unit.id
        record.id_product_category = category.id
        record.id_storage_place = storage_place_id
        if payload.best_before is not None:
            record.estimated_best_before = None
        elif record.best_before is not None or product.id != row["id_product"] or payload.purchased_at:
            record.estimated_best_before = estimate(session, product, new_name, None, payload.purchased_at)
        record.best_before = payload.best_before
        record.price = price if index == 0 else None

    _set_lot_remaining(session, lot, new_remaining)
    ledger.record(session, group_id, "correction", [
        dict(lot=r["id"], amount=str(session.get(UserGroupProduct, r["id"]).quantity -
             (Decimal(r["quantity"]) - Decimal(r["remaining"])) if unit.id == seed["id_unit_of_measurement"]
             else session.get(UserGroupProduct, r["id"]).quantity), previous=str(r["remaining"]))
        for r in lot])
    session.commit()

    updated_seed = get_product(session, group_id, lot[0]["id"])
    if updated_seed is None:
        return None

    return _lot_result(session, group_id, updated_seed)


# Совпадает с SOON_THRESHOLD_DAYS на фронте, если у продукта нет своего порога.
DEFAULT_FIRST_REMINDER_DAYS = 4


def _catalog_days(value) -> int | None:
    if value is None:
        return None
    days = int(value)
    return days if days >= 0 else None


def _days_left(row) -> int:
    return (row["best_before"] - date.today()).days


def _first_threshold(row) -> int:
    days = _catalog_days(row["first_reminder_days"])
    return DEFAULT_FIRST_REMINDER_DAYS if days is None else days


def _in_first_window(row) -> bool:
    return _days_left(row) <= _first_threshold(row)


def _in_second_window(row) -> bool:
    days = _catalog_days(row["second_reminder_days"])
    return days is not None and _days_left(row) <= days


def _reminder_stage(row) -> str | None:
    """Какое напоминание сейчас висит в колокольчике."""
    if row["best_before"] is None:
        return None
    if row.get("first_reminder_seen") is None and _in_first_window(row):
        return "first"
    if (
        row.get("first_reminder_seen") is not None
        and row.get("second_reminder_seen") is None
        and _in_second_window(row)
    ):
        return "second"
    return None


def _attention_rows(session: Session, group_id: int) -> list[dict]:
    rows = []
    for row in list_products(session, group_id):
        item = dict(row)
        stage = _reminder_stage(item)
        if stage is None:
            continue
        item["reminder_stage"] = stage
        rows.append(item)
    return rows


def _stamp_reminders(
    session: Session,
    group_id: int,
    ids: list[int],
    shown_column,
    seen_column=None,
    now: datetime | None = None,
) -> None:
    if not ids:
        return

    values = {shown_column.key: func.coalesce(shown_column, now)}
    where = [
        UserGroupProduct.id.in_(ids),
        UserGroupProduct.id_user_group == group_id,
    ]
    if seen_column is None:
        values = {shown_column.key: now}
        where.append(shown_column.is_(None))
    else:
        values[seen_column.key] = now
        where.append(seen_column.is_(None))

    session.execute(update(UserGroupProduct).where(*where).values(**values))


def list_reminders(session: Session, group_id: int) -> list[dict]:
    """Список колокольчика: помечает shown при первом попадании на этап."""
    rows = _attention_rows(session, group_id)
    now = datetime.now().astimezone()
    first_ids = [
        row["id"]
        for row in rows
        if row["reminder_stage"] == "first" and row.get("first_reminder_shown") is None
    ]
    second_ids = [
        row["id"]
        for row in rows
        if row["reminder_stage"] == "second" and row.get("second_reminder_shown") is None
    ]

    _stamp_reminders(session, group_id, first_ids, UserGroupProduct.first_reminder_shown, now=now)
    _stamp_reminders(
        session, group_id, second_ids, UserGroupProduct.second_reminder_shown, now=now
    )
    if first_ids or second_ids:
        session.commit()
        for row in rows:
            if row["id"] in first_ids:
                row["first_reminder_shown"] = now
            if row["id"] in second_ids:
                row["second_reminder_shown"] = now

    return rows


def mark_reminders_seen(session: Session, group_id: int) -> None:
    """После просмотра списка ставит seen для текущего этапа напоминания."""
    rows = _attention_rows(session, group_id)
    now = datetime.now().astimezone()
    first_ids = [row["id"] for row in rows if row["reminder_stage"] == "first"]
    second_ids = [row["id"] for row in rows if row["reminder_stage"] == "second"]

    _stamp_reminders(
        session,
        group_id,
        first_ids,
        UserGroupProduct.first_reminder_shown,
        UserGroupProduct.first_reminder_seen,
        now,
    )
    _stamp_reminders(
        session,
        group_id,
        second_ids,
        UserGroupProduct.second_reminder_shown,
        UserGroupProduct.second_reminder_seen,
        now,
    )
    if first_ids or second_ids:
        session.commit()


def _total_of(session: Session, model, item_id: int) -> Decimal:
    statement = select(func.coalesce(func.sum(model.quantity), 0)).where(
        model.id_user_group_product == item_id, model.undone_at.is_(None)
    )
    return session.scalar(statement)


def _update_flags(session: Session, item_id: int) -> None:
    """Закрывает строку кладовой, когда весь продукт списан."""
    item = session.get(UserGroupProduct, item_id)
    consumed = _total_of(session, UserGroupProductConsumption, item_id)
    wasted = _total_of(session, UserGroupProductWaste, item_id)

    item.is_over = consumed + wasted >= item.quantity
    item.is_consumed = consumed >= item.quantity
    item.is_wasted = wasted >= item.quantity


def _checked_amount(available, quantity: float | None) -> Decimal:
    if quantity is None:
        raise ValueError("Укажите количество")

    amount = Decimal(str(quantity))
    remaining = Decimal(available)

    if amount > remaining:
        # :f — иначе Decimal печатает круглые числа как 1.5E+2.
        raise ValueError(f"Доступно только {remaining.normalize():f}")

    return amount


class StockConflict(Exception):
    pass


def _write_off_lot(session: Session, group_id: int, item_id: int, quantity: float, model,
                   expected=None, actor=None):
    """Списывает количество с первой строки лота, затем со следующих."""
    session.execute(select(UserGroupProduct.id).where(
        UserGroupProduct.id_user_group == group_id, UserGroupProduct.is_deleted.is_not(True),
        UserGroupProduct.is_over.is_not(True)).order_by(UserGroupProduct.id).with_for_update()).all()
    seed = get_product(session, group_id, item_id)

    if seed is None:
        return None

    lot = _open_lot(session, group_id, seed)
    if expected is not None and (not lot or seed["is_deleted"]):
        raise StockConflict("Партия закончилась или удалена. Обновите кладовую")
    if any(r["needs_review"] for r in lot):
        raise ValueError("Сначала сверьте остаток")
    available = sum((Decimal(row["remaining"]) for row in lot), Decimal(0))
    if expected is not None and float(available) != expected:
        lines = []
        for row in lot:
            session.get(UserGroupProduct, row["id"]).needs_review = True
            lines.append(dict(lot=row["id"], previous=str(row["remaining"]),
                              amount=None, conflict=True, actor=actor))
        ledger.record(session, group_id, "unknown", lines)
        session.commit()
        raise StockConflict(f"Остаток изменился: сейчас {available} {seed['unit']}. "
                            "Повторного списания нет. Обновите кладовую и сверьте остаток")
    amount = _checked_amount(available, quantity)

    write_locked_lot(session, group_id, lot, amount, model, actor, datetime.now())
    session.commit()
    return _lot_result(session, group_id, seed)


def write_locked_lot(session, group_id, lot, amount, model, actor, now, *, food_log=False):
    """Разнести проверенный расход по заблокированным партиям без промежуточного commit."""
    left = amount
    actions = []
    for row in lot:
        if left <= 0:
            break

        take = min(left, Decimal(row["remaining"]))
        if take <= 0:
            continue

        entry = model(id_user_group_product=row["id"], quantity=take, date_time=now)
        session.add(entry)
        session.flush()
        actions.append(dict(lot=row["id"], id=entry.id, amount=str(take), actor=actor))
        if food_log:
            actions[-1]["food_log"] = True
        _update_flags(session, row["id"])
        left -= take

    if left > 0:
        raise StockConflict("Остаток изменился. Обновите кладовую")
    kind = "consumption" if model is UserGroupProductConsumption else "waste"
    return ledger.record(session, group_id, kind, actions)


def consume_product(session: Session, group_id: int, item_id: int, quantity: float,
                    expected=None, actor=None):
    """Записывает потребление и закрывает строку, если продукт закончился."""
    return _write_off_lot(
        session, group_id, item_id, quantity, UserGroupProductConsumption, expected, actor
    )


def waste_product(
    session: Session,
    group_id: int,
    item_id: int,
    reason: str,
    quantity: float | None,
    expected=None, actor=None,
):
    """Списывает испорченный продукт или помечает строку ошибочной."""
    row = get_product(session, group_id, item_id)

    if row is None:
        return None

    if reason == "mistake":
        lot = _open_lot(session, group_id, row)
        for item in lot or [{"id": item_id}]:
            record = session.get(UserGroupProduct, item["id"])
            if record is not None and record.id_user_group == group_id:
                record.is_deleted = True
        session.commit()
        return get_product(session, group_id, item_id)

    return _write_off_lot(session, group_id, item_id, quantity, UserGroupProductWaste, expected, actor)
