from datetime import date, datetime, time
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    func,
    false,
    Integer,
    JSON,
    LargeBinary,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .config import settings
from .database import Base

SCHEMA = settings.db_schema


class User(Base):
    __tablename__ = "user"
    __table_args__ = (
        CheckConstraint(
            "(is_admin IS TRUE AND admin_role IS NOT NULL AND "
            "admin_role IN ('owner','support','analyst','editor','operator'))"
            " OR (is_admin IS NOT TRUE AND admin_role IS NULL)", name="ck_user_admin_role"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(256), nullable=False)
    password: Mapped[str] = mapped_column(String(256), nullable=False)
    session_version: Mapped[int] = mapped_column(Integer, server_default="1")
    recovery_digest: Mapped[str | None] = mapped_column(String(64))
    # True — панель администратора; у обычных пользователей False.
    is_admin: Mapped[bool | None] = mapped_column(Boolean)
    admin_role: Mapped[str | None] = mapped_column(String(16))


LOGIN_INDEX = "uq_user_login_normalized"
Index(LOGIN_INDEX, func.lower(func.trim(User.login)), unique=True)


class AdminAudit(Base):
    """Снимок на момент действия. Удаление профиля не удаляет историю."""
    __tablename__ = "admin_audit"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    actor_id: Mapped[int] = mapped_column(Integer)
    actor_role: Mapped[str | None] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(48))
    object_type: Mapped[str] = mapped_column(String(24))
    object_id: Mapped[int | None] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(32))
    result: Mapped[str] = mapped_column(String(12))
    status_code: Mapped[int] = mapped_column(SmallInteger)
    old_role: Mapped[str | None] = mapped_column(String(16))
    new_role: Mapped[str | None] = mapped_column(String(16))


class CreatedUser(Base):
    __tablename__ = "created_user"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    login: Mapped[str | None] = mapped_column(String(512))
    date_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), nullable=False)
    ip: Mapped[str] = mapped_column(String(256), nullable=False)


class LoginAttempt(Base):
    __tablename__ = "login_attempt"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    login: Mapped[str] = mapped_column(String(512), nullable=False)
    # В базе это TIME WITH TIME ZONE, не timestamp.
    date_time: Mapped[time] = mapped_column(Time(timezone=True), nullable=False)
    is_success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), nullable=False)
    ip: Mapped[str] = mapped_column(String(256), nullable=False)


