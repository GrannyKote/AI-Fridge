from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_session
from ..models import HouseholdAlias, User
from ..dependencies import current_user_id, require_group_member
from ..schemas import (
    BaseProductOut,
    BaseStockOut,
    HouseholdAliasConfirm,
    HouseholdAliasOut,
    ReceiptLine,
    ReceiptPreview,
    CategoryOut,
    ConsumptionCreate,
    LotReview,
    PantryItemCreate,
    PantryItemOut,
    PantryItemUpdate,
    PantryMoveCreate,
    PlaceOut,
    ProductSuggestionOut,
    UnitOut,
    UsageStatsOut,
    WasteCreate,
)
from ..services import catalog, ledger, pantry, receipt_names, stats
from ..services.units import scale

router = APIRouter(prefix="/api", tags=["pantry"])


def _to_item(row) -> PantryItemOut:
    return PantryItemOut(
        needs_review=row["needs_review"],
        brand=row["brand"],
        package=None if row["package_id"] is None else dict(
            id=row["package_id"], kind=row["package_kind"], count=row["package_count"],
            size=row["package_size"], unit=row["package_unit"]),
        base_product_id=row["base_product_id"],
        variant_id=row["variant_id"],
        id=row["id"],
        product_id=row["id_product"],
        name=catalog.capitalized_name(row["product_name"]),
        quantity=float(row["quantity"]),
        remaining=float(row["remaining"]),
        price=None if row["price"] is None else float(row["price"]),
        unit=row["unit"],
        unit_id=row["id_unit_of_measurement"],
        category_id=row["id_product_category"],
        category=row["category_name"],
        storage_place_id=row["id_storage_place"],
        storage_place=row["storage_place"],
        best_before=row["best_before"],
        estimated_best_before=row["estimated_best_before"],
        first_reminder_days=row["first_reminder_days"],
        second_reminder_days=row["second_reminder_days"],
        first_reminder_shown=row["first_reminder_shown"],
        first_reminder_seen=row["first_reminder_seen"],
        second_reminder_shown=row["second_reminder_shown"],
        second_reminder_seen=row["second_reminder_seen"],
        is_consumed=bool(row["is_consumed"]),
        is_wasted=bool(row["is_wasted"]),
        is_deleted=bool(row["is_deleted"]),
        is_over=bool(row["is_over"]),
    )


@router.get("/categories", response_model=list[CategoryOut])
def categories(session: Session = Depends(get_session)) -> list[CategoryOut]:
    return [CategoryOut.model_validate(item) for item in pantry.list_categories(session)]


@router.get("/units", response_model=list[UnitOut])
def units(session: Session = Depends(get_session)) -> list[UnitOut]:
    result = []
    for item in pantry.list_units(session):
        base, factor = scale(item.name) or (None, None)
        result.append(UnitOut(id=item.id, name=item.name, base_unit=base, factor=factor))
    return result


@router.get("/places", response_model=list[PlaceOut])
def places(session: Session = Depends(get_session)) -> list[PlaceOut]:
    return [PlaceOut.model_validate(item) for item in pantry.list_places(session)]


@router.get("/catalog/bases", response_model=list[BaseProductOut])
def base_products(session: Session = Depends(get_session)):
    return catalog.hierarchy(session)


@router.get("/products/search", response_model=list[ProductSuggestionOut])
def search_products(
    query: str = Query(default="", max_length=512),
    limit: int = Query(default=5, ge=1, le=20),
    session: Session = Depends(get_session),
) -> list[ProductSuggestionOut]:
    items: list[ProductSuggestionOut] = []
    for row in pantry.search_products(session, query, limit):
        quantity = row.get("quantity")
        items.append(
            ProductSuggestionOut(
                base_product_id=row["base_product_id"],
                variant_id=row["variant_id"],
                id=row["id"],
                name=catalog.capitalized_name(row["name"]),
                category_id=row.get("category_id"),
                category=row.get("category"),
                expires_in=row.get("expires_in"),
                storage_place_id=row.get("storage_place_id"),
                unit_id=row.get("unit_id"),
                quantity=None if quantity is None else float(quantity),
            )
        )
    return items


group_router = APIRouter(dependencies=[Depends(require_group_member)])


@group_router.post("/groups/{group_id}/products/{item_id}/review")
def review_lot(group_id: int, item_id: int, payload: LotReview, session: Session = Depends(get_session)):
    try:
        return pantry.review_lot(session, group_id, item_id, payload)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@group_router.get("/groups/{group_id}/stock-actions")
def stock_actions(group_id: int, before: int | None = None, session: Session = Depends(get_session)):
    return ledger.history(session, group_id, before)


@group_router.post("/groups/{group_id}/stock-actions/{action_id}/undo")
def undo_action(group_id: int, action_id: int, session: Session = Depends(get_session)):
    try:
        row = ledger.undo(session, group_id, action_id)
    except ValueError as error:
        session.rollback()
        raise HTTPException(409, str(error)) from error
    if not row:
        raise HTTPException(404, "Операция не найдена")
    return row


@group_router.get("/groups/{group_id}/products", response_model=list[PantryItemOut])
def products(group_id: int, session: Session = Depends(get_session)) -> list[PantryItemOut]:
    return [_to_item(row) for row in pantry.merge_lots(pantry.list_products(session, group_id))]


@group_router.get("/groups/{group_id}/reminders", response_model=list[PantryItemOut])
def reminders(group_id: int, session: Session = Depends(get_session)) -> list[PantryItemOut]:
    return [_to_item(row) for row in pantry.merge_lots(pantry.list_reminders(session, group_id))]


@group_router.post("/groups/{group_id}/reminders/seen", status_code=status.HTTP_204_NO_CONTENT)
def reminders_seen(group_id: int, session: Session = Depends(get_session)) -> None:
    pantry.mark_reminders_seen(session, group_id)


