"""Opt-in research. A research login is explicit, not a side effect of authentication."""
import os
import re
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import event, exists, or_, select
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..models import (
    HouseholdAlias, ListVersion, Meal, PantryImport, PurchaseEvent, StockAction, StockReview,
    User, UserGroup, UserGroupProduct, UserGroupPurchase, UserGroupPurchaseProduct, UserGroupUser,
)
from ..pilot_models import Enrollment, PilotEvent, Withdrawals
from . import pilot_documents, pilot_ledger
from .access import FIRST_WINDOW, SECOND_WINDOW, start_research
from .plan_check import key
from .units import scale


def now():
    return datetime.now(timezone.utc)


def pilot_enabled():
    return bool(settings.pilot_enabled and not settings.is_demo
                and settings.pilot_wave in {"dry_run", "preliminary", "main"}
                and (settings.pilot_wave == "dry_run" or
                     (settings.pilot_live_approved and pilot_documents.live_ready()
                      and "draft" not in settings.pilot_version.lower()))
                and settings.pilot_build == os.getenv("APP_BUILD")
                and all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:+-]{0,79}", value)
                        for value in (settings.pilot_build, settings.pilot_version))
                and settings.pilot_terms.strip())


def empty_family(session, group_id):
    # Deleted rows still establish prior use of this profile.
    keys = [Meal.group_id, StockReview.group_id, StockAction.group_id, ListVersion.group_id,
            UserGroupProduct.id_user_group, UserGroupPurchase.id_user_group,
            UserGroupPurchaseProduct.id_user_group, HouseholdAlias.id_user_group,
            PurchaseEvent.household_id, PantryImport.group_id]
    return not session.scalar(select(or_(*(exists().where(column == group_id) for column in keys))))


def _terms():
    return pilot_documents.bundle()["terms_digest"]


def _current(row):
    return (pilot_enabled() and row.wave == settings.pilot_wave and row.version == settings.pilot_version
            and row.build == settings.pilot_build and row.terms_digest == _terms())


def _eligible(session, group, user_id):
    return (pilot_enabled() and group.access_source == "RESEARCH" and group.data_mode == "real"
            and not group.pilot_withdrawn and group.pilot_assigned_wave == settings.pilot_wave
            and not session.get(User, user_id).is_admin
            and session.scalars(select(UserGroupUser.id_user).where(
                UserGroupUser.id_user_group == group.id)).all() == [user_id])


def _fresh(session, group):
    return (not group.trial_start_at and not group.trial_end_at and not group.research_first_cycle
            and not group.paid_until and empty_family(session, group.id))


def _deadline(started, first):
    return first + SECOND_WINDOW if first else started + FIRST_WINDOW


def _insert(connection, group_id, kind, source_id, at, cycle_id=None):
    connection.execute(PilotEvent.__table__.insert().values(
        group_id=group_id, kind=kind, source_id=source_id, at=at, cycle_id=cycle_id))


def _approved_lines(connection, group_id, version, since):
    # A saved list must actually contain a line linked by the server to a new
    # meal and an explicit review of that ingredient in compatible units.
    facts = connection.execute(select(PilotEvent.kind, PilotEvent.source_id, PilotEvent.at)
        .where(PilotEvent.group_id == group_id, PilotEvent.at > since, PilotEvent.at <= version.approved_at,
               PilotEvent.kind.in_(("plan_created", "stock_reviewed", "review_stale")))).all()
    plans = {row.source_id: row.at for row in facts if row.kind == "plan_created"}
    versions = dict(connection.execute(select(Meal.id, Meal.version).where(
        Meal.group_id == group_id, Meal.id.in_(plans), Meal.cancelled.is_(False),
        Meal.consumption.is_(None))).all())
    reviews = {row.source_id: row.at for row in facts if row.kind != "plan_created"}
    latest = {}
    for rid, detail in connection.execute(select(StockReview.id, StockReview.detail).where(
            StockReview.group_id == group_id, StockReview.id.in_(reviews)).order_by(StockReview.id)):
        latest[key(detail["name"]), detail["unit"]] = (reviews[rid], detail["state"])
    for item in version.items:
        source = item.get("source")
        unit = scale(item["unit"])
        if (not source or not unit or unit[0] != source["unit"]
                or key(item["name"]) != key(source["ingredient"])):
            continue
        review = latest.get((key(source["ingredient"]), source["unit"]))
        ids = {int(mid): value for mid, value in source["versions"].items()}
        if (review and review[1] in {"confirmed", "unknown"} and ids
                and all(versions.get(mid) == value and plans[mid] <= review[0] for mid, value in ids.items())):
            yield item["id"]


