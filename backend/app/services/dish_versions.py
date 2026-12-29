"""Одно чтение опубликованной версии для меню и каталога, без пересылки фото списком."""
from sqlalchemy import select

from ..dish_models import DishVersion, DishWorkspace
from .nutrition import nutrition


def published():
    return (select(DishVersion.dish_id, DishVersion.version, DishVersion.content,
                   DishVersion.photo.is_not(None).label("has_photo"))
            .join(DishWorkspace, DishWorkspace.id == DishVersion.dish_id)
            .where(DishVersion.version == DishWorkspace.published, DishVersion.stage == "published")
            .order_by(DishVersion.dish_id))


def dish_nutrition(content):
    ingredients = [dict(i, amount=i["amount"] * 1000, unit={"кг": "г", "л": "мл"}[i["unit"]])
                   if i["unit"] in ("кг", "л") else i for i in content["ingredients"]]
    info = nutrition(ingredients, content["base_portions"])
    info["allergens"] = sorted(set(info["allergens"]) | set(content["allergens"]))
    if content["per_portion"] is not None:
        # Сохраняем missing: неизвестный состав по-прежнему исключается при ограничениях.
        info.update(per_portion=content["per_portion"], attribution=content["nutrition_source"],
                    manual=True, assumptions=[],
                    warning="КБЖУ указаны редактором. Проверьте состав и следы аллергенов на упаковке.")
    elif content["nutrition_source"]:
        info["assumptions"].append(content["nutrition_source"])
    return info
