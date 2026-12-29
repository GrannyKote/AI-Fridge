"""ADM-07. Здесь доступны только общие версии, не рецепты и не цены семей."""
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select

from ..admin_access import AdminDB, admin_guard, created
from ..dish_models import DishVersion as Version, DishWorkspace as Workspace
from ..services.dish_photo import clean_photo
from ..services.dish_versions import dish_nutrition, published
from .family import ALLERGENS

router = APIRouter(prefix="/api/admin", tags=["admin-dishes"], dependencies=[admin_guard])
POLICY = {
    "list_dishes": ("dish", None, "editor"),
    "get_dish": ("dish", "dish_id", "editor"),
    "create_dish": ("dish", None, "editor"),
    "save_dish": ("dish", "dish_id", "editor"),
    "review_dish": ("dish", "dish_id", "editor"),
    "return_dish": ("dish", "dish_id", "editor"),
    "publish_dish": ("dish", "dish_id", "editor"),
    "dish_history": ("dish", "dish_id", "editor"),
    "dish_version": ("dish", "dish_id", "editor"),
}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True, allow_inf_nan=False)


class Ingredient(Payload):
    name: str = Field(min_length=1, max_length=120)
    amount: float = Field(gt=0, le=1e9, multiple_of=0.0001)
    unit: Literal["г", "кг", "мл", "л", "шт"]


class Nutrients(Payload):
    kcal: float = Field(ge=0, le=100000)
    protein: float = Field(ge=0, le=10000)
    fat: float = Field(ge=0, le=10000)
    carbs: float = Field(ge=0, le=10000)


class Recipe(Payload):
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=32)
    base_portions: int = Field(gt=0, le=1000)
    yield_g: int | None = Field(default=None, gt=0, le=1000000)
    minutes: int = Field(gt=0, le=10080)
    difficulty: str = Field(min_length=1, max_length=30)
    steps: list[Annotated[str, Field(min_length=1, max_length=4000)]] = Field(min_length=1, max_length=100)
    ingredients: list[Ingredient] = Field(min_length=1, max_length=150)
    nutrition_source: str = Field(default="", max_length=300)
    per_portion: Nutrients | None = None
    allergens: list[str] = Field(default_factory=list, max_length=len(ALLERGENS))
    photo: str | None = Field(default=None, max_length=200000)

    @field_validator("photo")
    @classmethod
    def thumbnail(cls, value):
        return clean_photo(value) if value is not None else None

    @model_validator(mode="after")
    def consistent(self):
        if len("\n".join(self.steps)) > 4000:
            raise ValueError("Сократите инструкцию до 4000 знаков")
        if len({key(i.name) for i in self.ingredients}) != len(self.ingredients):
            raise ValueError("Объедините повторяющиеся ингредиенты")
        if set(self.allergens) - set(ALLERGENS) or len(set(self.allergens)) != len(self.allergens):
            raise ValueError("Проверьте список аллергенов")
        if self.per_portion and not self.nutrition_source:
            raise ValueError("Укажите источник ручных значений КБЖУ")
        return self


class Revision(Payload):
    revision: int = Field(gt=0)


class Edit(Revision):
    recipe: Recipe


def key(text):
    return " ".join(text.casefold().replace("ё", "е").split())


def detail(work, row):
    return dict(id=work.id, revision=work.revision, published=work.published, version=row.version,
                stage=row.stage, updated_at=row.updated_at, recipe=dict(row.content, photo=row.photo),
                nutrition=dish_nutrition(row.content))


def current(db, dish_id, revision=None):
    query = select(Workspace).where(Workspace.id == dish_id)
    work = db.scalar(query.with_for_update(read=revision is None))
    if not work:
        raise HTTPException(404, "Блюдо не найдено")
    if revision is not None and revision != work.revision:
        raise HTTPException(409, "Версия изменилась. Откройте блюдо заново")
    row = db.scalar(select(Version).where(Version.dish_id == dish_id)
                    .order_by(Version.version.desc()).limit(1))
    return work, row


