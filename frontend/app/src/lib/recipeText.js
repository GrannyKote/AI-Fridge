const measure = /^(?:(.+?)\s+)?(\d+(?:[.,]\d+)?)\s*(кг|мл|шт|г|л)\.?(?:\s+(.+))?$/iu

export function recipeText(text) {
  const ingredients = [], skipped = []
  const counts = new Set()
  for (const line of text.split(/\r?\n/)) {
    const raw = line.trim().replace(/^[•*-]\s*/, '')
    if (!raw || /^ингредиенты:?$/i.test(raw)) continue
    if (/^(способ приготовления|приготовление|инструкция)\s*:?/i.test(raw)) break
    const servings = raw.match(/^(?:на\s+)?(\d+)\s+порци(?:ю|и|й|я)$/i) || raw.match(/^порци[ий]:?\s*(\d+)$/i)
    if (servings && +servings[1] > 0 && +servings[1] <= 1000) {
      counts.add(+servings[1])
      continue
    }
    const match = raw.match(measure)
    const name = (match?.[1] || match?.[4] || '').replace(/[:–—-]+$/, '').trim()
    const amount = Number(match?.[2].replace(',', '.'))
    if (!match || !name || name.length > 120 || /\d/.test(name) || (match[1] && match[4]) ||
        !(amount >= 0.000001 && amount <= 1e9) || ingredients.length >= 150) skipped.push(raw)
    else ingredients.push({name, amount, unit:match[3].toLowerCase()})
  }
  return {ingredients, skipped, base_portions:counts.size === 1 ? [...counts][0] : ''}
}
