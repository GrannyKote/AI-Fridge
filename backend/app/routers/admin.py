from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from ..models import AdminAudit, ProductAlias, User

from ..admin_access import AdminDB, admin_guard, created
from ..dependencies import current_user_id
from ..schemas import (
    ProductClassification,
    AliasCreate,
    AliasOut,
    BaseProductCreate,
    ProductVariantCreate,
    AdminFeedbackDetailOut,
    AdminFeedbackListItemOut,
    AdminFeedbackReplyCreate,
    AdminFeedbackReplyOut,
    AdminNewsListItemOut,
    AdminNewsOut,
    AdminNewsUpdate,
    AdminNewsViewerOut,
    AdminUserListItemOut,
    AdminUserPasswordUpdate,
    AdminRoleUpdate,
    AuditPage,
)
from ..services import catalog, pilot, receipt_names
from ..services import feedback as feedback_service
from ..services import news as news_service
from ..services import users as users_service

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[admin_guard])


@router.get("/pilot")
def aggregates(session: AdminDB):
    data = pilot.cohorts(session)
    if session.info["audit"].actor_role == "analyst":
        data["cohorts"] = [row for row in data["cohorts"] if row["started"] >= 5]
    return data


@router.get("/audit", response_model=AuditPage)
def list_audit(session: AdminDB, limit: int = Query(30, ge=1, le=100),
               before_id: int | None = Query(None, ge=1, le=2147483647)):
    query = select(AdminAudit).order_by(AdminAudit.id.desc())
    if before_id is not None:
        query = query.where(AdminAudit.id < before_id)
    rows = session.scalars(query.limit(limit + 1)).all()
    return AuditPage(items=rows[:limit], next_before_id=rows[limit - 1].id if len(rows) > limit else None)


@router.patch("/users/{user_id}/role", response_model=AdminUserListItemOut)
def change_role(user_id: int, payload: AdminRoleUpdate, session: AdminDB):
    event = session.info["audit"]
    if event.actor_id == user_id:
        raise HTTPException(409, "Нельзя менять собственную роль")
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(404, "Пользователь не найден")
    if payload.expected_role != user.admin_role:
        raise HTTPException(409, "Права уже изменены. Обновите список пользователей")
    if payload.admin_role == user.admin_role:
        raise HTTPException(409, "Эта роль уже установлена")
    event.reason = payload.reason
    event.old_role, event.new_role = user.admin_role, payload.admin_role
    user.admin_role = payload.admin_role
    user.is_admin = payload.admin_role is not None
    session.flush()
    return users_service.list_for_admin(session, user_id=user_id)[0]


@router.post("/catalog/bases", status_code=201)
def create_base(payload: BaseProductCreate, session: AdminDB):
    try:
        return created(session, catalog.add_entry(session, payload))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/catalog/bases/{base_id}/variants", status_code=201)
def create_variant(base_id: int, payload: ProductVariantCreate,
                   session: AdminDB):
    try:
        return created(session, catalog.add_entry(session, payload, base_id))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.put("/products/{product_id}/classification", status_code=204)
def set_classification(
    product_id: int, payload: ProductClassification,
    session: AdminDB,
) -> Response:
    try:
        catalog.bind_product(session, product_id, payload.base_product_id, payload.variant_id)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return Response(status_code=204)


@router.get("/users", response_model=list[AdminUserListItemOut])
def list_users(
    session: AdminDB,
) -> list[AdminUserListItemOut]:
    return [AdminUserListItemOut(**row) for row in users_service.list_for_admin(session)]


@router.patch("/users/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def update_user_password(
    user_id: int,
    payload: AdminUserPasswordUpdate,
    session: AdminDB,
) -> None:
    if users_service.set_password(session, user_id, payload.password) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Пользователь не найден")


@router.get("/feedback", response_model=list[AdminFeedbackListItemOut])
def list_feedback(
    session: AdminDB,
) -> list[AdminFeedbackListItemOut]:
    return [AdminFeedbackListItemOut(**row) for row in feedback_service.list_for_admin(session)]


