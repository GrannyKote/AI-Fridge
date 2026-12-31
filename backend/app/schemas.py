from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LOGIN_PATTERN = r"^[a-zA-Z0-9._-]+$"
AdminRole = Literal["owner", "support", "analyst", "editor", "operator"]


class RegisterRequest(BaseModel):
    login: str = Field(min_length=3, max_length=20, pattern=LOGIN_PATTERN)
    password: str = Field(min_length=6, max_length=256)
    user_agent: str = Field(default="", max_length=1024)


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=1, max_length=256)
    user_agent: str = Field(default="", max_length=1024)


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    data_mode: Literal["real", "demo", "legacy"]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    login: str
    # JWT: клиент отдаёт его обратно в заголовке Authorization.
    token: str
    is_admin: bool = False
    admin_role: AdminRole | None = None
    groups: list[GroupOut] = []


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    base_unit: str | None = None
    factor: int | None = None


class PlaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class AliasCreate(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    base_product_id: int = Field(gt=0)
    variant_id: int | None = Field(default=None, gt=0)


class AliasOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name_key: str
    base_product_id: int
    variant_id: int | None


class ReceiptLine(BaseModel):
    text: str = Field(min_length=1, max_length=512, pattern=r"^[^\r\n]*\S[^\r\n]*$")


class ReceiptAmount(BaseModel):
    count: int
    size: float
    unit: str
    quantity: float
    base_unit: str


class HouseholdAliasConfirm(ReceiptLine):
    model_config = ConfigDict(extra="forbid")
    base_product_id: int = Field(gt=0)
    variant_id: int | None = Field(default=None, gt=0)
    expected_id: int | None = Field(default=None, gt=0)


class HouseholdAliasOut(AliasOut):
    confirmed_at: datetime


class ReceiptCandidate(BaseModel):
    name: str
    category: str
    base_product_id: int
    variant_id: int | None


class ReceiptPreview(BaseModel):
    household_alias_id: int | None = None
    original: str
    normalized: str
    amount: ReceiptAmount | None
    candidates: list[ReceiptCandidate]
    status: Literal["unknown", "suggested", "ambiguous"]


class BaseProductCreate(BaseModel):
    expires_in: int = Field(default=1, ge=1, le=3650, strict=True)
    name: str = Field(min_length=1, max_length=512)
    category_id: int = Field(gt=0)


class ProductVariantCreate(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    fat_percent: Decimal | None = Field(default=None, ge=0, le=100, decimal_places=2)


class VariantOut(BaseModel):
    id: int
    name: str
    fat_percent: float | None


class BaseProductOut(BaseModel):
    expires_in: int
    id: int
    name: str
    category_id: int
    category: str
    variants: list[VariantOut]


class ProductClassification(BaseModel):
    base_product_id: int | None
    variant_id: int | None


class VariantStockOut(BaseModel):
    variant_id: int | None
    quantity: float


class BaseStockOut(BaseModel):
    base_product_id: int
    unit: str
    quantity: float
    variants: list[VariantStockOut]


class ProductSuggestionOut(ProductClassification):
    id: int
    name: str
    category_id: int | None = None
    category: str | None = None
    # Срок хранения в днях: из него считается срок годности по умолчанию.
    expires_in: int | None = None
    storage_place_id: int | None = None
    unit_id: int | None = None
    quantity: float | None = None


class PackageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["pack", "bottle", "carton", "bag", "jar", "box", "tray", "can"] = "pack"
    size: Decimal = Field(gt=0, le=999999999, decimal_places=6)
    unit: str = Field(min_length=1, max_length=32)
    count: int = Field(gt=0, le=100000, strict=True)


class PackageOut(BaseModel):
    id: int
    kind: str
    size: float
    unit: str
    count: int


class PantryItemOut(ProductClassification):
    estimated_best_before: date | None = None
    needs_review: bool = False
    brand: str | None = None
    package: PackageOut | None = None
    id: int
    product_id: int | None = None
    name: str
    quantity: float
    remaining: float
    price: float | None = None
    unit: str | None = None
    unit_id: int | None = None
    category_id: int | None = None
    category: str | None = None
    storage_place_id: int | None = None
    storage_place: str | None = None
    best_before: date | None
    # За сколько дней до конца срока показывать продукт как «скоро испортится».
    first_reminder_days: int | None = None
    second_reminder_days: int | None = None
    first_reminder_shown: datetime | None = None
    first_reminder_seen: datetime | None = None
    second_reminder_shown: datetime | None = None
    second_reminder_seen: datetime | None = None
    is_consumed: bool = False
    is_wasted: bool = False
    is_deleted: bool = False
    is_over: bool = False


class PantryItemCreate(BaseModel):
    purchased_at: date | None = None
    brand: str | None = Field(default=None, max_length=128)
    package: PackageInput | None = None
    name: str = Field(min_length=1, max_length=512)
    category: str = Field(min_length=1, max_length=512)
    unit_id: int | None = None
    quantity: float | None = Field(default=None, gt=0)
    price: float | None = Field(default=None, ge=0)
    best_before: date | None
    storage_place_id: int | None = None
    product_id: int | None = None


class PantryItemUpdate(PantryItemCreate):
    """Редактирование: quantity — текущий остаток, не изначальное количество."""


class LotReview(BaseModel):
    remaining: Decimal | None = Field(ge=0, le=10**12, allow_inf_nan=False)
    expected: Decimal = Field(ge=0, allow_inf_nan=False)
    expected_review: bool


class ConsumptionCreate(BaseModel):
    expected: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    quantity: float = Field(gt=0)


class PantryMoveCreate(BaseModel):
    item_ids: list[int] = Field(min_length=1)
    storage_place_id: int


class CategoryUsageOut(BaseModel):
    id: int | None = None
    name: str
    unit: str | None = None
    consumed: float
    wasted: float


class UsageSeriesOut(BaseModel):
    entries: int
    total: float
    per_day: float
    buckets: list[float]


class ProductUsageOut(BaseModel):
    product_id: int | None = None
    name: str
    category: str | None = None
    category_id: int | None = None
    unit: str | None = None
    consumption: UsageSeriesOut | None = None
    waste: UsageSeriesOut | None = None


class UsageStatsOut(BaseModel):
    period: str
    period_days: int
    categories: list[CategoryUsageOut]
    products: list[ProductUsageOut]


class WasteCreate(BaseModel):
    expected: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    # spoiled — продукт испортился, mistake — запись добавлена ошибочно.
    reason: Literal["spoiled", "mistake"]
    quantity: float | None = Field(default=None, gt=0)


class MealSource(BaseModel):
    ingredient: str = Field(min_length=1, max_length=120)
    unit: Literal["г", "мл", "шт"]
    versions: dict[int, int] = Field(min_length=1, max_length=500)


class PurchaseCreate(BaseModel):
    meal_source: MealSource | None = None
    purchase_id: int | None = Field(default=None, gt=0)
    name: str = Field(min_length=1, max_length=512)
    category: str = Field(min_length=1, max_length=512)
    unit_id: int
    quantity: float = Field(gt=0, allow_inf_nan=False)
    product_id: int | None = None


class MealDeadline(BaseModel):
    id: int
    name: str
    planned_at: datetime


class SavedMealSource(MealSource):
    meals: list[MealDeadline] = Field(default_factory=list)


class QuantityEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: float = Field(gt=0, le=1e9, allow_inf_nan=False)


class PurchaseOut(ProductClassification):
    plan_check: str | None = None
    plan_quantity: float | None = None
    edits: list[dict] = Field(default_factory=list)
    author: str | None = None
    meal_source: SavedMealSource | None = None
    id: int
    name: str
    quantity: float
    unit: str | None = None
    category_id: int | None = None
    category: str | None = None
    expires_in: int | None = None


class PlanDateUpdate(BaseModel):
    plan_date: date


class PurchaseHeaderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    actual_date: datetime | None = None
    id: int
    status: Literal["planned", "partial", "completed", "cancelled"]
    plan_date: date | None = None


class PurchaseFinish(BaseModel):
    pending_ids: list[int]


class ExtraProduct(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    purchase_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=512)
    category: str = Field(min_length=1, max_length=512)
    product_id: int | None = Field(default=None, gt=0)
    unit_id: int = Field(gt=0)


class CheckoutItem(BaseModel):
    id: int
    # Выбранная цель в единицах строки, а не фактическое количество.
    plan_quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    extra: ExtraProduct | None = None
    replacement_id: int | None = Field(default=None, gt=0)
    unplanned: bool = False
    brand: str | None = Field(default=None, max_length=128)
    package: PackageInput | None = None
    quantity: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    price: float | None = Field(default=None, ge=0)
    best_before: date | None
    storage_place_id: int


class PurchaseCheckout(BaseModel):
    operation_id: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{1,80}$")
    items: list[CheckoutItem] = Field(min_length=1)


class FeedbackItemOut(BaseModel):
    id: int


class FeedbackOut(BaseModel):
    id: int
    id_user: int
    datetime_created: datetime
    feedback_text: str
    items: list[FeedbackItemOut] = []


class NewsListItemOut(BaseModel):
    id: int
    header: str
    is_seen: bool = False
    is_personal: bool = False


class NewsOut(BaseModel):
    id: int
    header: str
    body: str = ""
    is_seen: bool = False
    is_personal: bool = False


class AdminNewsListItemOut(BaseModel):
    id: int
    header: str


class AdminNewsOut(BaseModel):
    id: int
    header: str
    body: str = ""


class AdminNewsUpdate(BaseModel):
    header: str = Field(min_length=1, max_length=1024)
    body: str = Field(default="", max_length=20000)


class AdminFeedbackReplyCreate(BaseModel):
    header: str = Field(min_length=1, max_length=1024)
    body: str = Field(default="", max_length=20000)


class AdminFeedbackReplyOut(BaseModel):
    id: int


class AdminNewsViewerOut(BaseModel):
    login: str
    datetime_seen: datetime


class AdminFeedbackListItemOut(BaseModel):
    id: int
    login: str
    datetime_created: datetime
    text_preview: str
    is_seen: bool = False


class AdminFeedbackDetailOut(BaseModel):
    id: int
    login: str
    datetime_created: datetime
    feedback_text: str
    is_seen: bool = False
    datetime_seen: datetime | None = None
    items: list[FeedbackItemOut] = []


class AdminUserListItemOut(BaseModel):
    id: int
    login: str
    datetime_registered: datetime | None = None
    admin_role: AdminRole | None = None


class AdminRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_role: AdminRole | None
    admin_role: AdminRole | None
    reason: Literal["appointment", "transfer", "departure", "correction"]


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    actor_id: int
    actor_role: AdminRole | None
    action: str
    object_type: str
    object_id: int | None
    reason: str
    result: Literal["success", "denied", "error"]
    status_code: int
    old_role: AdminRole | None
    new_role: AdminRole | None


class AuditPage(BaseModel):
    items: list[AuditEntryOut]
    next_before_id: int | None


class IssueRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=256)


class RedeemRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    login: str = Field(min_length=1, max_length=256)
    code: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=256)
