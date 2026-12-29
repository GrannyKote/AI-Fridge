// Один черновик. Не извлекаем даты, не пересчитываем объём в массу.
const numbers = new Map(Object.entries({
  один:1, одна:1, два:2, две:2, три:3, четыре:4, пять:5, шесть:6, семь:7, восемь:8, девять:9,
  десять:10, одиннадцать:11, двенадцать:12, тринадцать:13, четырнадцать:14, пятнадцать:15,
  шестнадцать:16, семнадцать:17, восемнадцать:18, девятнадцать:19,
  двадцать:20, тридцать:30, сорок:40, пятьдесят:50,
  шестьдесят:60, семьдесят:70, восемьдесят:80, девяносто:90, сто:100, двести:200,
  триста:300, четыреста:400, пятьсот:500, шестьсот:600, семьсот:700, восемьсот:800, девятьсот:900,
}))
const units = /(килограмм(?:а|ов)?|кило|кг|грамм(?:а|ов)?|гр|г)\.?$/iu
const clarify = 'Уточните общий вес и вес порции в граммах или килограммах. Например: «Каша, 600 г, порция 200 г».'

function amount(value) {
  if (/^\d+(?:[.,]\d{1,3})?$/u.test(value)) return Number(value.replace(',', '.'))
  if (/^полтор[аы]$/iu.test(value)) return 1.5
  let limit = 1000
  let sum = 0
  for (const word of value.toLowerCase().split(' ')) {
    const n = numbers.get(word)
    if (!n || n >= limit) throw new Error(clarify)
    sum += n
    limit = n >= 100 ? 100 : n >= 20 ? 10 : 0
  }
  return sum
}

function weight(text, allowGrams = false) {
  const unit = text.match(units)?.[1]
  if (!unit && !allowGrams) throw new Error(clarify)
  const kilograms = /^к/iu.test(unit ?? '')
  const value = amount(text.replace(units, '').trim())
  const grams = kilograms ? Math.round(value * 1000) : value
  if (!Number.isSafeInteger(grams) || grams < 1)
    throw new Error('Укажите положительный вес в целых граммах.')
  return {grams, kilograms}
}

export function readyVoiceDraft(raw) {
  if (!raw || raw.length > 512) throw new Error('Введите одну фразу длиной до 512 символов.')
  const text = raw.trim().replace(/[.!?]+$/u, '')
    .replace(/(\d),(\d)/gu, '$1.$2').replace(/[,;:]/gu, ' ')
    .replace(/(?:^|\s)полкило(?:грамма)?(?=\s|$)/giu, ' 0.5 кг')
    .replace(/\s+/gu, ' ').trim()
  const parts = text.split(/ (?:вес (?:одной )?порции|порция(?: по)?|на порцию|по) /iu)
  if (parts.length !== 2) throw new Error('Назовите одно блюдо, общий вес и порцию. Например: «Каша 600 г, порция 200 г».')
  const words = parts[0].split(' ')
  const start = words.findIndex(word => /\d|^полтор[аы]$/iu.test(word) || numbers.has(word.toLowerCase()))
  if (start < 0) throw new Error(clarify)
  const name = words.slice(0, start).join(' ').replace(/(?:^| )(?:общий вес|вес блюда|вес|всего)$/iu, '').trim()
  if (!/\p{L}/u.test(name) || name.length > 120) throw new Error('Укажите название блюда до 120 символов.')
  const total = weight(words.slice(start).join(' '))
  // «Порция 200» наследует только явно произнесённые граммы, но не килограммы.
  const serving = weight(parts[1], !total.kilograms)
  if (total.grams > 1000000 || serving.grams > 100000 || Math.ceil(total.grams / serving.grams) > 1000)
    throw new Error('Проверьте веса. Максимум 1 000 000 г на блюдо, 100 000 г на порцию и 1 000 порций.')
  return {name, total_g:total.grams, serving_g:serving.grams}
}
