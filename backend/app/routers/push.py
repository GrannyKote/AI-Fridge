"""No endpoint or subscription secret in paths, responses or validation errors."""
from datetime import datetime, timezone
import json
import logging
import re

from fastapi import APIRouter, Depends, HTTPException, Request

from ..dependencies import require_group_member
from ..models import UserGroup
from ..services import push
from .family import Account, DB, no_store

router = APIRouter(prefix="/api/groups/{group_id}/push", tags=["push"],
                   dependencies=[Depends(require_group_member), Depends(no_store)])


def _exclude_access(record):
    # Omit the entire Uvicorn access record, including address, group and query.
    args = record.args
    return not (isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str)
                and re.match(r"^/api/groups/[^/]+/push(?:/|$)", args[2].partition("?")[0]))


logging.getLogger("uvicorn.access").addFilter(_exclude_access)


async def payload(request: Request):
    # FastAPI validation details can echo input, including a capability URL.
    invalid = HTTPException(422, "Проверьте данные подписки браузера.")
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise invalid
    size = 0
    chunks = []
    async for chunk in request.stream():
        size += len(chunk)
        if size > 4096:
            raise invalid
        chunks.append(chunk)
    try:
        data = json.loads(b"".join(chunks))
    except (ValueError, RecursionError):
        raise invalid from None
    if not isinstance(data, dict) or not push.valid_endpoint(data.get("endpoint")):
        raise invalid
    return data


def endpoint_only(data: dict = Depends(payload)):
    if set(data) != {"endpoint"}:
        raise HTTPException(422, "Ожидается только адрес подписки.")
    return data["endpoint"]


@router.get("")
def config(group_id: int, user_id: Account, session: DB):
    active = push.enabled() and push.allowed(session, session.get(UserGroup, group_id),
                                              user_id, datetime.now(timezone.utc))
    return {"enabled": active, "public_key": push.settings.push_public_key if active else None}


@router.post("/subscribe")
def subscribe(group_id: int, user_id: Account, session: DB, data: dict = Depends(payload)):
    if set(data) != {"accepted", "endpoint", "keys"} or data["accepted"] is not True:
        raise HTTPException(422, "Подтвердите добровольное включение уведомлений.")
    return push.subscribe(session, group_id, user_id, data["endpoint"], data["keys"])


@router.post("/status")
def status(group_id: int, user_id: Account, session: DB, endpoint: str = Depends(endpoint_only)):
    return push.status(session, group_id, user_id, endpoint)


@router.post("/unsubscribe")
def unsubscribe(group_id: int, user_id: Account, session: DB, endpoint: str = Depends(endpoint_only)):
    return push.unsubscribe(session, group_id, user_id, endpoint)
