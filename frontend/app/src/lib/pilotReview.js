export const waves = { dry_run: 'Внутренний прогон', preliminary: 'Предварительная волна', main: 'Основная волна' }

export function review(row) {
  const tasks = []
  if (row.missing_start) tasks.push('Сверить время входа с журналом стартов: ' + row.missing_start)
  if (row.unknown_second) tasks.push('Уточнить вид помощи при повторе: ' + row.unknown_second)
  if (row.withdrawn_started) tasks.push('Проверить состав после отзыва согласия: ' + row.withdrawn_started)
  if (row.wave === 'preliminary' && row.started) {
    tasks.push('Сверить старты и самостоятельность в первой сессии по протоколу наблюдателя.')
    if (row.n2) tasks.push('Проверить самостоятельные повторы по протоколу: ' + row.n2)
  }
  return tasks
}

export function rates(row) {
  if (row.wave !== 'main') return null
  const fields = ['started','n0','n1','n2','pending_first','pending_second','unknown_second','withdrawn_started','missing_start']
  if (!fields.every(key => Number.isSafeInteger(row[key]) && row[key] >= 0)) return 'Нет данных для расчёта'
  if (row.pending_first || row.pending_second) return 'Окно открыто. Доли пока не рассчитаны.'
  if (review(row).length || row.started !== row.n0 || row.n2 > row.n1 || row.n1 > row.n0)
    return 'Сначала нужна сверка данных.'
  if (!row.n0) return 'Нет данных для расчёта'
  const ratio = (a, b) => (a / b).toLocaleString('ru-RU', {style:'percent', maximumFractionDigits:1})
  return 'N1 / N0: ' + ratio(row.n1, row.n0) + ' · N2 / N1: ' + (row.n1 ? ratio(row.n2, row.n1) : 'Нет данных')
}
