"""Read-only meal projection and one durable claim per active browser per Moscow day."""
from collections import Counter
from datetime import date, datetime, timezone
import json

from sqlalchemy import select

from ..config import settings
from ..database import SessionLocal
from ..models import Meal, UserGroup
from . import push
from .push import LIFETIME, MOSCOW, Subscription


def due(stock, user_id, today):
    """Unknown portions/dates aren't evidence. Ignore damaged legacy rows."""
    if not isinstance(stock, dict):
        return False
    try:
        remaining = stock["remaining"]
        if type(remaining) is not int or remaining <= 0:
            return False
        days = (date.fromisoformat(stock["best_before"]) - today).days
        people = stock.get("allocations") or []
        limits = {p["user_id"]: p["daily"] for p in people}
        if people and (user_id not in limits or len(people) != len(limits)):
            return False
        if days <= 1:
            return True
        daily = sum(limits.values()) if people else stock.get("daily", 1)
        if type(daily) is not int or daily <= 0:
            return False
        eaten = Counter()
        for change in stock.get("changes", []):
            if change.get("action") != "eat":
                continue
            when = datetime.fromisoformat(change["at"])
            if when.tzinfo and when.astimezone(MOSCOW).date() == today:
                eaten[change.get("eat_for")] += change["amount"]
        # Recounts retain the history, including meals eaten before allocation.
        capacity = max(0, daily - sum(eaten.values()))
        if limits:
            capacity = min(capacity, sum(max(0, n - eaten[uid]) for uid, n in limits.items()))
        return remaining > capacity + days * daily
    except (TypeError, AttributeError, KeyError, ValueError, OverflowError):
        return False


def _target(db, identity, clock, sending, *, claim_day=None):
    binding, gid, uid = identity
    group = db.get(UserGroup, gid, with_for_update={"read": True} if sending else None)
    member_id = push.membership(db, gid, uid) if sending else None
    row = db.get(Subscription, binding, with_for_update=sending)
    if not row or row.group_id != gid or row.user_id != uid:
        return None
    at = clock()
    if row.consented_at <= at - LIFETIME:
        if sending:
            db.delete(row)
        return None
    if not push.allowed(db, group, uid, at):
        return None
    if group.access_source == "RESEARCH":
        if row.enrollment_id != gid or (sending and settings.pilot_wave == "dry_run"):
            return None
    if sending and member_id != row.member_id:
        return None
    today = at.astimezone(MOSCOW).date()
    if claim_day is not None:
        if row.attempt_day != today or claim_day != today:
            return None
    elif row.attempt_day and row.attempt_day >= today:
        return None
    stocks = db.scalars(select(Meal.consumption["portions"]).where(
        Meal.group_id == gid, Meal.cancelled.is_(False), Meal.consumption.is_not(None)))
    if not any(due(s, uid, today) for s in stocks):
        return None
    if sending and claim_day is None:
        row.attempt_day = today
    return row


def _after_claim(identity, clock, transport, claim_day):
    # A fresh transaction revalidates after the durable claim, even across midnight.
    with SessionLocal.begin() as db:
        row = _target(db, identity, clock, True, claim_day=claim_day)
        if row:
            return _deliver(db, row, transport)


def _deliver(db, row, transport):
    try:
        data = json.loads(push.cipher().decrypt(row.sealed))
        if (not push.valid_endpoint(data["endpoint"]) or not push.valid_keys(data["keys"])
                or push.digest(data["endpoint"]) != row.endpoint_digest
                or data["binding_id"] != row.binding_id or data["user_id"] != row.user_id
                or data["group_id"] != row.group_id or data["public_key"] != settings.push_public_key):
            return "failed"
        info = {"endpoint": data["endpoint"], "keys": data["keys"]}
        message = {"title": "ПродуктыДома", "body": "Проверьте сроки хранения готовых блюд.",
                   "url": "/menu?ready=1", "tag": "prepared-expiry", "binding_id": row.binding_id}
        code = transport(info, message)
    except Exception:
        # Never emit endpoint, private material, provider response or exception text.
        return "failed"
    if code in (404, 410):
        db.delete(row)
        return "removed"
    return "accepted" if code in (200, 201, 202) else "failed"


def run(*, transport=None, clock=lambda: datetime.now(timezone.utc)):
    sending = transport is not None
    stats = dict(dry_run=not sending, due=0, accepted=0, removed=0, failed=0)
    if not push.enabled() or (sending and not settings.push_send_enabled):
        return {**stats, "disabled": True}
    with SessionLocal() as db:
        identities = db.execute(select(Subscription.binding_id, Subscription.group_id,
                                        Subscription.user_id)).all()
    for identity in identities:
        with SessionLocal.begin() as db:
            row = _target(db, identity, clock, sending)
            if not row:
                continue
            stats["due"] += 1
            if not sending:
                continue
            claim_day = row.attempt_day
        # Commit before I/O: prefer missing one reminder to retrying an ambiguous send.
        # Re-read consent, membership and stock. Hold locks only through this one request.
        outcome = _after_claim(identity, clock, transport, claim_day)
        if outcome:
            stats[outcome] += 1
    return stats
