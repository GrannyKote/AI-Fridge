const normalize = text => text.toLowerCase().replaceAll('ё','е').trim().replace(/\s+/g,' ')

export function searchDishes(rows, query, category) {
  const q = normalize(query)
  return rows.filter(d => {
    if (category && d.category !== category) return false
    const words = normalize([d.name, ...d.ingredients.map(i => i.name)].join(' '))
    return q.split(' ').every(token => words.includes(token))
  }).sort((a,b) => Number(normalize(b.name).includes(q)) - Number(normalize(a.name).includes(q)))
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