# В базе у user_group и user_group_user составные первичные ключи —
# (id, name) и (id, id_user_group). Для ORM достаточно колонки id: она
# заполняется из последовательности и однозначно определяет строку.
class UserGroup(Base):
    __tablename__ = "user_group"
    __table_args__ = (
        CheckConstraint(
            "data_mode IN ('legacy', 'demo')" if settings.is_demo
            else "data_mode IN ('legacy', 'real')",
            name="ck_user_group_data_mode",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    data_mode: Mapped[str] = mapped_column(String(8), nullable=False, server_default="legacy")
    trial_start_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    trial_end_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    research_first_cycle: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    access_source: Mapped[str] = mapped_column(String(12), server_default="DIRECT")
    pilot_withdrawn: Mapped[bool] = mapped_column(Boolean, server_default=false())
    pilot_assigned_wave: Mapped[str | None] = mapped_column(String(16))


class UserGroupUser(Base):
    __tablename__ = "user_group_user"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user: Mapped[int] = mapped_column(Integer, nullable=False)
    id_user_group: Mapped[int] = mapped_column(Integer, nullable=False)


class ProductCategory(Base):
    __tablename__ = "product_category"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)


class BaseProduct(Base):
    __tablename__ = "base_product"
    __table_args__ = (
        UniqueConstraint("id_product_category", "name"),
        UniqueConstraint("id", "id_product_category"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    expires_in: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    name: Mapped[str] = mapped_column(String(512))
    id_product_category: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.product_category.id"))


class ProductVariant(Base):
    __tablename__ = "product_variant"
    __table_args__ = (
        UniqueConstraint("base_product_id", "name"),
        UniqueConstraint("id", "base_product_id"),
        CheckConstraint("fat_percent BETWEEN 0 AND 100"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    base_product_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.base_product.id"))
    name: Mapped[str] = mapped_column(String(512))
    fat_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))


class ProductAlias(Base):
    __tablename__ = "product_alias"
    __table_args__ = (
        ForeignKeyConstraint(["variant_id", "base_product_id"],
                             [f"{SCHEMA}.product_variant.id", f"{SCHEMA}.product_variant.base_product_id"]),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name_key: Mapped[str] = mapped_column(String(512))
    base_product_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.base_product.id"))
    variant_id: Mapped[int | None] = mapped_column(Integer)


class HouseholdAlias(Base):
    __tablename__ = "household_alias"
    __table_args__ = (
        ForeignKeyConstraint(["variant_id", "base_product_id"],
                             [f"{SCHEMA}.product_variant.id", f"{SCHEMA}.product_variant.base_product_id"]),
        UniqueConstraint("id_user_group", "name_key"),
        CheckConstraint("length(trim(name_key)) > 0"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_user_group: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id", ondelete="CASCADE"))
    name_key: Mapped[str] = mapped_column(String(512))
    base_product_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.base_product.id"))
    variant_id: Mapped[int | None] = mapped_column(Integer)
    confirmed_by: Mapped[int] = mapped_column(Integer)
    confirmed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now().astimezone())


class Product(Base):
    __tablename__ = "product"
    __table_args__ = (
        ForeignKeyConstraint(["base_product_id", "id_product_category"],
                             [f"{SCHEMA}.base_product.id", f"{SCHEMA}.base_product.id_product_category"]),
        ForeignKeyConstraint(["variant_id", "base_product_id"],
                             [f"{SCHEMA}.product_variant.id", f"{SCHEMA}.product_variant.base_product_id"]),
        CheckConstraint("variant_id IS NULL OR base_product_id IS NOT NULL"),
        {"schema": SCHEMA},
    )

    base_product_id: Mapped[int | None] = mapped_column(Integer)
    variant_id: Mapped[int | None] = mapped_column(Integer)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    id_product_category: Mapped[int] = mapped_column(Integer, nullable=False)
    # Автор продукта: NULL у позиций общего справочника.
    id_user_created: Mapped[int | None] = mapped_column(Integer)
    datetime_created: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # За сколько дней до истечения срока напомнить: первое и второе напоминание.
    first_reminder_days: Mapped[int | None] = mapped_column(SmallInteger)
    second_reminder_days: Mapped[int | None] = mapped_column(SmallInteger)
    # Срок хранения продукта в днях — подсказка для best_before в кладовой.
    expires_in: Mapped[int | None] = mapped_column(SmallInteger)
    # Место хранения по умолчанию для новых строк кладовой.
    id_storage_place: Mapped[int | None] = mapped_column(Integer)
    # Единица и количество по умолчанию при добавлении в кладовую.
    id_unit_of_measurement: Mapped[int | None] = mapped_column(Integer)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric)


class UnitOfMeasurement(Base):
    # Имя таблицы в базе начинается с пробела, поэтому оно указано как есть.
    __tablename__ = " unit_of_measurement"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)


class StoragePlace(Base):
    __tablename__ = "storage_place"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, nullable=False)


class Brand(Base):
    __tablename__ = "brand"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    name_key: Mapped[str] = mapped_column(String(256), unique=True)


class ProductPackage(Base):
    __tablename__ = "product_package"
    __table_args__ = (
        UniqueConstraint("id_product", "kind", "size", "unit"),
        UniqueConstraint("id", "id_product"),
        CheckConstraint("size > 0 AND unit IN ('г','мл','шт')"),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    id_product: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.product.id"))
    kind: Mapped[str] = mapped_column(String(24))
    size: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    unit: Mapped[str] = mapped_column(String(4))


class PantryImport(Base):
    __tablename__ = "pantry_import"
    __table_args__ = {"schema": SCHEMA}

    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), primary_key=True)
    operation_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    receipt_action_id: Mapped[int | None] = mapped_column(ForeignKey(f"{SCHEMA}.stock_action.id"))


class UserGroupProduct(Base):
    __tablename__ = "user_group_product"
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    __table_args__ = (
        ForeignKeyConstraint(["package_id", "id_product"],
                             [f"{SCHEMA}.product_package.id", f"{SCHEMA}.product_package.id_product"]),
        CheckConstraint("(package_id IS NULL AND package_count IS NULL) OR "
                        "(package_id IS NOT NULL AND package_count IS NOT NULL AND package_count > 0)"),
        {"schema": SCHEMA},
    )

    brand_id: Mapped[int | None] = mapped_column(ForeignKey(f"{SCHEMA}.brand.id"))
    package_id: Mapped[int | None] = mapped_column(Integer)
    package_count: Mapped[int | None] = mapped_column(Integer)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_group: Mapped[int] = mapped_column(Integer, nullable=False)
    id_product: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(512), nullable=False)
    id_unit_of_measurement: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    # Цена за всю позицию целиком, а не за единицу измерения.
    price: Mapped[Decimal | None] = mapped_column(Numeric)
    best_before: Mapped[date | None] = mapped_column(Date, nullable=True)
    estimated_best_before: Mapped[date | None] = mapped_column(Date, nullable=True)
    id_product_category: Mapped[int] = mapped_column(Integer, nullable=False)
    # В базе колонка создана как "Id_storage_place".
    id_storage_place: Mapped[int | None] = mapped_column("Id_storage_place", Integer)
    is_deleted: Mapped[bool | None] = mapped_column(Boolean)
    is_consumed: Mapped[bool | None] = mapped_column(Boolean)
    is_wasted: Mapped[bool | None] = mapped_column(Boolean)
    is_over: Mapped[bool | None] = mapped_column(Boolean)
    # Когда продукт попал в список колокольчика и когда это напоминание посмотрели.
    first_reminder_shown: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_reminder_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    second_reminder_shown: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    second_reminder_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserGroupPurchase(Base):
    __tablename__ = "user_group_purchase"
    __table_args__ = (
        CheckConstraint(
            "(status = 'completed' AND actual_date IS NOT NULL) OR "
            "(status IN ('planned','partial','cancelled') AND actual_date IS NULL)",
            name="ck_purchase_status",
        ),
        {"schema": SCHEMA},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_group: Mapped[int] = mapped_column(Integer, nullable=False)
    plan_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), server_default="planned", nullable=False)
    actual_date: Mapped[datetime | None] = mapped_column(DateTime)
    create_date_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class StockReview(Base):
    __tablename__ = "stock_review"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"))
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    detail: Mapped[dict] = mapped_column(JSON)
    stock_snapshot: Mapped[str] = mapped_column(String(64))


