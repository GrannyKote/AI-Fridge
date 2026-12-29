import { shiftDay } from './calendarDays.js'
import { dateAfterDays, soonThresholdOf } from './pantry.js'

// The same dimensions as mealNeeds and the server. Match stock by exact name,
// not by the forgiving substring search used for preferences.
const scales = new Map([
  ['г', ['г', 1]], ['кг', ['г', 1000]], ['мл', ['мл', 1]], ['л', ['мл', 1000]], ['шт', ['шт', 1]],
])
const clean = text => typeof text === 'string' ? text.trim().replace(/\s+/g, ' ') : ''
const word = text => clean(text).toLowerCase().replaceAll('ё', 'е')
const terms = value => (Array.isArray(value) ? value : String(value ?? '').split(/[,;]/)).map(word).filter(Boolean)
const keyOf = (name, unit) => JSON.stringify([clean(name).toLowerCase(), unit])
const positive = n => Number.isFinite(n) && n > 0
const precise = n => Number(n.toPrecision(12))
const isDay = date => typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) && shiftDay(date, 0) === date
const bounded = (n, max) => Number.isInteger(n) && n > 0 && n <= max

function settings(options) {
  const members = options.members || []
  const collect = (extra, field) => [...new Set([...terms(extra), ...members.flatMap(m => terms(m[field]))])]
  const budget = options.budget
  const today = options.today ?? dateAfterDays(0)
  return {
    ...options,
    today, start: options.start ?? today,
    portions: Number(options.portions ?? 2),
    days: Number(options.days ?? 7),
    batchDays: Number(options.batchDays ?? 1),
    budget: budget != null && String(budget).trim() && Number.isFinite(Number(budget)) && Number(budget) >= 0
      ? Number(budget) : null,
    avoid: collect(options.avoid, 'allergens'),
    exclude: collect(options.exclude, 'exclusions'),
    preferences: collect(options.preferences, 'preferences'),
  }
}

// Aggregate repeated ingredient rows before looking up a lot. Never round up
// fractional pieces: two half-eggs on different days require one egg.
function combine(items) {
  const grouped = new Map()
  for (const item of items) {
    const scale = scales.get(item.unit)
    const name = clean(item.name)
    if (!scale || !name || !positive(item.amount)) return []
    const [unit, factor] = scale
    const key = keyOf(name, unit)
    const total = grouped.get(key) ?? {name, amount: 0, unit}
    total.amount = precise(total.amount + item.amount * factor)
    if (!positive(total.amount)) return []
    grouped.set(key, total)
  }
  return [...grouped.values()]
}

function candidates(dishes, options) {
  const result = []
  for (const dish of dishes) {
    const base = dish.base_portions ?? dish.portions
    if (!bounded(base, 1000) || !Array.isArray(dish.ingredients)) continue
    if (options.category && dish.category !== options.category) continue
    if (options.minutes && !(positive(dish.minutes) && dish.minutes <= Number(options.minutes))) continue
    if (options.difficulty && dish.difficulty !== options.difficulty) continue
    if (options.avoid.length) {
      const nutrition = dish.nutrition
      if (!Array.isArray(nutrition?.allergens) || nutrition.missing?.length ||
          nutrition.allergens.some(tag => options.avoid.includes(word(tag)))) continue
    }
    const items = combine(dish.ingredients)
    if (!items.length) continue
    const products = items.map(i => word(i.name))
    if (options.exclude.some(token => products.some(name => name.includes(token)))) continue
    const preferred = options.preferences.some(token =>
      word(dish.name).includes(token) || products.some(name => name.includes(token)))
    const favourite = Boolean(options.favourites?.includes(dish.id))
    result.push({dish, base, items, preferred, favourite})
  }
  return result
}