def _review_matches_plan(connection, group_id, detail, since, at):
    plans = connection.scalars(select(Meal.current["ingredients"]).join(PilotEvent, PilotEvent.source_id == Meal.id)
        .where(Meal.group_id == group_id, PilotEvent.group_id == group_id,
               Meal.cancelled.is_(False), Meal.consumption.is_(None),
               PilotEvent.kind == "plan_created", PilotEvent.at > since, PilotEvent.at <= at))
    for ingredients in plans:
        for part in ingredients or []:
            unit = scale(part["unit"])
            if unit and unit[0] == detail["unit"] and key(part["name"]) == key(detail["name"]):
                return True
    return False


@event.listens_for(Meal, "after_insert")
@event.listens_for(StockReview, "after_insert")
@event.listens_for(ListVersion, "after_insert")
@event.listens_for(StockAction, "after_insert")
@event.listens_for(PurchaseEvent, "after_insert")
def capture(mapper, connection, obj):
    """Mirror only eligible server facts in the original transaction, never on GET."""
    if not pilot_enabled():
        return
    if isinstance(obj, Meal) and (obj.consumption or {}).get("prepared_only") is True:
        return
    if isinstance(obj, PurchaseEvent):
        if obj.kind not in ("purchase_started", "purchase_closed") or obj.build != settings.pilot_build:
            return
        group_id = obj.household_id
    else:
        if isinstance(obj, StockAction) and obj.kind != "purchase":
            return
        group_id = obj.group_id
    # Withdrawal locks this same enrollment before deleting it and its events.
    row = connection.execute(select(Enrollment.started_at, UserGroup.research_first_cycle)
        .join(UserGroup, UserGroup.id == Enrollment.group_id)
        .where(Enrollment.group_id == group_id, Enrollment.started_at.is_not(None), pilot_ledger.confirmed(),
               Enrollment.wave == settings.pilot_wave, Enrollment.build == settings.pilot_build,
               Enrollment.version == settings.pilot_version, Enrollment.terms_digest == _terms(),
               UserGroup.access_source == "RESEARCH", UserGroup.data_mode == "real",
               UserGroup.trial_start_at == Enrollment.started_at,
               exists().where(UserGroupUser.id_user_group == group_id, UserGroupUser.id_user == Enrollment.user_id),
               ~exists().where(UserGroupUser.id_user_group == group_id, UserGroupUser.id_user != Enrollment.user_id),
               UserGroup.pilot_assigned_wave == Enrollment.wave, UserGroup.pilot_withdrawn.is_(False))
        .with_for_update(of=Enrollment)).first()
    if not row:
        return
    stamp = now()
    since = row.research_first_cycle or row.started_at
    end = _deadline(row.started_at, row.research_first_cycle)
    if not since < stamp <= end:
        return
    if isinstance(obj, Meal):
        _insert(connection, group_id, "plan_created", obj.id, stamp)
    elif isinstance(obj, StockReview):
        if (since < obj.checked_at <= stamp
                and _review_matches_plan(connection, group_id, obj.detail, since, obj.checked_at)):
            kind = "review_stale" if obj.detail["state"] == "stale" else "stock_reviewed"
            _insert(connection, group_id, kind, obj.id, obj.checked_at)
    elif isinstance(obj, ListVersion):
        if since < obj.approved_at <= stamp:
            ids = list(_approved_lines(connection, group_id, obj, since))
            if ids:
                _insert(connection, group_id, "list_approved", obj.id, obj.approved_at, obj.purchase_id)
            for line in ids:
                # Same line can be approved again after editing another line.
                connection.execute(insert(PilotEvent).values(
                    group_id=group_id, kind="approved_line", source_id=line,
                    cycle_id=obj.purchase_id, at=obj.approved_at).on_conflict_do_nothing())
    elif isinstance(obj, StockAction):
        ids = [line["line"] for line in obj.lines if line.get("line") and not line.get("unplanned")]
        if (obj.cycle_id and since < obj.created_at <= stamp and ids and connection.scalar(
                select(PilotEvent.id).where(PilotEvent.group_id == group_id,
                    PilotEvent.cycle_id == obj.cycle_id, PilotEvent.kind == "approved_line",
                    PilotEvent.source_id.in_(ids), PilotEvent.at > since, PilotEvent.at <= obj.created_at))):
            _insert(connection, group_id, "purchase_recorded", obj.id, obj.created_at, obj.cycle_id)
    elif (since < obj.server_time <= stamp and
          (obj.kind == "purchase_started" or obj.source == "checkout")):
        # Neither cancellation nor closing a partial list by discarding lines is a checkout.
        _insert(connection, group_id, obj.kind, obj.id, obj.server_time, obj.cycle_id)