class DishTemplate(Base):
    __tablename__ = "dish_template"
    __table_args__ = (CheckConstraint("base_portions > 0"), CheckConstraint("minutes > 0", name="ck_dish_minutes"), {"schema": SCHEMA})
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(32))
    base_portions: Mapped[int]
    minutes: Mapped[int]
    difficulty: Mapped[str] = mapped_column(String(30))
    steps: Mapped[list[str]] = mapped_column(JSON)


class DishIngredient(Base):
    __tablename__ = "dish_ingredient"
    __table_args__ = (UniqueConstraint("dish_id","name"),
        CheckConstraint("amount > 0 AND position > 0 AND unit IN ('г','мл','шт','кг','л')"),
        {"schema": SCHEMA})
    dish_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.dish_template.id"), primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(Numeric(14,4))
    unit: Mapped[str] = mapped_column(String(4))


class Meal(Base):
    __tablename__ = "meal"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"))
    planned_at: Mapped[datetime]
    original: Mapped[dict] = mapped_column(JSON)
    recipe: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    consumption: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    current: Mapped[dict] = mapped_column(JSON)
    version: Mapped[int]
    cancelled: Mapped[bool]


class ListVersion(Base):
    __tablename__ = "list_version"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int]
    purchase_id: Mapped[int]
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    author: Mapped[str] = mapped_column(String(256))
    items: Mapped[list] = mapped_column(JSON)


class PurchaseEvent(Base):
    __tablename__ = "purchase_event"
    __table_args__ = (
        UniqueConstraint("household_id", "operation_id", "kind"),
        {"schema": SCHEMA},
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[int]
    cycle_id: Mapped[int]
    kind: Mapped[str] = mapped_column(String(40))
    operation_id: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str | None] = mapped_column(String(64))
    server_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(32))
    build: Mapped[str] = mapped_column(String(80))