// Inventory and pricing have different lifetimes. A past purchase can supply
// a unit price, but never an edible quantity after expiry. Prices are per
// original quantity, not the remaining fraction or the number of packages.
function inventory(stock, options) {
  const lots = new Map()
  const rates = new Map()
  const seen = new Set()
  const productIds = new Map()
  const latest = new Map()
  for (const row of stock) {
    const scale = scales.get(row.unit)
    if (!scale || !clean(row.name) || row.needs_review || row.is_deleted) continue
    if (row.id != null && seen.has(row.id)) continue
    seen.add(row.id)
    const [unit, factor] = scale
    const key = keyOf(row.name, unit)
    if (!productIds.has(key)) productIds.set(key, new Set())
    productIds.get(key).add(row.product_id)
    if (positive(row.quantity) && positive(row.price) && (!latest.has(key) || row.id > latest.get(key))) {
      rates.set(key, row.price / (row.quantity * factor))
      latest.set(key, row.id)
    }
    if (row.is_consumed || row.is_over || row.is_wasted || !positive(row.remaining) ||
        !isDay(row.best_before) || row.best_before < options.start) continue
    if (!lots.has(key)) lots.set(key, [])
    lots.get(key).push({row, left: precise(row.remaining * factor)})
  }
  for (const entries of lots.values()) {
    entries.sort((a, b) => a.row.best_before.localeCompare(b.row.best_before))
  }
  for (const [key, ids] of productIds) if (ids.size > 1) rates.delete(key)
  for (const price of options.prices || []) {
    const scale = scales.get(price.unit)
    if (scale && positive(price.price)) rates.set(keyOf(price.name, scale[0]), price.price / scale[1])
  }
  return {lots, rates}
}

function estimate(missing, rates) {
  let total = 0
  for (const item of missing) {
    const rate = rates.get(keyOf(item.name, item.unit))
    if (!positive(rate)) return null
    total += item.amount * rate
  }
  return Number.isFinite(total) ? Math.round(precise(total * 100)) / 100 : null
}

// Trial allocations reference private lot copies. Only the winning candidate
// commits them, so a preview never reduces the next candidate's coverage.
function evaluate(candidate, pantry, date, portions) {
  const {dish, base, items, favourite, preferred} = candidate
  const used = [], expiring = [], missing = [], allocations = [], ambiguous = []
  let coverage = 0
  for (const {name, amount, unit} of items) {
    const required = precise(amount * portions / base)
    let rest = required
    // Recheck identities for each day: an ambiguous lot may have expired
    // since the previous cooking. The consume endpoint refuses such a mix.
    const available = (pantry.lots.get(keyOf(name, unit)) || [])
      .filter(lot => lot.left > 0 && lot.row.best_before >= date)
    if (new Set(available.map(lot => lot.row.product_id)).size > 1) {
      ambiguous.push(name)
      missing.push({name, amount: required, unit})
      continue
    }
    for (const lot of available) {
      const {row, left} = lot
      const take = Math.min(rest, left)
      const use = {id: row.id, name, unit, amount: take, best_before: row.best_before}
      used.push(use)
      allocations.push({lot, take})
      if (row.best_before <= shiftDay(date, soonThresholdOf(row))) expiring.push(use)
      rest = precise(rest - take)
      if (rest <= required * 1e-12) { rest = 0; break }
    }
    if (rest > 0) missing.push({name, amount: rest, unit})
    // Mean fulfilled fraction: no adding grams to pieces or millilitres.
    coverage += 1 - rest / required
  }
  const ready = !missing.length
  // A server-side price per portion may include purchases no longer in
  // stock. It says nothing about prices of individual missing components.
  let cost = estimate(missing, pantry.rates)
  if (cost == null && !used.length && positive(dish.cost?.per_portion) && !dish.cost.missing?.length) {
    cost = Math.round(precise(dish.cost.per_portion * portions * 100)) / 100
  }
  const reasons = [ready ? 'Все ингредиенты есть в запасах' : 'Нужно докупить: ' + missing.map(i => i.name).join(', ')]
  if (ambiguous.length) reasons.push('Уточните одноимённые продукты в кладовой: ' + ambiguous.join(', '))
  if (expiring.length) reasons.push('Скоро истекает срок: ' + [...new Set(expiring.map(i => i.name))].join(', '))
  if (preferred) reasons.push('Учитывает предпочтения семьи')
  if (favourite) reasons.push('В избранном')
  if (cost == null) reasons.push('Известны не все цены докупки')
  const entry = {dish, date, portions, coverage: precise(coverage / items.length),
    ready, used, expiring, missing, cost, reasons}
  return {entry, allocations, preferred, favourite}
}