def _events(session, group_id):
    return session.scalars(select(PilotEvent).where(PilotEvent.group_id == group_id)
                           .order_by(PilotEvent.at, PilotEvent.id)).all()


def _cycles(session, row, first, *, locking=False):
    grouped = defaultdict(dict)
    completed = []
    facts = _events(session, row.group_id)
    # A rollback of the lot before main-purchase confirmation invalidates the evidence.
    actions = select(StockAction.id, StockAction.cycle_id).where(
        StockAction.group_id == row.group_id, StockAction.kind == "purchase",
        StockAction.id.in_([f.source_id for f in facts if f.kind == "purchase_recorded"]),
        StockAction.undone_at.is_(None))
    if locking:
        actions = actions.with_for_update()
    active = set(session.execute(actions).all())
    for fact in facts:
        if fact.kind == "purchase_recorded" and (fact.source_id, fact.cycle_id) not in active:
            continue
        if fact.kind == "cycle_completed":
            completed.append(fact)
        if fact.cycle_id:
            grouped[fact.cycle_id].setdefault(fact.kind, fact.at)
    statuses = dict(session.execute(select(UserGroupPurchase.id, UserGroupPurchase.status)
        .where(UserGroupPurchase.id_user_group == row.group_id, UserGroupPurchase.id.in_(grouped))).all())
    result = []
    for cycle, steps in grouped.items():
        start = steps.get("purchase_started")
        approved = steps.get("list_approved")
        recorded = steps.get("purchase_recorded")
        closed = steps.get("purchase_closed")
        confirmed = "cycle_completed" in steps
        reason = ""
        if confirmed:
            reason = "Основная закупка подтверждена."
        elif len(completed) >= 2:
            reason = "Оба цикла уже зафиксированы."
        elif not start or start <= (first or row.started_at):
            reason = "Нужен новый список после предыдущего цикла."
        elif statuses.get(cycle) == "cancelled":
            reason = "Закупка отменена."
        elif not approved:
            reason = "Нет согласованного списка с проверенным ингредиентом из нового плана блюд."
        elif not recorded:
            reason = "Нет покупки проверенной позиции согласованного списка."
        elif not closed or statuses.get(cycle) != "completed":
            reason = "Частичная покупка или закрытие с отказом от остатка не засчитываются."
        elif not start <= approved <= recorded <= closed:
            reason = "Порядок этапов требует сверки."
        result.append(dict(cycle_id=cycle, plan_created=bool(approved), stock_reviewed=bool(approved),
                           list_approved=bool(approved), purchase_recorded=bool(recorded),
                           closed=bool(closed), confirmed=confirmed, can_confirm=not reason, reason=reason))
    return result


def _response(state, row=None):
    return dict(state=state, wave=row.wave if row else None, build=row.build if row else None,
                version=row.version if row else None, terms=None, terms_digest=None,
                started_at=row.started_at.astimezone(timezone.utc) if row and row.started_at else None,
                deadline=None, cycles=[])


