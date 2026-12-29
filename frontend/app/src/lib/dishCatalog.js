const normalize = text => text.toLowerCase().replaceAll('ё','е').trim().replace(/\s+/g,' ')

// Название из учебного примера и разговорное название в каталоге.
// Не расширяем состав: овсяные хлопья встречаются и в печенье.
function searchableTitle(name) {
  const title = normalize(name)
  if (/(^| )овсянка( |$)/u.test(title)) return title + ' овсяная каша'
  if (/(^| )овсяная каша( |$)/u.test(title)) return title + ' овсянка'
  return title
}

export function searchDishes(rows, query, category, {minutes,difficulty,favourites,photos,avoid=[],exclude=''} = {}) {
  const q = normalize(query)
  const excluded = exclude.split(/[,;]/).map(normalize).filter(Boolean)
  return rows.filter(d => {
    if (category && d.category !== category) return false
    if (minutes && !(d.minutes <= Number(minutes))) return false
    if (difficulty && d.difficulty !== difficulty) return false
    if (favourites && !favourites.includes(d.id)) return false
    if (photos && !d.has_photo && (d.version > 1 || !photos(d.id))) return false
    if (avoid.length && (!Array.isArray(d.nutrition?.allergens) || d.nutrition.missing?.length ||
        avoid.some(tag => d.nutrition.allergens.includes(tag)))) return false
    if (excluded.length && d.ingredients.some(i => excluded.some(token => normalize(i.name).includes(token)))) return false
    const words = normalize([searchableTitle(d.name), ...d.ingredients.map(i => i.name)].join(' '))
    return q.split(' ').every(token => words.includes(token))
  }).sort((a,b) => Number(normalize(b.name).includes(q)) - Number(normalize(a.name).includes(q)))
}

export function savedFavourites(key) {
  try {
    const ids = key && JSON.parse(localStorage.getItem(key))
    return Array.isArray(ids) ? [...new Set(ids.filter(id => Number.isInteger(id) && id>0))] : []
  } catch { return [] }
}

export function dishPreview(dish, portions) {
  return dish.ingredients.map(i => ({...i, amount:i.amount * portions / dish.base_portions}))
}

export function dishDraft(dish, portions, day) {
  // Никогда не подставлять id каталога в адрес изменения семейного блюда.
  return {name:dish.name, portions, base_portions:dish.base_portions, template_id:dish.id,
    instructions:dish.steps?.join('\n'),
    planned_at:day+'T'+({'Завтрак':'08:00','Обед':'13:00','Перекус':'16:00'}[dish.category] || '18:00'),
    ingredients:dish.ingredients.map(i => ({...i}))}
}
