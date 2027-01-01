"""ADM-08: aggregate only; never query shopping, OCR or household contents."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy import Date, and_, cast, func, select

from ..admin_access import AdminDB, admin_guard
from ..config import settings
from ..models import UserGroup
from ..pilot_models import Enrollment, PilotEvent
from ..services import pilot, pilot_ledger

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
                       UserGroup.pilot_withdrawn.is_(False), pilot_ledger.confirmed(),
                       Enrollment.wave.in_(("preliminary", "main")),
                       Enrollment.consent_at <= Enrollment.started_at,
                       Enrollment.started_at <= stamp)
                .order_by(Enrollment.group_id)
                .with_for_update(read=True, of=Enrollment).cte("eligible"))
    group = eligible.c
    at = PilotEvent.at
    day = cast(func.timezone("Europe/Moscow", at), Date)
    # Keep consenting families with zero observed activity in the denominator.
    observed = (select(group.wave, group.build, group.version, group.group_id,
                       day.label("day"), func.max(at).label("latest"))
                .select_from(eligible)
                .outerjoin(PilotEvent, and_(PilotEvent.group_id == group.group_id,
                           PilotEvent.kind.in_(pilot.STAGES), at >= group.started_at,
                           at > stamp - timedelta(days=30), at <= stamp))
                .group_by(group.wave, group.build, group.version, group.group_id, day)
                .cte("observed"))
    # Both aggregations use the same snapshot, one row per family/date.
    obs = observed.c
    keys = (obs.wave, obs.build, obs.version)
    daily = (select(*keys, obs.day, func.count().label("active"))
             .where(obs.day.is_not(None)).group_by(*keys, obs.day).subquery())
    activity = (select(*keys, func.max(obs.latest).label("latest"),
                       func.count(obs.day).label("days"))
                .group_by(*keys, obs.group_id).subquery())
    row = activity.c
    identity = (row.wave, row.build, row.version)
    query = (select(*identity, func.count().label("started"),
                    func.count().filter(row.latest > stamp - timedelta(days=7)).label("active_7d"),
                    func.count(row.latest).label("active_30d"),
                    func.count().filter(row.days >= 2).label("repeat_30d"))
             .group_by(*identity).order_by(*identity))
    analyst = session.info["audit"].actor_role == "analyst"
    if analyst:
        query = query.having(func.count() >= 5)
    summary = query.subquery()
    s, d = summary.c, daily.c
    report = (select(summary, d.day, d.active)
              .outerjoin(daily, and_(s.wave == d.wave, s.build == d.build, s.version == d.version))
              .order_by(s.wave, s.build, s.version, d.day))

    def visible(count):
        return None if analyst and 0 < count < 5 else count

    # A rolling 720-hour window intersects 31 Moscow dates, including both edges.
    first = (stamp - timedelta(days=30)).astimezone(ZoneInfo("Europe/Moscow")).date()
    dates = [first + timedelta(days=i) for i in range(31)]
    cohorts = {}
    for item in session.execute(report).mappings():
        key = item.wave, item.build, item.version
        if key not in cohorts:
            cohorts[key] = dict(wave=item.wave, build=item.build, version=item.version,
                                started=item.started, active_7d=visible(item.active_7d),
                                active_30d=visible(item.active_30d), repeat_30d=visible(item.repeat_30d),
                                daily=[dict(date=date, active=0) for date in dates])
        if item.day is not None:
            cohorts[key]["daily"][(item.day - first).days]["active"] = visible(item.active)
    return list(cohorts.values())


@router.get("/analytics")
def product_analytics(session: AdminDB):
    stamp = pilot.now()
    return dict(as_of=stamp, definitions="draft", cohorts=_cohorts(session, stamp),
                unavailable={"ocr_errors": "missing_verified_reference",
                             "corrections": "missing_before_after",
                             "forecast_quality": "missing_forecast_outcome"})
