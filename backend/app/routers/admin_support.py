"""Очередь поддержки: чтение, ответ и решение обращения независимы."""
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictInt
from sqlalchemy import case, func, select, true
from sqlalchemy.orm import Session, aliased

from ..admin_access import AdminDB, admin_guard
from ..models import Feedback, PersonalNews, User
from ..services import feedback as feedback_service
from ..support_models import SupportTicket

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[admin_guard])
POLICY = {
    "list_support_queue": ("feedback", None, "support"),
    "get_support_ticket": ("feedback", "feedback_id", "support"),
    "update_support_ticket": ("feedback", "feedback_id", "support"),
}

Status = Literal["new", "in_progress", "waiting", "resolved"]
Priority = Literal["low", "normal", "high", "urgent"]
QueueFilter = Literal["all", "open", "overdue", "mine", "unanswered", "unassigned", "urgent", Status]
DEFAULT_TERM = timedelta(hours=24)


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: StrictInt = Field(ge=0)
    status: Status
    priority: Priority
    assignee_id: StrictInt | None = Field(ge=1, le=2147483647)
    due_at: AwareDatetime


def _can_handle(staff):
    return staff.is_admin.is_(True) & staff.admin_role.in_(("owner", "support"))


def _queue(now: datetime):
    # Старые обращения без записи в support_ticket тоже участвуют в очереди.
    # feedback.datetime_created раньше записывался как datetime.now() без зоны.
    staff = aliased(User)
    status = func.coalesce(SupportTicket.status, "new")
    priority = func.coalesce(SupportTicket.priority, "normal")
    past = case(
        (SupportTicket.due_at.is_not(None), SupportTicket.due_at < now),
        else_=Feedback.datetime_created < (now - DEFAULT_TERM).astimezone().replace(tzinfo=None),
    )
    answered = select(PersonalNews.id).where(
        PersonalNews.id_feedback == Feedback.id, PersonalNews.id_user == Feedback.id_user,
    ).exists()
    return (
        select(Feedback.id, Feedback.datetime_created, status.label("status"), priority.label("priority"),
               staff.id.label("assignee_id"), SupportTicket.due_at, SupportTicket.version,
               ((status != "resolved") & past).label("overdue"), answered.label("answered"))
        .select_from(Feedback).join(User, User.id == Feedback.id_user)
        .outerjoin(SupportTicket, SupportTicket.feedback_id == Feedback.id)
        .outerjoin(staff, (staff.id == SupportTicket.assignee_id) & _can_handle(staff))
        .subquery()
    )


def _filters(q):
    active = q.status != "resolved"
    return {
        "open": active,
        "overdue": q.overdue,
        "unanswered": active & ~q.answered,
        "unassigned": active & q.assignee_id.is_(None),
        "urgent": active & (q.priority == "urgent"),
    }


def queue_counts(session: Session) -> dict[str, int]:
    """Сводка без логинов, сообщений и назначений конкретным сотрудникам."""
    queue = _queue(datetime.now(timezone.utc))
    counts = [func.count().filter(rule).label(key) for key, rule in _filters(queue.c).items()]
    return dict(session.execute(select(*counts).select_from(queue)).mappings().one())


def _fields(row):
    data = dict(row)
    data["datetime_created"] = data["datetime_created"].astimezone(timezone.utc)
    data["due_at"] = data["due_at"] or data["datetime_created"] + DEFAULT_TERM
    data["version"] = data["version"] or 0
    return data


def _ticket(session: Session, feedback_id: int):
    queue = _queue(datetime.now(timezone.utc))
    row = session.execute(select(queue).where(queue.c.id == feedback_id)).mappings().one_or_none()
    if not row:
        raise HTTPException(404, "Обращение не найдено")
    return _fields(row)


@router.get("/support")
def list_support_queue(session: AdminDB, filter: QueueFilter = "open",
                       page: int = Query(1, ge=1, le=1000000),
                       limit: int = Query(30, ge=1, le=100)):
    queue = _queue(datetime.now(timezone.utc))
    q = queue.c
    filters = _filters(q)
    filters["all"] = true()
    filters["mine"] = filters["open"] & (q.assignee_id == session.info["audit"].actor_id)
    rank = case({"urgent": 0, "high": 1, "normal": 2}, value=q.priority, else_=3)
    rows = session.execute(
        select(queue, User.login, Feedback.is_seen, Feedback.feedback_text)
        .join(Feedback, Feedback.id == q.id).join(User, User.id == Feedback.id_user)
        .where(filters.get(filter, q.status == filter))
        .order_by((q.status == "resolved").asc(), q.overdue.desc(), rank, q.datetime_created, q.id)
        .offset((page - 1) * limit).limit(limit + 1)
    ).mappings().all()
    items = []
    for row in rows[:limit]:
        item = _fields(row)
        item["text_preview"] = feedback_service.text_preview(item.pop("feedback_text"))
        item["is_seen"] = bool(item["is_seen"])
        items.append(item)
    return {"items": items, "has_more": len(rows) > limit}


@router.get("/support/{feedback_id}")
def get_support_ticket(feedback_id: int, session: AdminDB):
    detail = feedback_service.get_for_admin(session, feedback_id)
    if detail is None:
        raise HTTPException(404, "Обращение не найдено")
    # Список назначений не даёт поддержке доступ ко всему справочнику пользователей.
    staff = session.execute(select(User.id, User.admin_role).where(_can_handle(User)).order_by(User.id))
    replies = session.execute(
        select(PersonalNews.id, PersonalNews.id_user_created.label("actor_id"),
               PersonalNews.datetime_created, PersonalNews.header, PersonalNews.body, PersonalNews.datetime_seen)
        .join(Feedback, Feedback.id == PersonalNews.id_feedback)
        .where(Feedback.id == feedback_id, PersonalNews.id_user == Feedback.id_user)
        .order_by(PersonalNews.datetime_created, PersonalNews.id)
    )
    return {**detail, **_ticket(session, feedback_id),
            "staff": [dict(row) for row in staff.mappings()],
            "replies": [dict(row) for row in replies.mappings()]}


@router.patch("/support/{feedback_id}")
def update_support_ticket(feedback_id: int, payload: TicketUpdate, session: AdminDB):
    # Блокируем исходное обращение: при первой правке support_ticket ещё нет.
    found = session.scalar(select(Feedback.id).where(Feedback.id == feedback_id).with_for_update())
    if found is None:
        raise HTTPException(404, "Обращение не найдено")
    ticket = session.get(SupportTicket, feedback_id)
    if payload.expected_version != (ticket.version if ticket else 0):
        raise HTTPException(409, "Другой сотрудник изменил обращение. Обновите карточку.")
    if payload.assignee_id is not None:
        staff = session.scalar(select(User.id).where(
            User.id == payload.assignee_id, _can_handle(User)).with_for_update(read=True))
        if staff is None:
            raise HTTPException(422, "Выберите действующего сотрудника поддержки или владельца")
    if ticket is None:
        ticket = SupportTicket(feedback_id=feedback_id)
        session.add(ticket)
    ticket.status = payload.status
    ticket.priority = payload.priority
    ticket.assignee_id = payload.assignee_id
    ticket.due_at = payload.due_at
    ticket.version = payload.expected_version + 1
    session.flush()
    return _ticket(session, feedback_id)