@group_router.post(
    "/groups/{group_id}/products",
    response_model=PantryItemOut,
    status_code=status.HTTP_201_CREATED,
)
def add_product(
    group_id: int,
    payload: PantryItemCreate,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> PantryItemOut:
    try:
        created = pantry.create_pantry_item(session, group_id, payload, user_id)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    return _to_item(created)


class ImportItem(PantryItemCreate):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    unit_id: int = Field(gt=0)
    quantity: float = Field(gt=0)


class PantryImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    receipt: bool = False
    restore_action_id: int | None = Field(default=None, gt=0, strict=True)
    operation_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{16,80}$")
    items: list[ImportItem] = Field(min_length=1, max_length=100)


class PantryImportResult(BaseModel):
    added: int
    replayed: bool


@group_router.post("/groups/{group_id}/products/import")
def import_products(
    group_id: int,
    payload: PantryImportRequest,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> PantryImportResult:
    try:
        replayed = pantry.import_products(session, group_id, payload.operation_id, payload.items, user_id,
                                          receipt=payload.receipt, restore_action_id=payload.restore_action_id)
    except pantry.ReceiptUndone as error:
        raise HTTPException(409, {"code": "receipt_undone", "action_id": error.action_id}) from error
    except pantry.ImportConflict as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return PantryImportResult(added=len(payload.items), replayed=replayed)


@group_router.patch("/groups/{group_id}/products/{item_id}", response_model=PantryItemOut)
def update_product(
    group_id: int,
    item_id: int,
    payload: PantryItemUpdate,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> PantryItemOut:
    try:
        updated = pantry.update_pantry_item(session, group_id, item_id, payload, user_id)
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Продукт не найден")

    return _to_item(updated)


@group_router.post("/groups/{group_id}/products/move", response_model=list[PantryItemOut])
def move_products(
    group_id: int,
    payload: PantryMoveCreate,
    session: Session = Depends(get_session),
) -> list[PantryItemOut]:
    try:
        updated = pantry.move_storage_places(
            session, group_id, payload.item_ids, payload.storage_place_id
        )
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    if not updated:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Продукты не найдены")

    return [_to_item(row) for row in updated]


@group_router.post(
    "/groups/{group_id}/products/{item_id}/consumption",
    response_model=PantryItemOut,
    status_code=status.HTTP_201_CREATED,
)
def consume_product(
    group_id: int,
    item_id: int,
    payload: ConsumptionCreate,
    user_id: int = Depends(current_user_id),
    session: Session = Depends(get_session),
) -> PantryItemOut:
    try:
        updated = pantry.consume_product(session, group_id, item_id, payload.quantity,
                                         payload.expected, session.get(User, user_id).login)
    except pantry.StockConflict as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Продукт не найден")

    return _to_item(updated)


@group_router.get("/groups/{group_id}/usage", response_model=UsageStatsOut)
def usage_stats(
    group_id: int,
    period: Literal["day", "week", "month", "quarter", "year"] = "week",
    session: Session = Depends(get_session),
) -> UsageStatsOut:
    return UsageStatsOut(**stats.usage(session, group_id, period))


@group_router.post(
    "/groups/{group_id}/products/{item_id}/waste",
    response_model=PantryItemOut,
    status_code=status.HTTP_201_CREATED,
)
def waste_product(
    group_id: int,
    item_id: int,
    payload: WasteCreate,
    user_id: int = Depends(current_user_id),
    session: Session = Depends(get_session),
) -> PantryItemOut:
    try:
        updated = pantry.waste_product(
            session, group_id, item_id, payload.reason, payload.quantity,
            payload.expected, session.get(User, user_id).login
        )
    except pantry.StockConflict as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Продукт не найден")

    return _to_item(updated)


@group_router.get("/groups/{group_id}/base-stock", response_model=list[BaseStockOut])
def base_stock(group_id: int, session: Session = Depends(get_session)):
    return pantry.base_stock(session, group_id)


@group_router.post("/groups/{group_id}/catalog/receipt-preview", response_model=ReceiptPreview)
def group_receipt_preview(group_id: int, payload: ReceiptLine, session: Session = Depends(get_session)):
    from ..services.access import require_calculation
    require_calculation(session, group_id)
    return receipt_names.preview(session, payload.text, group_id)


@group_router.get("/groups/{group_id}/catalog/aliases", response_model=list[HouseholdAliasOut])
def group_aliases(group_id: int, session: Session = Depends(get_session)):
    return session.scalars(select(HouseholdAlias).where(
        HouseholdAlias.id_user_group == group_id
    ).order_by(HouseholdAlias.name_key)).all()


@group_router.put("/groups/{group_id}/catalog/aliases", response_model=HouseholdAliasOut)
def confirm_alias(group_id: int, payload: HouseholdAliasConfirm,
                  session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    try:
        return receipt_names.confirm(session, group_id, user_id, payload)
    except receipt_names.AliasConflict as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@group_router.delete("/groups/{group_id}/catalog/aliases/{alias_id}", status_code=204)
def forget_alias(group_id: int, alias_id: int, session: Session = Depends(get_session)) -> Response:
    if not receipt_names.forget(session, group_id, alias_id):
        raise HTTPException(404, "Соответствие не найдено. Разберите строку заново.")
    return Response(status_code=204)


router.include_router(group_router)


@router.post("/catalog/receipt-preview", response_model=ReceiptPreview)
def receipt_preview(payload: ReceiptLine, session: Session = Depends(get_session),
                    _: int = Depends(current_user_id)):
    from ..config import settings
    if settings.commercial_access and not settings.is_demo:
        raise HTTPException(403, "Для расчёта выберите семью")
    return receipt_names.preview(session, payload.text)