function ranked(pool, pantry, options, date, portions, repeats, allowance) {
  const results = []
  for (const candidate of pool) {
    const trial = evaluate(candidate, pantry, date, portions)
    const {ready, expiring, cost, coverage, dish} = trial.entry
    if ((options.readyOnly && !ready) || (options.expiringOnly && !expiring.length)) continue
    // A soft weekly limit: choose an affordable option before an unknown
    // one, and the cheapest priced fallback if nothing fits today's share.
    trial.tier = allowance == null ? 0 : cost == null ? 2 : cost > allowance ? 1 : 0
    trial.score = coverage * 100 + (ready ? 30 : 0) +
      (expiring.length ? 18 : 0) + (expiring.some(i => i.best_before === date) ? 8 : 0) +
      (trial.preferred ? 10 : 0) + (trial.favourite ? 5 : 0) - (repeats.get(dish) || 0) * 16
    // Catalogue variants often share a base. Break otherwise equal ties
    // by the first ingredient, without demoting a higher-coverage meal.
    trial.baseName = word(candidate.items[0].name)
    trial.baseRepeats = repeats.get(trial.baseName) || 0
    results.push(trial)
  }
  return results.sort((a, b) => a.tier - b.tier ||
    (a.tier === 1 && a.entry.cost - b.entry.cost) || b.score - a.score ||
    a.baseRepeats - b.baseRepeats || a.entry.missing.length - b.entry.missing.length)
}

/** Independent alternatives for one cooking date; portions are NOT multiplied. */
export function rankDishes(dishes, stock, options = {}) {
  const config = settings(options)
  if (!isDay(config.start) || !isDay(config.today) || config.start < config.today ||
      !bounded(config.portions, 1000)) return []
  return ranked(candidates(dishes, config), inventory(stock, config), config,
    config.start, config.portions, new Map(), config.budget).map(result => result.entry)
}

/** One cooking per batch. Ingredients are consumed on the cooking day.
 * options.picks pins a dish ID by date but never overrides exclusions.
 * All money refers to the missing quantities (no retail pack rounding).
 */
export function planWeek(dishes, stock, options = {}) {
  const config = settings(options)
  const {start, portions, days, batchDays, budget} = config
  const entries = [], warnings = []
  if (!isDay(start) || !isDay(config.today) || start < config.today || !bounded(days, 7) || !bounded(batchDays, 3) ||
      !bounded(portions, 1000) || portions * Math.min(days, batchDays) > 1000 || !shiftDay(start, days - 1)) {
    return {entries, missing: [], cost: null, overBudget: null,
      warnings: ['Проверьте дату, число порций и длительность плана.']}
  }
  const pool = candidates(dishes, config)
  const pantry = inventory(stock, config)
  const repeats = new Map()
  let knownCost = 0
  for (let offset = 0; offset < days; offset += batchDays) {
    const date = shiftDay(start, offset)
    const span = Math.min(batchDays, days - offset)
    const allowance = budget == null ? null : Math.max(0, budget - knownCost) * span / (days - offset)
    const trials = ranked(pool, pantry, config, date, portions * span, repeats, allowance)
    const pick = config.picks?.[date]
    const manual = pick == null ? null : trials.find(t => String(t.entry.dish.id) === String(pick))
    if (pick != null && !manual) warnings.push(date + ': выбранное блюдо недоступно при текущих ограничениях.')
    const winner = manual || trials[0]
    if (!winner) continue
    const {entry, allocations} = winner
    for (const {lot, take} of allocations) lot.left = precise(lot.left - take)
    repeats.set(entry.dish, (repeats.get(entry.dish) || 0) + 1)
    repeats.set(winner.baseName, winner.baseRepeats + 1)
    if (entry.cost != null) knownCost += entry.cost
    if (manual) entry.reasons.push('Выбрано вручную')
    if (span > 1) entry.reasons.push('Порции рассчитаны на ' + span + ' дня')
    // Повторный выбор только среди доступных на конкретную дату вариантов.
    // Не сохраняем временные расчёты и ссылки на изменяемые остатки.
    const alternatives = trials.filter(t => t !== winner).map(t => t.entry.dish)
    entries.push({...entry, days: span, alternatives})
  }
  const missing = combine(entries.flatMap(e => e.missing))
  const cost = !entries.length || entries.some(e => e.cost == null) ? null :
    estimate(missing, pantry.rates) ?? precise(knownCost)
  const overBudget = cost == null || budget == null ? null : cost > budget
  if (!entries.length) warnings.push('Нет блюд под выбранные ограничения.')
  else {
    if (entries.length < Math.ceil(days / batchDays)) warnings.push('Не для всех дней нашлись подходящие блюда.')
    if (cost == null) warnings.push('Итог докупки неизвестен: не хватает цен в совместимых единицах.')
    if (overBudget) warnings.push('Оценка докупки превышает бюджет.')
  }
  return {entries, missing, cost, overBudget, warnings}
}
