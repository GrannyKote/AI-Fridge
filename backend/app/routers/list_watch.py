"""Сигналы без данных списка. Между процессами остаётся сверка снимков."""
import asyncio
from collections import defaultdict
from threading import Lock

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from sqlalchemy.orm import Session
from ..database import get_session
from ..dependencies import current_user_id, require_group_member

router = APIRouter(prefix="/api/groups/{group_id}/purchase", tags=["shopping"])
_waiting = defaultdict(set)
_lock = Lock()
_timeout = 22


def authorize(group_id: int, user: int = Depends(current_user_id), db: Session = Depends(get_session)):
    # Не занимать соединение с БД, пока клиент ждёт изменения.
    require_group_member(group_id, user, db)
    db.close()


def notify(group_id):
    with _lock:
        targets = tuple(_waiting.get(group_id, ()))
    for loop, event in targets:
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:
            pass  # Цикл уже закрыт при остановке сервера.


async def signal_after_write(request, call_next):
    response = await call_next(request)
    if request.method in ("PATCH", "POST", "DELETE", "PUT") and 200 <= response.status_code < 300:
        group = request.path_params.get("group_id")
        path = request.url.path
        if group and ("/purchase" in path or path.endswith("/family/assignee")
                      or getattr(request.state, "list_changed", False)):
            notify(int(group))
    return response


@router.get("/watch", dependencies=[Depends(authorize)])
async def watch(group_id: int, request: Request):
    event = asyncio.Event()
    target = asyncio.get_running_loop(), event
    with _lock:
        _waiting[group_id].add(target)
    try:
        for _ in range(_timeout):
            if await request.is_disconnected():
                break
            try:
                await asyncio.wait_for(event.wait(), timeout=1)
                break
            except TimeoutError:
                continue
        return JSONResponse({"changed": event.is_set()}, headers={"Cache-Control":"no-store"})
    finally:
        with _lock:
            _waiting[group_id].discard(target)
            if not _waiting[group_id]:
                del _waiting[group_id]
