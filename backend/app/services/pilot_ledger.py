"""Only called under the group lock for writes. No browser-supplied timestamps or texts."""
from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert

from ..pilot_models import DocumentSet, Enrollment, PilotDecision as Entry


def confirmed():
    # Correlate to the exact enrollment. A legacy checkbox is not an affirmative decision.
    def recorded(code, decision):
        return exists(select(Entry.id).where(
            Entry.group_id == Enrollment.group_id, Entry.user_id == Enrollment.user_id,
            Entry.bundle_digest == Enrollment.terms_digest,
            Entry.code == code, Entry.decision == decision).correlate(Enrollment))
    return (recorded("research", "accepted") & recorded("participation", "accepted")
            & ~recorded("research", "withdrawn") & ~recorded("participation", "withdrawn"))


def receipt(session, group_id, user_id=None):
    query = select(Entry, DocumentSet).join(DocumentSet, DocumentSet.digest == Entry.bundle_digest
        ).where(Entry.group_id == group_id).order_by(Entry.id)
    if user_id is not None:
        query = query.where(Entry.user_id == user_id)
    entries = session.execute(query).all()
    docs = entries[0][1].documents if entries else []
    by_code = {item["code"]: item for item in docs}
    return dict(documents=docs, history=[
        dict(code=entry.code, decision=entry.decision, at=entry.at, version=edition.version,
             digest=by_code[entry.code]["digest"]) for entry, edition in entries])


def _add(session, row, code, decision, stamp):
    session.add(Entry(group_id=row.group_id, user_id=row.user_id, bundle_digest=row.terms_digest,
                      code=code, decision=decision, at=stamp))


def record(session, row, docs, choices):
    session.execute(insert(DocumentSet).values(digest=row.terms_digest, wave=row.wave,
        build=row.build, version=row.version, documents=docs).on_conflict_do_nothing())
    saved = session.get(DocumentSet, row.terms_digest)
    if not saved or saved.documents != docs:
        raise HTTPException(409, "Для этой версии уже сохранены другие условия. Нужна новая редакция.")
    for doc in docs:
        code = doc["code"]
        decision = ("shown" if code == "privacy" else
                    "accepted" if doc["required"] or code in choices else "declined")
        _add(session, row, code, decision, row.consent_at)


def optional_choices(history):
    return {item["code"] for item in history if item["decision"] == "accepted"
            and item["code"] not in ("research", "participation")}


def revoke(session, row, stamp, code=None):
    history = receipt(session, row.group_id, row.user_id)["history"]
    accepted = {item["code"] for item in history if item["decision"] == "accepted"}
    revoked = {item["code"] for item in history if item["decision"] == "withdrawn"}
    if code and code not in accepted:
        raise HTTPException(409, "Нет подтверждённого разрешения для отзыва.")
    for key in sorted(accepted - revoked):
        if not code or key == code:
            _add(session, row, key, "withdrawn", stamp)