@router.get("/feedback/{feedback_id}", response_model=AdminFeedbackDetailOut)
def get_feedback(
    feedback_id: int,
    session: AdminDB,
) -> AdminFeedbackDetailOut:
    row = feedback_service.get_for_admin(session, feedback_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Отзыв не найден")
    return AdminFeedbackDetailOut(**row)


@router.get("/feedback/{feedback_id}/items/{item_id}")
def get_feedback_item(
    feedback_id: int,
    item_id: int,
    session: AdminDB,
    download: bool = Query(default=False),
) -> Response:
    row = feedback_service.get_item_for_admin(session, feedback_id, item_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Изображение не найдено")

    data, media_type, extension = row
    disposition = "attachment" if download else "inline"
    filename = f"feedback-{feedback_id}-{item_id}.{extension}"
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "no-store", "Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


@router.post(
    "/feedback/{feedback_id}/reply",
    response_model=AdminFeedbackReplyOut,
    status_code=status.HTTP_201_CREATED,
)
def reply_to_feedback(
    feedback_id: int,
    payload: AdminFeedbackReplyCreate,
    session: AdminDB,
    admin_id: int = Depends(current_user_id),
) -> AdminFeedbackReplyOut:
    try:
        reply = feedback_service.create_reply(
            session,
            admin_id,
            feedback_id,
            payload.header,
            payload.body,
        )
    except ValueError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error

    if reply is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Отзыв не найден")
    return AdminFeedbackReplyOut(id=reply.id)


def _to_out(item) -> AdminNewsOut:
    return AdminNewsOut(id=item.id, header=item.header, body=item.body or "")


@router.post("/news", response_model=AdminNewsOut, status_code=status.HTTP_201_CREATED)
def create_news(
    payload: AdminNewsUpdate,
    session: AdminDB,
    admin_id: int = Depends(current_user_id),
) -> AdminNewsOut:
    item = news_service.create_news(session, admin_id, payload.header, payload.body)
    return _to_out(created(session, item))


@router.get("/news", response_model=list[AdminNewsListItemOut])
def list_news(
    session: AdminDB,
) -> list[AdminNewsListItemOut]:
    return [
        AdminNewsListItemOut(id=item.id, header=item.header)
        for item in news_service.list_all(session)
    ]


@router.get("/news/{news_id}/seen", response_model=list[AdminNewsViewerOut])
def list_news_viewers(
    news_id: int,
    session: AdminDB,
) -> list[AdminNewsViewerOut]:
    rows = news_service.list_news_viewers(session, news_id)
    if rows is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Новость не найдена")
    return [AdminNewsViewerOut(**row) for row in rows]


@router.get("/news/{news_id}", response_model=AdminNewsOut)
def get_news(
    news_id: int,
    session: AdminDB,
) -> AdminNewsOut:
    item = news_service.get_news(session, news_id)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Новость не найдена")
    return _to_out(item)


@router.patch("/news/{news_id}", response_model=AdminNewsOut)
def update_news(
    news_id: int,
    payload: AdminNewsUpdate,
    session: AdminDB,
    admin_id: int = Depends(current_user_id),
) -> AdminNewsOut:
    item = news_service.update_news(
        session,
        admin_id,
        news_id,
        payload.header,
        payload.body,
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Новость не найдена")
    return _to_out(item)


@router.delete("/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_news(
    news_id: int,
    session: AdminDB,
    admin_id: int = Depends(current_user_id),
) -> None:
    if not news_service.delete_news(session, admin_id, news_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Новость не найдена")


@router.get("/catalog/aliases", response_model=list[AliasOut])
def aliases(session: AdminDB):
    return session.scalars(select(ProductAlias).order_by(ProductAlias.name_key, ProductAlias.id)).all()


@router.post("/catalog/aliases", response_model=AliasOut, status_code=201)
def add_alias(payload: AliasCreate, session: AdminDB):
    try:
        return created(session, receipt_names.save_alias(session, payload))
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.delete("/catalog/aliases/{alias_id}", status_code=204)
def delete_alias(alias_id: int, session: AdminDB) -> Response:
    entry = session.get(ProductAlias, alias_id)
    if entry is None:
        raise HTTPException(404, "Синоним не найден")
    session.delete(entry)
    session.commit()
    return Response(status_code=204)
