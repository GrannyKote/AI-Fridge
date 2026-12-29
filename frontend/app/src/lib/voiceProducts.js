const numbers = {
  один:1, одна:1, одну:1, одно:1, два:2, две:2, три:3, четыре:4, пять:5, шесть:6,
  семь:7, восемь:8, девять:9, десять:10, двенадцать:12, полтора:1.5, полторы:1.5,
  пол:0.5, половина:0.5, половину:0.5, сто:100, двести:200, триста:300, четыреста:400,
  пятьсот:500, шестьсот:600, семьсот:700, восемьсот:800, девятьсот:900,
}

const measures = {
  'кг':['кг','кило','килограмм','килограмма','килограммов'],
  'г':['г','гр','грамм','грамма','граммов'],
  'л':['л','литр','литра','литров'],
  'мл':['мл','миллилитр','миллилитра','миллилитров'],
  'шт':['шт','штука','штуки','штук','штуку'],
}
const units = Object.entries(measures).flatMap(([unit,names]) => names.map(name => [name,unit]))
const forms = new Map([
  ['молока','молоко'], ['риса','рис'], ['сахара','сахар'], ['муки','мука'], ['воды','вода'],
  ['кефира','кефир'], ['гречки','гречка'], ['масла','масло'], ['сыра','сыр'], ['хлеба','хлеб'],
  ['яиц','яйца'], ['картофеля','картофель'], ['яблок','яблоки'], ['яблока','яблоки'],
  ['моркови','морковь'], ['помидоров','помидоры'], ['огурцов','огурцы'], ['лука','лук'],
])
const amount = new RegExp('(?:^|\\s)(\\d+(?:[.,]\\d+)?|' + Object.keys(numbers).join('|') +
  ')\\s*(' + units.map(([word]) => word).join('|') + ')\\.?(?=\\s|$)', 'gu')

function parse(raw) {
  const text = raw.toLowerCase().replace(/^(?:купил[аи]?|взял[аи]?|добавь)\s+/u,'')
    .replace(/(?:^|\s)полкило(?:грамма)?(?=\s|$)/gu,' 0,5 кг')
    .replace(/(?:^|\s)поллитра(?=\s|$)/gu,' 0,5 л').trim()
  const found = Array.from(text.matchAll(amount))
  const unresolved = {raw, name:text, quantity:null, unit:null, price:null}
  if (found.length !== 1) return unresolved
  const [match, value, word] = found[0]
  const quantity = numbers[value] ?? Number(value.replace(',', '.'))
  const unit = units.find(([label]) => label === word)[1]
  const name = text.replace(match, ' ').replace(/\s+/gu, ' ').trim()
  if (!name || !(quantity > 0) || (unit === 'шт' && !Number.isInteger(quantity))) return unresolved
  return {...unresolved, name:forms.get(name) || name, quantity, unit}
}

export function voiceProducts(text) {
  const parts = text.split(/[;\n]|,(?!\d)|\s+и\s+/iu).map(s => s.trim()).filter(Boolean)
  if (parts.length > 100) throw new Error('Разделите заметку на части до 100 позиций.')
  return parts.map(parse)
}
