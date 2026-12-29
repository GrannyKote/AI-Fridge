"""Редактор общего словаря. В выборках нет семей, их покупок и локальных правил."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.encoders import jsonable_encoder
import jwt
from pydantic import BaseModel, ConfigDict, Field
import sqlalchemy as sa

from ..admin_access import AdminDB, admin_guard, created
from ..config import settings
from ..database import Base
from ..models import BaseProduct, Product, ProductAlias, ProductVariant, UnitOfMeasurement
from ..services import catalog, receipt_names

router = APIRouter(prefix="/api/admin", dependencies=[admin_guard])
POLICY = {
    "search_admin_products": ("product", None, "editor"),
    "inspect_product_line": ("alias", None, "editor"),
    "preview_alias_change": ("alias", None, "editor"),
    "apply_alias_change": ("alias_change", None, "editor"),
    "preview_alias_undo": ("alias_change", "change_id", "editor"),
    "undo_alias_change": ("alias_change", "change_id", "editor"),
}

changes = sa.Table(
    "catalog_alias_change", Base.metadata,
    sa.Column("id", sa.Integer, sa.Identity(), primary_key=True),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("name_key", sa.String(512), nullable=False),
    sa.Column("before_rows", sa.JSON, nullable=False),
    sa.Column("after_rows", sa.JSON, nullable=False),
    sa.Column("undo_of", sa.Integer, sa.ForeignKey(f"{settings.db_schema}.catalog_alias_change.id"), unique=True),
    schema=settings.db_schema,
)


class Example(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=512)


class Edit(Example):
    operation: Literal["add", "remove"]
    base_product_id: int = Field(gt=0, le=2147483647)
    variant_id: int | None = Field(None, gt=0, le=2147483647)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: str = Field(max_length=2048)


class Apply(Confirmation):
    edit: Edit


def _rows(db, key):
    return [dict(row) for row in db.execute(sa.select(
        ProductAlias.id, ProductAlias.base_product_id, ProductAlias.variant_id,
    ).where(ProductAlias.name_key == key).order_by(ProductAlias.id)).mappings()]


def _latest(db, key):
    return db.execute(sa.select(changes).where(changes.c.name_key == key)
                      .order_by(changes.c.id.desc()).limit(1)).mappings().first()


def _key(text):
    key, _ = receipt_names.parse_line(text)
    if (not any(c.isalpha() for c in key) or re.search(r"[^\w .,()×*%/-]|\d{7}", text)
            or len(key) > 512):
        raise HTTPException(422, "Введите одно вымышленное название без контактов, кодов и реквизитов")
    return key


@router.get("/products")
def search_admin_products(session: AdminDB, q: str = Query("", max_length=512)):
    term = receipt_names.alias_key(q)
    aliases = {}
    for row in session.scalars(sa.select(ProductAlias).order_by(ProductAlias.name_key)):
        aliases.setdefault(row.base_product_id, []).append(dict(name=row.name_key, variant_id=row.variant_id))
    bases = []
    hierarchy = catalog.hierarchy(session)
    for base in hierarchy:
        base["aliases"] = aliases.get(base["id"], [])
        names = [base["name"], base["category"], *(v["name"] for v in base["variants"] + base["aliases"])]
        if any(term in receipt_names.alias_key(name) for name in names):
            bases.append(base)

    # Поиск по общим карточкам отдельно от иерархии: не все товары классифицированы.
    products = session.execute(sa.select(
        Product.id, Product.name, Product.base_product_id, Product.variant_id,
        UnitOfMeasurement.name.label("unit"),
    ).outerjoin(UnitOfMeasurement, Product.id_unit_of_measurement == UnitOfMeasurement.id)
        .where(Product.id_user_created.is_(None),
               sa.or_(catalog.sql_key(Product.name).contains(catalog.name_key(q), autoescape=True),
                      Product.base_product_id.in_([b["id"] for b in bases])))
        .order_by(Product.name, Product.id).limit(31)).mappings().all()
    linked = {p.base_product_id for p in products[:30] if p.base_product_id} - {b["id"] for b in bases}
    if linked:
        bases.extend(b for b in hierarchy if b["id"] in linked)
    last = sa.select(sa.func.max(changes.c.id)).group_by(changes.c.name_key)
    history = session.execute(sa.select(changes.c.id, changes.c.name_key, changes.c.created_at)
                              .where(changes.c.id.in_(last), changes.c.undo_of.is_(None),
                                     changes.c.name_key.contains(term, autoescape=True))
                              .order_by(changes.c.id.desc()).limit(10)).mappings().all()
    return dict(bases=bases[:30], products=products[:30], more=len(products) > 30 or len(bases) > 30,
                history=history)


@router.post("/products/inspect")
def inspect_product_line(payload: Example, session: AdminDB):
    key = _key(payload.text)
    result = receipt_names.preview(session, payload.text)
    result["aliases"] = _rows(session, key)
    fat = receipt_names.FAT.fullmatch(key)
    result["stem_aliases"] = _rows(session, fat[1]) if fat else []
    last = _latest(session, key)
    result["undo_id"] = last.id if last and last.undo_of is None and last.after_rows == result["aliases"] else None
    return result


def _stale():
    raise HTTPException(409, "Справочник изменился или проверка устарела. Повторите предпросмотр")


def _approval(db, summary, ticket):
    # Подтверждение относится к конкретному сотруднику, изменению и видимому результату.
    # Это не токен входа: другая аудитория, нет sub, текст примера не передаётся.
    audience = f"alias-preview:{settings.db_schema}:{db.info['audit'].actor_id}"
    digest = sha256(json.dumps(jsonable_encoder(summary), sort_keys=True).encode()).hexdigest()
    if ticket is None:
        return jwt.encode(dict(aud=audience, digest=digest, exp=datetime.now(timezone.utc) + timedelta(minutes=10)),
                          settings.jwt_secret, algorithm=settings.jwt_algorithm)
    try:
        claims = jwt.decode(ticket, settings.jwt_secret, algorithms=[settings.jwt_algorithm],
                            audience=audience, options={"require": ["exp"]})
    except jwt.InvalidTokenError:
        _stale()
    if claims.get("digest") != digest:
        _stale()


def _change(db, *, edit=None, undo_id=None, ticket=None):
    # Сериализуем также с записью через старые ручки владельца, в том числе
    # когда для нового ключа пока нет ни одной строки для SELECT FOR UPDATE.
    dialect = db.get_bind().dialect
    table = dialect.identifier_preparer.format_table(ProductAlias.__table__)
    db.execute(sa.text(f"LOCK TABLE {table} IN SHARE ROW EXCLUSIVE MODE"))
    if undo_id is not None:
        key = db.scalar(sa.select(changes.c.name_key).where(changes.c.id == undo_id))
        if not key:
            raise HTTPException(404, "Изменение не найдено")
        text = key
    else:
        text = edit.text
        key = _key(text)
    old = _rows(db, key)
    last = _latest(db, key)
    if undo_id is not None:
        if not last or last.id != undo_id or last.undo_of is not None or old != last.after_rows:
            _stale()
        removed = [row for row in old if row not in last.before_rows]
        added = [row for row in last.before_rows if row not in old]
    else:
        target = dict(base_product_id=edit.base_product_id, variant_id=edit.variant_id)
        matches = [r for r in old if (r["base_product_id"], r["variant_id"]) ==
                   (edit.base_product_id, edit.variant_id)]
        if bool(matches) != (edit.operation == "remove"):
            _stale()
        if edit.operation == "add":
            try:
                receipt_names._validate_target(db, key, edit)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        added, removed = ([target], []) if edit.operation == "add" else ([], matches)
    row, = added or removed
    base = db.get(BaseProduct, row["base_product_id"])
    variant = db.get(ProductVariant, row["variant_id"]) if row["variant_id"] else None
    before = receipt_names.preview(db, text)
    def write(*, simulate):
        if removed:
            db.execute(sa.delete(ProductAlias).where(ProductAlias.id == row["id"]))
        else:
            values = dict(row, name_key=key)
            if simulate:
                values["id"] = -1
            db.execute(sa.insert(ProductAlias).values(**values))

    # Прогоняем штатный распознаватель в SAVEPOINT. Временный ID не расходует
    # последовательность на предпросмотре и при отказе в подтверждении.
    with db.begin_nested() as trial:
        write(simulate=True)
        after = receipt_names.preview(db, text)
        trial.rollback()
    summary = dict(key=key, operation="add" if added else "remove", undo_of=undo_id,
                   base=base.name, variant=variant.name if variant else None,
                   before=before, after=after, count_before=len(old), count_after=len(old) + (1 if added else -1))
    proof = _approval(db, [summary, old, row, last.id if last else None], ticket)
    if ticket is None:
        return dict(**summary, ticket=proof)
    write(simulate=False)
    event_id = db.scalar(sa.insert(changes).values(
        name_key=key, created_at=datetime.now(timezone.utc), before_rows=old,
        after_rows=_rows(db, key), undo_of=undo_id,
    ).returning(changes.c.id))
    result = dict(id=event_id, key=key, undo_of=undo_id)
    return result if undo_id is not None else created(db, result)


@router.post("/products/preview")
def preview_alias_change(payload: Edit, session: AdminDB):
    return _change(session, edit=payload)


@router.post("/products/apply")
def apply_alias_change(payload: Apply, session: AdminDB):
    return _change(session, edit=payload.edit, ticket=payload.ticket)


@router.post("/products/changes/{change_id}/preview")
def preview_alias_undo(change_id: int, session: AdminDB):
    return _change(session, undo_id=change_id)


@router.post("/products/changes/{change_id}/undo")
def undo_alias_change(change_id: int, payload: Confirmation, session: AdminDB):
    return _change(session, undo_id=change_id, ticket=payload.ticket)
