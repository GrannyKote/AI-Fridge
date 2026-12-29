import { readyVoiceDraft } from './readyVoiceDraft.js'

// Это только черновик: ни выбор партии, ни запись в журнал здесь не происходят.
const clean = text => text.trim().toLowerCase().replace(/\s+/gu, ' ')
const words = text => clean(text).replaceAll('ё', 'е').match(/[\p{L}\d]+/gu) ?? []
function vocabulary(groups) {
  const map = new Map()
  for (const group of groups) {
    const variants = group.split(' ')
    for (const variant of variants) map.set(variant, variants[0])
  }
  return map
}

const forms = vocabulary([
  'каша кашу каши кашей', 'овсянка овсянки овсянку', 'суп супа', 'рис риса', 'гречка гречки гречку',
  'курица курицы курицу', 'рыба рыбы рыбу', 'мясо мяса', 'хлеб хлеба', 'салат салата',
  'сыр сыра', 'творог творога', 'кефир кефира', 'молоко молока', 'масло масла', 'вода воду воды',
  'чай чая', 'сок сока', 'мука муки муку', 'сахар сахара', 'картофель картофеля', 'морковь моркови',
  'яйца яйцо яиц', 'яблоки яблоко яблока яблок', 'бананы банан банана бананов',
  'помидоры помидор помидора помидоров', 'огурцы огурец огурца огурцов',
  'котлеты котлета котлету котлет', 'бутерброды бутерброд бутерброда бутербродов',
])
const countable = new Set(['яйца', 'яблоки', 'бананы', 'помидоры', 'огурцы', 'котлеты', 'бутерброды'])
const normalName = name => forms.get(name) ?? name

// Подсказка для подтверждения, не автоматический выбор. Сравниваем слова, не подстроки.
function stem(word) {
  return normalName(word).replace(/^(.{3,}?)(?:ого|ему|ому|ая|ую|ой|ый|ий|ое|ые|ых|ов|ев|а|у|ы|и|я|о)$/u, '$1')
}

export function matchFoodName(query, candidate) {
  const keys = words(query ?? '').map(stem)
  const available = words(candidate ?? '').map(stem)
  return keys.length > 0 && keys.every(key => available.includes(key))
}

const numbers = new Map(Object.entries({
  одна:1, одно:1, одну:1, две:2, полтора:1.5, полторы:1.5, пол:0.5, половина:0.5, половину:0.5,
}))
for (const [scale, names] of [
  [1, 'один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'],
  [10, 'десять двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'],
  [100, 'сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'],
]) names.split(' ').forEach((name, i) => numbers.set(name, (i + 1) * scale))

const units = vocabulary([
  'г гр грамм грамма граммов', 'кг кило килограмм килограмма килограммов',
  'мл миллилитр миллилитра миллилитров', 'л литр литра литров',
  'шт штука штуку штуки штук', 'порц порция порцию порции порций',
])
const household = /^(?:полпорции|(?:пол)?стакан|чашк|ложк|ложек|тарелк|кусо[кч]|ломтик|горст|бан[ок]|бутыл|пач[ек]|упаков|пакет|мис[ок]|круж[ек]|дольк|щепот|немного|несколько|примерно|около|почти|пару|пара|чуть|столовую|чайную)/u
const isNumber = word => numbers.has(word) || /^\d+(?:[.,]\d+)?$/u.test(word)

function amountOf(values) {
  if (values.length === 1) return numbers.get(values[0]) ?? Number(values[0].replace(',', '.'))
  let limit = 1000
  let sum = 0
  for (const word of values) {
    const n = numbers.get(word)
    if (!Number.isInteger(n) || n >= limit) return null
    sum += n
    limit = n >= 100 ? 100 : n >= 20 ? 10 : 0
  }
  return sum
}

function itemDraft(raw) {
  const tokens = raw.replace(/(?:^| )полкило(?:грамма)?(?= |$)/gu, ' 0,5 кг')
    .replace(/(?:^| )поллитра(?= |$)/gu, ' 0,5 л')
    .replace(/(\d)(?=\p{L})/gu, '$1 ').trim().split(' ').map(word => word.replace(/\.$/u, ''))
  const values = tokens.filter(isNumber)
  const measures = tokens.filter(word => units.has(word))
  const names = tokens.filter(word => !isNumber(word) && !units.has(word) && !household.test(word))
  const name = normalName(names.join(' '))
  if (!/\p{L}/u.test(name) || /^(?:и|а|или|мы|я)$/u.test(name)) throw Error('Уточните название продукта.')
  const unresolved = {name, amount:null, unit:null}
  if (tokens.some(word => household.test(word)) || names.some(word => /\d/u.test(word)) || measures.length > 1)
    return unresolved

  // Не трактуем «рис 200» как граммы, а «два молока» как две упаковки.
  const unit = units.get(measures[0]) ?? (countable.has(name) ? 'шт' : null)
  const singular = ['порцию', 'порция', 'штука', 'штуку', 'литр', 'кило', 'килограмм'].includes(measures[0])
  const amount = values.length ? amountOf(values) : singular ? 1 : null
  const phrase = [...values, ...measures]
  const matches = ordered => ordered.every((word, i) => word === tokens[i])
  if (!matches([...phrase, ...names]) && !matches([...names, ...phrase])) return unresolved
  if (!unit || !Number.isFinite(amount) || amount <= 0 || (['шт','порц'].includes(unit) && !Number.isSafeInteger(amount)))
    return unresolved
  return {name, amount, unit}
}

