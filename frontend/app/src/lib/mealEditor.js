export function recipeCopy(recipe, planned_at) {
  const {name, portions, base_portions, ingredients, photo, instructions, template_id} = recipe
  return {name, portions, base_portions, planned_at, photo, instructions, template_id,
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
  }
}
