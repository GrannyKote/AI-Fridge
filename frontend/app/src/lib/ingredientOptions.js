import { daysUntil } from './pantry.js'

const dimension = {г:'масса', кг:'масса', мл:'объём', л:'объём', шт:'шт'}
const norm = value => value.toLowerCase().replaceAll('ё','е').trim().replace(/\s+/g,' ')
const alternatives = [['рис','булгур','гречка','кускус'],['укроп','петрушка'],['кефир','натуральный йогурт']]
const riceNames = new Set(['рис','рис басмати','рис длиннозерный','длиннозерный рис','рис жасмин'])

export function ingredientOptions(item, stock, day) {
  const key = norm(item.name)
  const result = new Map()
  if (!key || !dimension[item.unit]) return []
  const contains = (text,word) => (' '+text+' ').includes(' '+word+' ')
  for (const row of stock) {
    if (!row.name || !row.best_before || row.best_before < day || !(daysUntil(row.best_before) >= 0)
        || row.needs_review || !(row.remaining > 0) || dimension[row.unit] !== dimension[item.unit]) continue
    const name = norm(row.name)
    if (!name || name === key || row.name.length > 120) continue
    const similar = (riceNames.has(key) && riceNames.has(name)) || contains(name,key) || contains(key,name)
    if (similar || alternatives.some(group => group.includes(name) && group.includes(key)))
      result.set(name,{name:row.name,similar})
  }
  return [...result.values()].sort((a,b) => Number(b.similar)-Number(a.similar)).slice(0,5)
}
