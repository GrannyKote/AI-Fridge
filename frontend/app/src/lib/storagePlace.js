import { productCategories } from './receiptCategories.js'

const categories = new Map([
  ['Молочные','Холодильник'], ['Молочные продукты','Холодильник'],
  ['Яйца','Холодильник'], ['Мясо и рыба','Холодильник'],
  ['Хлеб и выпечка','Шкаф'], ['Крупы и макароны','Бакалея'],
  ['Соусы и специи','Специи'], ['Замороженные продукты','Морозилка'],
])

export function storageRule(name,category) {
  const text = name.trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ')
  if (/^(замороженн[а-я]* |мороженое(?: |$)|фарш говяжий$|куриное филе$)/.test(text)) return 'Морозилка'
  if (/^(молоко сухое|сухое молоко|мука|сахар|овсянка|гречневая крупа)( |$)/.test(text)) return 'Бакалея'
  if (/^(молоко|кефир|творог|сметана|йогурт|ряженка|сливки|сыр|колбаса|сосиски|рыба|фарш|огурец|огурцы|морковь|зелень|капуста|майонез)( |$)/.test(text)) return 'Холодильник'
  if (/^бананы?$/.test(text)) return 'Корзина для фруктов'
  return categories.get(productCategories(name)[0]) || categories.get(category)
}

export function placeIdOf(places,name,category,prior) {
  const wanted = storageRule(name,category)
  const place = places.find(p=>p.name===wanted)
  if (place) return String(place.id)
  if (wanted === 'Корзина для фруктов' || wanted === 'Бакалея')
    return String(places.find(p=>p.name==='Шкаф')?.id ?? '')
  if (wanted) return ''
  return String(places.find(p=>String(p.id)===String(prior))?.id ?? '')
}

export function storageLabel(name,place) {
  if (!place) return 'Выберите место'
  if (place === 'Шкаф' && storageRule(name) === 'Корзина для фруктов')
    return 'Шкаф · корзина для фруктов при комнатной температуре'
  return place
}

export function storageGroups(rows,places) {
  const groups = new Map()
  for (const row of rows) {
    if (row.checked === false) continue
    const name = row.replacement?.name || row.name
    const place = row.storage_place || places.find(p=>String(p.id)===String(row.placeId))?.name
    const label = place ? storageLabel(name,place) : 'Уточните место в кладовой'
    if (!groups.has(label)) groups.set(label,new Set())
    groups.get(label).add(name)
  }
  return Array.from(groups,([place,names])=>({place,items:[...names].join(', ')}))
}

export const storageEvent = 'ai-fridge:storage-summary'
export function announceStorage(rows,places=[]) {
  window.dispatchEvent(new CustomEvent(storageEvent,{detail:storageGroups(rows,places)}))
}
