const time = new Intl.DateTimeFormat('ru-RU', {
  timeZone:'Europe/Moscow', dateStyle:'short', timeStyle:'short',
})

export function cookingHistory(rows) {
  return rows.filter(r => !r.undone_at && !r.cancelled && r.cooked !== false &&
    r.cooked_at && Number.isFinite(Date.parse(r.cooked_at)))
    .map(r => ({
      id:r.id, name:r.name, portions:r.portions, cookedAt:r.cooked_at,
      when:time.format(new Date(r.cooked_at)),
      used:r.ingredients.flatMap((item,index) => {
        const amount = r.amounts[index]
        return amount > 0 ? [{name:item.name, unit:item.unit, amount}] : []
      }),
    }))
}