def store(db, work, row, recipe):
    if row is not None:
        work.revision += 1
    if row is None or row.stage == "published":
        row = Version(dish_id=work.id, version=work.published + 1, stage="draft")
        db.add(row)
    elif row.stage != "draft":
        raise HTTPException(409, "Сначала верните версию в черновик")
    row.content = recipe.model_dump(mode="json", exclude={"photo"})
    row.photo = recipe.photo
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return detail(work, row)


@router.get("/dishes")
def list_dishes(db: AdminDB):
    query = (select(Version.dish_id, Version.version, Version.stage, Version.content["name"].as_string(),
                    Version.content["category"].as_string(), Workspace.published)
             .join(Workspace, Workspace.id == Version.dish_id)
             .distinct(Version.dish_id).order_by(Version.dish_id, Version.version.desc()))
    rows = [dict(id=i, version=v, stage=s, name=n, category=c, published=p)
            for i, v, s, n, c, p in db.execute(query)]
    return dict(items=sorted(rows, key=lambda row: (key(row["name"]), row["id"])),
                allergen_options=ALLERGENS)


@router.get("/dishes/{dish_id}")
def get_dish(dish_id: int, db: AdminDB):
    return detail(*current(db, dish_id))


@router.post("/dishes", status_code=201)
def create_dish(body: Recipe, db: AdminDB):
    work = Workspace(published=0, revision=1)
    db.add(work)
    db.flush()
    return created(db, store(db, work, None, body))


@router.put("/dishes/{dish_id}")
def save_dish(dish_id: int, body: Edit, db: AdminDB):
    work, row = current(db, dish_id, body.revision)
    return store(db, work, row, body.recipe)


def transition(db, dish_id, revision, expected, stage):
    work, row = current(db, dish_id, revision)
    if row.stage != expected:
        raise HTTPException(409, "Проверьте этап работы с блюдом")
    if stage == "review":
        if not row.content["yield_g"]:
            raise HTTPException(422, "Укажите выход готового блюда в граммах")
        if dish_nutrition(row.content)["per_portion"] is None:
            raise HTTPException(422, "Расчёт неполный. Уточните состав или укажите КБЖУ и источник")
    if stage == "published":
        # Сериализовать проверку названий при одновременной публикации разных блюд.
        db.execute(select(func.pg_advisory_xact_lock(func.hashtext("catalog:dish:publish"))))
        names = published().with_only_columns(Version.content["name"].as_string()).where(
            Version.dish_id != dish_id)
        if any(key(name) == key(row.content["name"]) for name in db.scalars(names)):
            raise HTTPException(409, "Блюдо с таким названием уже опубликовано")
        work.published = row.version
    work.revision += 1
    row.stage = stage
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return detail(work, row)


@router.post("/dishes/{dish_id}/review")
def review_dish(dish_id: int, body: Revision, db: AdminDB):
    return transition(db, dish_id, body.revision, "draft", "review")


@router.post("/dishes/{dish_id}/return")
def return_dish(dish_id: int, body: Revision, db: AdminDB):
    return transition(db, dish_id, body.revision, "review", "draft")


@router.post("/dishes/{dish_id}/publish")
def publish_dish(dish_id: int, body: Revision, db: AdminDB):
    return transition(db, dish_id, body.revision, "review", "published")


@router.get("/dishes/{dish_id}/history")
def dish_history(dish_id: int, db: AdminDB):
    rows = db.execute(select(Version.version, Version.content["name"].as_string(), Version.updated_at)
                      .where(Version.dish_id == dish_id, Version.stage == "published")
                      .order_by(Version.version.desc()))
    return [dict(version=v, name=n, updated_at=t) for v, n, t in rows]


@router.get("/dishes/{dish_id}/history/{version}")
def dish_version(dish_id: int, version: Annotated[int, Path(gt=0, le=2147483647)], db: AdminDB):
    work = db.get(Workspace, dish_id)
    row = db.get(Version, (dish_id, version))
    if not work or not row or row.stage != "published":
        raise HTTPException(404, "Публикация не найдена")
    return detail(work, row)
