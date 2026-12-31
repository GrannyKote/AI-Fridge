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

function calculationIssue(row) {
  const fields = ['started','n0','n1','n2','pending_first','pending_second','unknown_second','withdrawn_started','missing_start']
  if (!fields.every(key => Number.isSafeInteger(row[key]) && row[key] >= 0)) return 'Нет данных для расчёта'
  if (row.pending_first || row.pending_second) return 'Окно открыто. Доли пока не рассчитаны.'
  if (review(row).length || row.started !== row.n0 || row.n2 > row.n1 || row.n1 > row.n0)
    return 'Сначала нужна сверка данных.'
  if (!row.n0) return 'Нет данных для расчёта'
  return null
}

export function rates(row) {
  if (row.wave !== 'main') return null
  const issue = calculationIssue(row)
  if (issue) return issue
  const ratio = (a, b) => (a / b).toLocaleString('ru-RU', {style:'percent', maximumFractionDigits:1})
  return 'N1 / N0: ' + ratio(row.n1, row.n0) + ' · N2 / N1: ' + (row.n1 ? ratio(row.n2, row.n1) : 'Нет данных')
}

// Двусторонний 95%-й интервал, как в backend/pilot_report.py.
function wilson(k, n, threshold) {
  if (!n) return null
  const z = 1.9599639845400536
  const p = k / n
  const denominator = 1 + z * z / n
  const center = (p + z * z / (2 * n)) / denominator
  const radius = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
  const low = k === 0 ? 0 : Math.max(0, 100 * (center - radius))
  const high = k === n ? 100 : Math.min(100, 100 * (center + radius))
  return { k, n, percent: 100 * p, low, high, threshold }
}

export function pilotIntervals(row) {
  if (row.wave !== 'main') return null
  const issue = calculationIssue(row)
  if (issue) return { issue }
  const h1 = wilson(row.n1, row.n0, 75)
  const h2 = wilson(row.n2, row.n1, 80)
  return {
    h1, h2,
    h1Note: thresholdNote(h1),
    h2Note: row.n1 < 100 ? 'H2 неопределённа: требуется не менее 100 первых закупок.' : thresholdNote(h2),
  }
}

function thresholdNote(interval) {
  if (interval.low >= interval.threshold) return 'Нижняя граница не ниже порога.'
  if (interval.high < interval.threshold) return 'Верхняя граница ниже порога.'
  return 'Порог внутри интервала или на его верхней границе.'
}