class UserGroupPurchaseProduct(Base):
    __tablename__ = "user_group_purchase_product"
    __table_args__ = {"schema": SCHEMA}
    meal_source: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    author_id: Mapped[int | None] = mapped_column(Integer)
    edits: Mapped[list | None] = mapped_column(JSON(none_as_null=True))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_group: Mapped[int] = mapped_column(Integer, nullable=False)
    id_product: Mapped[int] = mapped_column(Integer, nullable=False)
    product_name: Mapped[str] = mapped_column(String(512), nullable=False)
    id_unit_of_measurement: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    id_product_category: Mapped[int] = mapped_column(Integer, nullable=False)
    id_user_group_purchase: Mapped[int] = mapped_column(Integer, nullable=False)
    create_date_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    is_deleted: Mapped[bool | None] = mapped_column(Boolean)
    is_purchased: Mapped[bool | None] = mapped_column(Boolean)


class FoodLog(Base):
    """Снимок результата операции и квитанция для повтора в пределах семьи."""
    __tablename__ = "food_log"
    __table_args__ = (
        CheckConstraint("action = 'eat' OR (action = 'discard' AND member_id IS NULL)"),
        CheckConstraint("slot IN ('Завтрак','Обед','Ужин','Перекус','Любое время')"),
        CheckConstraint("undone_at IS NULL OR undo_data IS NOT NULL", name="ck_food_log_undo"),
        Index("ix_food_log_day", "group_id", "day", "created_at"),
        {"schema": SCHEMA},
    )
    group_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user_group.id"), primary_key=True)
    operation_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    day: Mapped[date]
    slot: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(8))
    member_id: Mapped[int | None] = mapped_column(ForeignKey(f"{SCHEMA}.user.id"))
    items: Mapped[list] = mapped_column(JSON)
    expired: Mapped[bool]
    undo_data: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class StockAction(Base):
    __tablename__ = "stock_action"
    __table_args__ = {"schema": SCHEMA}
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int]
    kind: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cycle_id: Mapped[int | None]
    meal_id: Mapped[int | None]
    lines: Mapped[list] = mapped_column(JSON)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserGroupProductConsumption(Base):
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __tablename__ = "user_group_product_consumption"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_group_product: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    date_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class UserGroupProductWaste(Base):
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __tablename__ = "user_group_product_waste"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_group_product: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    date_time: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class Feedback(Base):
    __tablename__ = "feedback"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user: Mapped[int] = mapped_column(Integer, nullable=False)
    datetime_created: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    feedback_text: Mapped[str | None] = mapped_column(Text)
    is_seen: Mapped[bool | None] = mapped_column(Boolean)
    datetime_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class FeedbackItem(Base):
    __tablename__ = "feedback_item"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_feedback: Mapped[int] = mapped_column(Integer, nullable=False)
    # Сама картинка, приложенная к отзыву.
    item: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class News(Base):
    __tablename__ = "news"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_created: Mapped[int] = mapped_column(Integer, nullable=False)
    datetime_created: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    header: Mapped[str] = mapped_column(String(1024), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    is_deleted: Mapped[bool | None] = mapped_column(Boolean)


# В базе у news_update составной первичный ключ
# (id, id_user_updated, datetime_updated). Для ORM достаточно колонки id.
class NewsUpdate(Base):
    __tablename__ = "news_update"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user_updated: Mapped[int] = mapped_column(Integer, nullable=False)
    datetime_updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# В базе у user_news_seen составной первичный ключ (id, id_news, id_user_seen).
# Для ORM достаточно колонки id: она заполняется из последовательности.
class UserNewsSeen(Base):
    __tablename__ = "user_news_seen"
    __table_args__ = {"schema": SCHEMA}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_news: Mapped[int] = mapped_column(Integer, nullable=False)
    id_user_seen: Mapped[int] = mapped_column(Integer, nullable=False)
    datetime_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


# В базе у personal_news составной первичный ключ
# (id, id_user, id_feedback, id_user_created, datetime_created, header).
# Для ORM достаточно колонки id.
class PersonalNews(Base):
    __tablename__ = "personal_news"
    __table_args__ = (Index("ix_support_reply", "id_feedback", "id_user", "datetime_created"),
                      {"schema": SCHEMA})

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id_user: Mapped[int] = mapped_column(Integer, nullable=False)
    id_feedback: Mapped[int] = mapped_column(Integer, nullable=False)
    id_user_created: Mapped[int] = mapped_column(Integer, nullable=False)
    datetime_created: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    header: Mapped[str] = mapped_column(String(1024), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    datetime_seen: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
