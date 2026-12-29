from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_session
from ..dependencies import current_user_id, require_group_member
from ..schemas import PlanDateUpdate, PurchaseCheckout, PurchaseCreate, PurchaseFinish, PurchaseHeaderOut, PurchaseOut
from ..services import catalog, list_sync, plan_check, shopping
from ..schemas import QuantityEdit

router = APIRouter(prefix="/api", tags=["shopping"], dependencies=[Depends(require_group_member)])


def _to_item(row) -> PurchaseOut:
    return PurchaseOut(
        plan_check=row.get("plan_check"),
        plan_quantity=row.get("plan_quantity"),
        author=row["author"],
        edits=row["edits"] or [],
        meal_source=row["meal_source"],
        base_product_id=row["base_product_id"],
        variant_id=row["variant_id"],
        id=row["id"],
        name=catalog.capitalized_name(row["product_name"]),
        quantity=float(row["quantity"]),
        unit=row["unit"],
        category_id=row["id_product_category"],
        category=row["category_name"],
        expires_in=row["expires_in"],
    )


@router.get("/groups/{group_id}/purchases", response_model=list[PurchaseOut])
def purchases(group_id: int, session: Session = Depends(get_session)) -> list[PurchaseOut]:
    return [_to_item(row) for row in shopping.list_purchases(session, group_id)]


@router.get("/groups/{group_id}/purchase/sync")
def sync_list(group_id: int, session: Session = Depends(get_session),
              user_id: int = Depends(current_user_id)):
    header, rows = list_sync.snapshot(session, group_id)
    return dict(actor_id=user_id, group_id=group_id,
                purchase=PurchaseHeaderOut.model_validate(header) if header else None,
                items=[_to_item(r) for r in rows], changes=list_sync.recent(session, group_id))


@router.post("/groups/{group_id}/purchase/manual")
def manual_change(group_id: int, payload: list_sync.ManualChange,
                  session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    try:
        return list_sync.apply_change(session, group_id, user_id, payload)
    except shopping.OperationConflict as error:
        session.rollback()
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        session.rollback()
        raise HTTPException(422, str(error)) from error


@router.get("/groups/{group_id}/purchase/plan-needs")
def plan_needs(group_id: int, start: date, end: date, session: Session = Depends(get_session)):
    if not 0 <= (end - start).days <= 365:
        raise HTTPException(422, "Выберите период от одного до 366 дней")
    return plan_check.period_needs(session, group_id, start, end)


@router.post(
    "/groups/{group_id}/purchases",
    response_model=PurchaseOut,
    status_code=status.HTTP_201_CREATED,
)
def add_purchase(
    group_id: int,
    payload: PurchaseCreate,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> PurchaseOut:
    try:
        created = shopping.create_purchase(session, group_id, payload, user_id)
    except shopping.OperationConflict as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    return _to_item(created)


@router.patch("/groups/{group_id}/purchases/{item_id}", response_model=PurchaseOut)
def edit_quantity(group_id: int, item_id: int, payload: QuantityEdit,
                  session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    try:
        return _to_item(shopping.revise_quantity(session, group_id, item_id, user_id, payload.quantity))
    except shopping.OperationConflict as error:
        raise HTTPException(409, str(error)) from error


@router.delete(
    "/groups/{group_id}/purchases/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_purchase(
    group_id: int,
    item_id: int,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> None:
    if not shopping.delete_purchase_product(session, group_id, item_id, user_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Товар не найден")


@router.get("/groups/{group_id}/purchase", response_model=PurchaseHeaderOut)
def purchase_header(group_id: int, session: Session = Depends(get_session)) -> PurchaseHeaderOut:
    header = shopping.get_purchase_header(session, group_id)
    if header is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Нет запланированной покупки")

    return header


@router.patch("/groups/{group_id}/purchase/plan", response_model=PurchaseHeaderOut)
def set_plan_date(
    group_id: int,
    payload: PlanDateUpdate,
    session: Session = Depends(get_session),
    user_id: int = Depends(current_user_id),
) -> PurchaseHeaderOut:
    return shopping.set_plan_date(session, group_id, payload.plan_date, user_id)


@router.post(
    "/groups/{group_id}/purchase/checkout",
    status_code=status.HTTP_204_NO_CONTENT,
)
def checkout_purchase(
    group_id: int,
    payload: PurchaseCheckout,
    user_id: int = Depends(current_user_id),
    session: Session = Depends(get_session),
) -> None:
    try:
        shopping.checkout_purchase(session, group_id, payload, user_id)
    except shopping.OperationConflict as error:
        raise HTTPException(409, str(error)) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error


@router.get("/groups/{group_id}/purchase/versions")
def list_versions(group_id: int, session: Session = Depends(get_session)):
    return shopping.versions(session,group_id)


@router.post("/groups/{group_id}/purchase/{purchase_id}/approve")
def approve(group_id: int, purchase_id: int, payload: PurchaseFinish,
            session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    result = shopping.approve(session,group_id,purchase_id,payload.pending_ids,user_id)
    if not result:
        raise HTTPException(409,"Состав списка изменился. Проверьте позиции.")
    return result


@router.post("/groups/{group_id}/purchase/{purchase_id}/repeat/{version_id}", response_model=PurchaseHeaderOut)
def repeat(group_id: int, purchase_id: int, version_id: int,
           session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    result = shopping.repeat_list(session,group_id,version_id,purchase_id,user_id)
    if not result:
        raise HTTPException(409,"Нужна новая закупка без ранее добавленных строк.")
    return result


@router.get("/groups/{group_id}/purchase/status", response_model=PurchaseHeaderOut | None)
def purchase_status(group_id: int, session: Session = Depends(get_session)):
    return shopping.purchase_state(session, group_id)


@router.post("/groups/{group_id}/purchase/{purchase_id}/cancel", response_model=PurchaseHeaderOut)
def cancel_purchase(group_id: int, purchase_id: int, session: Session = Depends(get_session),
                    user_id: int = Depends(current_user_id)):
    purchase = shopping.cancel_purchase(session, group_id, purchase_id, user_id)
    if purchase is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Закупка уже закрыта или изменилась")
    return purchase


@router.post("/groups/{group_id}/purchase/{purchase_id}/finish", response_model=PurchaseHeaderOut)
def finish_purchase(group_id: int, purchase_id: int, payload: PurchaseFinish,
                    session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    purchase = shopping.finish_purchase(session, group_id, purchase_id, payload.pending_ids, user_id=user_id)
    if purchase is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Закупка изменилась. Проверьте список ещё раз.")
    return purchase


@router.post("/groups/{group_id}/purchase/{purchase_id}/next", response_model=PurchaseHeaderOut,
             status_code=status.HTTP_201_CREATED)
def next_purchase(group_id: int, purchase_id: int, payload: PurchaseFinish,
                  session: Session = Depends(get_session), user_id: int = Depends(current_user_id)):
    purchase = shopping.finish_purchase(session, group_id, purchase_id, payload.pending_ids,
                                        start_new=True, user_id=user_id)
    if purchase is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Закупка изменилась. Проверьте список ещё раз.")
    return purchase