def status(session, group, user_id):
    if settings.is_demo or group.data_mode != "real" or group.access_source != "RESEARCH":
        return _response("unavailable")
    if group.pilot_withdrawn:
        return {**_response("withdrawn"), **pilot_ledger.receipt(session, group.id, user_id)}
    row = session.get(Enrollment, group.id)
    eligible = _eligible(session, group, user_id)
    if not row:
        if not eligible or not _fresh(session, group):
            return _response("unavailable")
        return {**_response("invited"), **pilot_documents.bundle(), "terms": settings.pilot_terms, "history": [],
                "wave": settings.pilot_wave, "build": settings.pilot_build}
    if row.user_id != user_id:
        return _response("unavailable")
    result = {**_response("ended", row), **pilot_ledger.receipt(session, group.id, user_id)}
    if not eligible or not _current(row) or not _confirmed(session, group.id):
        return result  # Withdrawal is still available after a deployment or suspension.
    result.update(terms=settings.pilot_terms, terms_digest=row.terms_digest)
    if not row.started_at:
        return {**result, "state": "consented"}
    result["deadline"] = _deadline(row.started_at, group.research_first_cycle).astimezone(timezone.utc)
    if row.started_at <= now() <= result["deadline"]:
        result.update(state="active", cycles=_cycles(session, row, group.research_first_cycle))
    return result


def _confirmed(session, group_id):
    return session.scalar(select(Enrollment.group_id).where(
        Enrollment.group_id == group_id, pilot_ledger.confirmed())) is not None


def _withdraw(session, group, row):
    pilot_ledger.revoke(session, row, now())
    if row.started_at:
        table = Withdrawals.__table__
        session.execute(insert(table).values(wave=row.wave, build=row.build, version=row.version,
            started_count=1).on_conflict_do_update(index_elements=[table.c.wave, table.c.build, table.c.version],
            set_={"started_count": table.c.started_count + 1}))
    session.delete(row)  # pilot_event has ON DELETE CASCADE, product facts are separate.
    group.pilot_withdrawn = True
    group.pilot_assigned_wave = group.trial_start_at = group.trial_end_at = group.research_first_cycle = None


def change(session, group_id, user_id, action, body=None):
    group = session.scalar(select(UserGroup).where(UserGroup.id == group_id).with_for_update())
    row = session.get(Enrollment, group_id, with_for_update=True)
    if row and row.user_id != user_id:
        raise HTTPException(403, "Согласие принадлежит другому участнику.")
    if action == "withdraw":
        if group.pilot_withdrawn:
            return status(session, group, user_id)
        if not row:
            raise HTTPException(409, "Нет зарегистрированного согласия.")
        _withdraw(session, group, row)
        session.commit()
        return status(session, group, user_id)
    if action == "revoke":
        if not row:
            raise HTTPException(409, "Нет действующего согласия.")
        pilot_ledger.revoke(session, row, now(), body.code)
        session.commit()
        return status(session, group, user_id)
    if not _eligible(session, group, user_id):
        raise HTTPException(403, "Участие в исследовании недоступно.")
    if row and (not _current(row) or not _confirmed(session, group_id)):
        raise HTTPException(409, "Условия или версия наблюдения изменились.")
    if action == "consent":
        package = pilot_documents.bundle()
        choices = set(body.optional)
        available = {doc["code"] for doc in package["documents"] if doc["available"]}
        if (not body.accepted or not body.eligible or not body.research
                or len(choices) != len(body.optional) or not choices.issubset(available)
                or body.version != settings.pilot_version or body.terms_digest != package["terms_digest"]):
            raise HTTPException(409, "Проверьте условия участия и подтвердите согласие лично.")
        if row:
            history = pilot_ledger.receipt(session, group_id, user_id)["history"]
            if (choices != pilot_ledger.optional_choices(history)
                    or any(item["decision"] == "withdrawn" for item in history)):
                raise HTTPException(409, "Решения уже сохранены. Обновите журнал подтверждений.")
        else:
            if not _fresh(session, group):
                raise HTTPException(409, "Для пилота нужен новый профиль без истории.")
            row = Enrollment(group_id=group_id, user_id=user_id, wave=settings.pilot_wave,
                build=settings.pilot_build, version=body.version, terms_digest=body.terms_digest, consent_at=now())
            pilot_ledger.record(session, row, package["documents"], choices)
            session.add(row)
    elif not row:
        raise HTTPException(409, "Сначала нужно подтвердить согласие.")
    elif action == "start" and not row.started_at:
        if not _fresh(session, group):
            raise HTTPException(409, "Нельзя начать наблюдение в профиле с историей.")
        row.started_at = start_research(group, now())
        session.add(PilotEvent(group_id=group_id, kind="research_started", source_id=0, at=row.started_at))
    elif action == "confirm":
        _confirm(session, group, row, body)
    session.commit()
    return status(session, group, user_id)


