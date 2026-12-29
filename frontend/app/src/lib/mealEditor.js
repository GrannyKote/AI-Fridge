export function mealScreen(draft, catalogOpen, start, end) {
  if (draft) return 'editor'
  if (catalogOpen && start && end && start <= end) return 'catalog'
  return 'calendar'
}

export function canSaveMeal(draft, saving, preparingPhoto) {
  return !saving && !preparingPhoto && Boolean(draft?.name.trim())
}

export function recipeCopy(recipe, planned_at) {
  const {name, portions, base_portions, ingredients, photo, instructions, template_id, cooking_days} = recipe
  return {name, portions, base_portions, planned_at, photo, instructions, template_id, cooking_days,
    ingredients:ingredients.map(i => ({...i}))}
}

export function mealPayload(row) {
  return {
    name:row.name.trim(), portions:Number(row.portions), planned_at:row.planned_at,
    base_portions:Number(row.base_portions || row.portions),
    ingredients:(row.ingredients || []).map(i => ({
      ...i, amount:i.amount === '' || i.amount == null ? null : Number(i.amount),
    })),
    save_recipe:!!row.save_recipe,
    ...(row.photo ? {photo:row.photo} : {}),
    ...(row.instructions ? {instructions:row.instructions} : {}),
    ...(row.template_id ? {template_id:Number(row.template_id)} : {}),
    ...(row.cooking_days ? {cooking_days:Number(row.cooking_days)} : {}),
  }
}
