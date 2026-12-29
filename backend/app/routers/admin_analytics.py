"""ADM-08: aggregate only; never query shopping, OCR or household contents."""
from datetime import timedelta

from fastapi import APIRouter
from sqlalchemy import Date, and_, cast, distinct, func, select

from ..admin_access import AdminDB, admin_guard
from ..config import settings
from ..models import UserGroup
from ..pilot_models import Enrollment, PilotEvent
from ..services import pilot

router = APIRouter(prefix="/api/admin", dependencies=[admin_guard])
POLICY = {"product_analytics": ("analytics", None, "analyst")}


def _cohorts(session, stamp):
    if settings.is_demo:
        return []
    # Lock the same consent rows as the pilot funnel, in the same order.
    eligible = (select(Enrollment.group_id, Enrollment.wave, Enrollment.build,
                       Enrollment.version, Enrollment.started_at)
                .join(UserGroup, UserGroup.id == Enrollment.group_id)
                .where(UserGroup.data_mode == "real", UserGroup.access_source == "RESEARCH",
                       UserGroup.pilot_withdrawn.is_(False),
                       Enrollment.wave.in_(("preliminary", "main")),
                       Enrollment.consent_at <= Enrollment.started_at,
                       Enrollment.started_at <= stamp)
                .order_by(Enrollment.group_id)
                .with_for_update(read=True, of=Enrollment).cte("eligible"))
    group = eligible.c
    at = PilotEvent.at
    day = cast(func.timezone("Europe/Moscow", at), Date)
    # Keep consenting families with zero observed activity in the denominator.
    activity = (select(group.wave, group.build, group.version, func.max(at).label("latest"),
                       func.count(distinct(day)).label("days"))
                .select_from(eligible)
                .outerjoin(PilotEvent, and_(PilotEvent.group_id == group.group_id,
                           PilotEvent.kind.in_(pilot.STAGES), at >= group.started_at,
                           at > stamp - timedelta(days=30), at <= stamp))
                .group_by(group.wave, group.build, group.version, group.group_id).subquery())
    row = activity.c
    identity = (row.wave, row.build, row.version)
    query = (select(*identity, func.count().label("started"),
                    func.count().filter(row.latest > stamp - timedelta(days=7)).label("active_7d"),
                    func.count(row.latest).label("active_30d"),
                    func.count().filter(row.days >= 2).label("repeat_30d"))
             .group_by(*identity).order_by(*identity))
    if session.info["audit"].actor_role == "analyst":
        query = query.having(func.count() >= 5)
    return [dict(item) for item in session.execute(query).mappings()]


@router.get("/analytics")
def product_analytics(session: AdminDB):
    stamp = pilot.now()
    return dict(as_of=stamp, definitions="draft", cohorts=_cohorts(session, stamp),
                unavailable={"ocr_errors": "missing_verified_reference",
                             "corrections": "missing_before_after",
                             "forecast_quality": "missing_forecast_outcome"})