function preparation(text) {
  // У формы готовых блюд один общий вес и одна порция. Не создаём второй продукт из порции.
  if (/ и |[,;] (?!порция |вес |на порцию |по |\d)/u.test(text)) throw Error('Назовите одно блюдо за раз.')
  const parts = text.replace(/ на порцию$/u, '').split(/[,;]? (?:вес (?:одной )?порции|порция(?: по)?|на порцию|по) /u)
  const total = parts[0].replace(/[,;] /gu, ' ').replace(/ (?:общий вес|вес блюда|вес|всего) /u, ' ')
  if (parts.length > 2 || /[,;](?!\d)/u.test(total)) throw Error('Назовите одно блюдо и вес его порции.')
  const item = itemDraft(total)
  let draft = normalName(text)
  if (parts.length === 2) {
    if (!['г', 'кг'].includes(item.unit)) throw Error('Уточните общий вес блюда и порции в граммах.')
    draft = item.name + ' ' + item.amount + ' ' + item.unit + ', порция ' + parts[1]
    readyVoiceDraft(draft)
  }
  return {items:[item], text:draft}
}

const actions = [
  ['eat', /^(?:съел|выпил|поел|ел|пил)[аи]?$/u],
  ['discard', /^(?:выбросил|выкинул)[аи]?$/u],
  ['buy', /^(?:купил[аи]?|приобрел|приобрел[аи])$/u],
  ['prepare', /^(?:(?:приготовил|сварил)[аи]?|испек(?:л[аи])?)$/u],
]
const slots = new Map([['завтрак','Завтрак'], ['обед','Обед'], ['ужин','Ужин'], ['перекус','Перекус']])
const otherDate = /^(?:вчера\p{L}*|позавчера|завтра|завтрашн\p{L}*|послезавтра|накануне|позавчерашн\p{L}*|назад|недел\p{L}*|(?:поза)?прошл\p{L}*|выходн\p{L}*|числа)$/u
const weekday = /^(?:понедельник\p{L}*|вторник\p{L}*|сред[ауые]|четверг\p{L}*|пятниц\p{L}*|суббот\p{L}*|воскресень\p{L}*)$/u
const month = /^(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)$/u
const datePattern = /\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|(?:^| )(?:0?[1-9]|[12]\d|3[01])[./](?:0[1-9]|1[012])(?!\d)/u
const uncertain = /^(?:не|ни|нет|никогда|ничего|если|ли|или|может|наверное|возможно|вроде|кажется|хочу|буду|планирую|собираюсь|съем|куплю|приготовлю|выброшу)$/u
const unclearAction = /^(?:купить|съесть|приготовить|выбросить|спиши|(?:списал|использовал|взял|отдал|отложил|оставил|подарил|заказал|раздал)[аи]?)$/u
const prompt = 'Начните с действия: «съел», «выпил», «выбросил», «купил» или «приготовил».'

export function parseFoodVoice(text) {
  if (typeof text !== 'string' || !text.trim()) throw Error(prompt)
  let body = clean(text).replace(/[.!]+$/u, '')
  const tokens = words(body)
  if (tokens.some(token => otherDate.test(token) || weekday.test(token) || month.test(token)) || datePattern.test(body))
    throw Error('Поддерживаются только события за сегодня. Назовите их отдельно.')
  if (tokens.some(token => uncertain.test(token)) || body.includes('?'))
    throw Error('Уточните, что произошло, без отрицаний, вопросов и предположений.')
  if (tokens.some(token => unclearAction.test(token))) throw Error(prompt)

  const meals = new Set()
  body = body.replace(/(?<!\p{L})(?:сегодня|(?:на )?(завтрак|обед|ужин|перекус))(?!\p{L})/gu, (_, meal) => {
    if (meal) meals.add(slots.get(meal))
    return ' '
  }).replace(/\s+/gu, ' ').replace(/^[,;: ]+|[,;: ]+$/gu, '')
  if (meals.size > 1) throw Error('Назовите только один приём пищи за раз.')
  const slot = [...meals][0] ?? 'Любое время'
  body = body.replace(/^(?:я|мы)[, ]+/u, '')
  const verbs = []
  for (const match of body.matchAll(/\p{L}+/gu)) {
    const action = actions.find(([, pattern]) => pattern.test(match[0].replaceAll('ё', 'е')))
    if (action) verbs.push({intent:action[0], start:match.index, end:match.index + match[0].length})
  }
  if (verbs[0]?.start !== 0) throw Error(prompt)
  const intent = verbs[0].intent
  if (verbs.some(verb => verb.intent !== intent)) throw Error('Назовите одно действие за раз: еду, списание, покупку или приготовление.')
  body = verbs.map(({end}, i) => {
    const next = verbs[i + 1]
    let clause = body.slice(end, next?.start).replace(/^[, :]+/u, '')
    if (next) clause = clause.replace(/(?:^| )(?:я|мы|затем|потом) $/u, ' ').replace(/(?:^| )(?:а|и) $/u, '').replace(/[,;. ]+$/u, '')
    if (!clause) throw Error('Уточните действие и название продукта.')
    return clause
  }).join(', ')
  if (intent === 'prepare') return {intent, slot, ...preparation(body)}
  const parts = body.split(/\s*(?:;|(?<!\d),|,(?!\d))\s*(?:(?:и|а) )?| (?:и|а) /u)
  if (parts.length > 100) throw Error('Разделите заметку на части до 100 позиций.')
  return {intent, slot, items:parts.map(itemDraft), text:body}
}
