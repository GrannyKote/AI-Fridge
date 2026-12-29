"""Обзор для владельца. Возвращает только агрегаты, не изменяет режим исследования."""
from fastapi import APIRouter, Request

from ..admin_access import AdminDB, admin_guard
from ..config import settings
from ..services import pilot
from .admin_health import health_summary
from .admin_support import queue_counts

router = APIRouter(prefix="/api/admin", dependencies=[admin_guard])
POLICY = {"admin_overview": ("overview", None, None)}


@router.get("/overview")
def admin_overview(request: Request, session: AdminDB):
    enabled = pilot.pilot_enabled()
    current = dict(wave=settings.pilot_wave, build=settings.pilot_build,
                   version=settings.pilot_version) if enabled else None
    groups = pilot.cohorts(session)["cohorts"]
    return dict(current=current, cohorts=groups, support=queue_counts(session),
                health={**health_summary(request), **request.app.state.error_alerts.snapshot()})
