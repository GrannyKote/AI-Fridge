"""Voluntary browser bindings and prepared-meal reminders. No automatic sends."""
import base64
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import DateTime, ForeignKey, String, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Mapped, mapped_column

from ..config import settings
from ..database import Base
from ..models import SCHEMA, User, UserGroup, UserGroupUser
from ..pilot_models import Enrollment
from .access import decision

MOSCOW = ZoneInfo("Europe/Moscow")
LIFETIME = timedelta(days=90)
ENDPOINT = re.compile(
    r"https://(?:fcm\.googleapis\.com/fcm/send/|"
    r"updates\.push\.services\.mozilla\.com/wpush/v2/|web\.push\.apple\.com/)"
    r"[a-zA-Z0-9_:-]{16,2000}"
)


class Subscription(Base):
    __tablename__ = "push_subscription"
    __table_args__ = {"schema": SCHEMA}
    binding_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id", ondelete="CASCADE"))
    member_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group_user.id", ondelete="CASCADE"))
    enrollment_id: Mapped[int | None] = mapped_column(ForeignKey(
        f"{SCHEMA}.pilot_enrollment.group_id", ondelete="CASCADE"))
    endpoint_digest: Mapped[str] = mapped_column(String(64), unique=True)
    sealed: Mapped[bytes]
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempt_day: Mapped[date | None]


def valid_endpoint(value):
    return isinstance(value, str) and len(value) <= 2048 and ENDPOINT.fullmatch(value) is not None


def _decode(value, length):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,90}", value):
        return None
    raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    if len(raw) != length or base64.urlsafe_b64encode(raw).decode().rstrip("=") != value:
        return None
    return raw


def valid_key(value):
    try:
        raw = _decode(value, 65)
        if not raw or raw[0] != 4:
            return False
        from cryptography.hazmat.primitives.asymmetric import ec
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
        return True
    except (ValueError, ImportError):
        return False


def valid_keys(keys):
    try:
        return (isinstance(keys, dict) and set(keys) == {"auth", "p256dh"}
                and valid_key(keys["p256dh"]) and bool(_decode(keys["auth"], 16)))
    except ValueError:
        return False


def digest(endpoint):
    return sha256(endpoint.encode("ascii")).hexdigest()


def cipher():
    from cryptography.fernet import Fernet
    return Fernet(Path(settings.push_storage_key_file).read_bytes().strip())


def enabled():
    return (settings.push_enabled and not settings.is_demo and valid_key(settings.push_public_key)
            and Path(settings.push_storage_key_file).is_absolute()
            and Path(settings.push_storage_key_file).is_file())


def allowed(db, group, user_id, at):
    if not group or group.data_mode != "real" or group.pilot_withdrawn:
        return False
    user = db.get(User, user_id)
    if not user or user.is_admin:
        return False
    if group.access_source == "RESEARCH":
        from .pilot import _confirmed, _current, _eligible
        row = db.get(Enrollment, group.id)
        return bool(row and row.user_id == user_id and row.started_at == group.trial_start_at
                    and _current(row) and _confirmed(db, group.id) and _eligible(db, group, user_id)
                    and decision(group, at) == "research")
    return True


def membership(db, group_id, user_id):
    return db.scalar(select(UserGroupUser.id).where(UserGroupUser.id_user_group == group_id,
        UserGroupUser.id_user == user_id).order_by(UserGroupUser.id).limit(1).with_for_update(read=True))


def owner(group_id, user_id):
    return (Subscription.group_id == group_id, Subscription.user_id == user_id)


def status(db, group_id, user_id, endpoint):
    binding = db.scalar(select(Subscription.binding_id).where(
        *owner(group_id, user_id), Subscription.endpoint_digest == digest(endpoint),
        Subscription.consented_at > datetime.now(timezone.utc) - LIFETIME))
    return {"subscribed": bool(binding), "binding_id": binding}


def unsubscribe(db, group_id, user_id, endpoint):
    db.execute(delete(Subscription).where(*owner(group_id, user_id),
                                         Subscription.endpoint_digest == digest(endpoint)))
    db.commit()
    return {"subscribed": False}


def subscribe(db, group_id, user_id, endpoint, keys):
    group = db.get(UserGroup, group_id, with_for_update=True)
    member_id = membership(db, group_id, user_id)
    at = datetime.now(timezone.utc)
    if not enabled() or not member_id or not allowed(db, group, user_id, at):
        raise HTTPException(409, "Фоновые уведомления сейчас отключены.")
    if not valid_endpoint(endpoint) or not valid_keys(keys):
        raise HTTPException(422, "Неподдерживаемая подписка браузера.")
    address = digest(endpoint)
    enrollment_id = group_id if group.access_source == "RESEARCH" else None
    existing = db.scalar(select(Subscription).where(Subscription.endpoint_digest == address).with_for_update())
    if existing and (existing.user_id != user_id or existing.group_id != group_id):
        raise HTTPException(409, "Отключите прежнюю подписку в браузере и повторите.")
    if not existing and db.scalar(select(func.count()).select_from(Subscription)
            .where(*owner(group_id, user_id), Subscription.consented_at > at - LIFETIME)) >= 8:
        raise HTTPException(409, "Сначала отключите уведомления на одном из других устройств.")
    binding = existing.binding_id if existing and existing.consented_at > at - LIFETIME else uuid4().hex
    data = {"endpoint": endpoint, "keys": keys, "binding_id": binding, "group_id": group_id,
            "user_id": user_id, "public_key": settings.push_public_key}
    try:
        sealed = cipher().encrypt(json.dumps(data).encode())
    except Exception:
        raise HTTPException(503, "Не удалось сохранить подписку.") from None
    if existing:
        existing.binding_id, existing.sealed, existing.consented_at = binding, sealed, at
        existing.member_id, existing.enrollment_id = member_id, enrollment_id
    else:
        created = db.scalar(insert(Subscription).values(
            binding_id=binding, group_id=group_id, user_id=user_id, endpoint_digest=address,
            member_id=member_id, enrollment_id=enrollment_id,
            sealed=sealed, consented_at=at,
        ).on_conflict_do_nothing().returning(Subscription.binding_id))
        if not created:
            raise HTTPException(409, "Подписка изменилась. Обновите её состояние.")
    db.commit()
    return {"subscribed": True, "binding_id": binding}