def _confirm(session, group, row, body):
    if not row.started_at or not body.confirmed_main or not body.new_plan:
        raise HTTPException(409, "Нужны вход, новый план и подтверждение основной закупки.")
    existing = session.scalar(select(PilotEvent).where(
        PilotEvent.group_id == group.id, PilotEvent.kind == "cycle_completed",
        PilotEvent.source_id == body.cycle_id))
    if existing:
        if existing.assistance != body.assistance:
            raise HTTPException(409, "Подтверждение этого цикла уже сохранено с другим типом помощи.")
        return
    first = group.research_first_cycle
    stamp = now()
    if not (first or row.started_at) < stamp <= _deadline(row.started_at, first):
        raise HTTPException(409, "Окно подтверждения закрыто.")
    candidate = next((c for c in _cycles(session, row, first, locking=True)
                      if c["cycle_id"] == body.cycle_id), None)
    if not candidate or not candidate["can_confirm"]:
        raise HTTPException(409, candidate["reason"] if candidate else "Цикл не найден в этом наблюдении.")
    session.add(PilotEvent(group_id=group.id, kind="cycle_completed", source_id=body.cycle_id,
                           at=stamp, cycle_id=body.cycle_id, assistance=body.assistance))
    if first is None:
        group.research_first_cycle = stamp


STAGES = ("plan_created", "stock_reviewed", "list_approved", "purchase_recorded", "cycle_completed")


def counts(started, events, as_of):
    """One household at a time. No statistical verdict and no replacement by a third cycle."""
    result = dict.fromkeys((*STAGES, "started", "n0", "n1", "n2", "pending_first",
                            "pending_second", "unknown_second", "withdrawn_started"), 0)
    if not started or started > as_of:
        return result
    result["started"] = 1
    cutoff = started + FIRST_WINDOW
    completed = []
    for fact in sorted(events, key=lambda entry: entry.at):
        if not started <= fact.at <= min(as_of, cutoff):
            continue
        if fact.kind in STAGES:
            result[fact.kind] = 1
        if fact.kind == "cycle_completed" and all(fact.cycle_id != old.cycle_id for old in completed):
            if not completed:
                cutoff = fact.at + SECOND_WINDOW
                completed.append(fact)
            elif len(completed) == 1 and fact.at > completed[0].at:
                completed.append(fact)
    if as_of <= started + FIRST_WINDOW:
        result["pending_first"] = 1
        return result
    result["n0"] = 1
    if completed:
        result["n1"] = 1
        if as_of <= cutoff:
            result["pending_second"] = 1
        elif len(completed) > 1:
            result["n2"] = int(completed[1].assistance in ("none", "technical"))
            result["unknown_second"] = int(completed[1].assistance not in ("none", "technical", "guided"))
    return result


def cohorts(session):
    stamp = now()
    totals = {}

    def cohort(row):
        identity = row.wave, row.build, row.version
        return totals.setdefault(identity, dict(wave=row.wave, build=row.build, version=row.version, missing_start=0,
                                                **counts(None, [], stamp)))

    if not settings.is_demo:
        rows = session.scalars(select(Enrollment).join(UserGroup, UserGroup.id == Enrollment.group_id)
            .where(UserGroup.data_mode == "real", UserGroup.access_source == "RESEARCH",
                   UserGroup.pilot_withdrawn.is_(False), Enrollment.started_at.is_not(None),
                   pilot_ledger.confirmed())
            .order_by(Enrollment.group_id).with_for_update(read=True, of=Enrollment)).all()
        events = defaultdict(list)
        for fact in session.scalars(select(PilotEvent).where(
                PilotEvent.group_id.in_([row.group_id for row in rows]),
                PilotEvent.kind.in_((*STAGES, "research_started")))):
            events[fact.group_id].append(fact)
        for row in rows:
            total = cohort(row)
            if row.started_at <= stamp and not any(
                    e.kind == "research_started" and e.at == row.started_at for e in events[row.group_id]):
                total["missing_start"] += 1
            for name, number in counts(row.started_at, events[row.group_id], stamp).items():
                total[name] += number
        for row in session.scalars(select(Withdrawals)):
            cohort(row)["withdrawn_started"] = row.started_count
    return {"cohorts": [totals[identity] for identity in sorted(totals)]}
