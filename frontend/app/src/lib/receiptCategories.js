// Match the whole receipt name, not substrings, raw receipt text or product IDs.
// A category label must exist verbatim in the current selector, never create one.
const rules = [
  [/^(?:молоко(?: (?:ультра)?паст(?:еризованное)?)?|мол (?:ультра)?паст)(?: \d{1,2}(?:,\d{1,2})?%)?$/, ['Молочные']],
  [/^мол \d{1,2}(?:,\d{1,2})?%$/, ['Молочные']],
  [/^(?:кефир|кеф|творог|твор|сметана|смет|ряженка|йогурт|сливки)(?: \d{1,2}(?:,\d{1,2})?%)?$/, ['Молочные']],
  [/^(?:сыр(?: твердый|российский|творожный|плавленый)?|масло сливочное|сливочное масло)(?: \d{1,2}(?:,\d{1,2})?%)?$/, ['Молочные']],
  [/^(?:яйца|яйцо)(?: куриные| куриное| перепелиные)?(?: [сcд][0123ов])?$/, ['Яйца']],
  [/^(?:хлеб(?: белый| черный| пшеничный| ржаной| бородинский)?|батон(?: нарезной)?|булочка|багет|лаваш)$/, ['Хлеб и выпечка']],
  [/^рис(?: басмати| длиннозерный| круглозерный| пропаренный)?$/, ['Крупы и макароны']],
  [/^(?:гречка|греч|крупа гречневая|гречневая крупа|пшено|овсяные хлопья|макароны|спагетти|вермишель)$/, ['Крупы и макароны']],
  [/^(?:курица|филе куриное|куриное филе|филе курицы|филе индейки|грудка куриная|индейка|свинина|говядина|лосось|семга|треска|минтай|горбуша)$/, ['Мясо и рыба']],
  [/^(?:кетчуп|майонез|горчица|соус соевый|соевый соус|перец черный молотый|корица)$/, ['Соусы и специи']],
  [/^(?:картофель|картоф|огурцы|огурец|огур|помидоры|томаты|морковь|лук репчатый|свекла|капуста)$/, ['Овощи', 'Овощи и фрукты', 'Фрукты и овощи']],
  [/^(?:бананы?|яблоки|яблоко|груши|апельсины|мандарины|лимоны?)$/, ['Фрукты', 'Овощи и фрукты', 'Фрукты и овощи']],
  [/^(?:вода питьевая|вода минеральная|чай(?: черный| зеленый)?|кофе(?: молотый| растворимый)?)$/, ['Напитки']],
]

function receiptName(name) {
  return name.normalize('NFC').toLowerCase().replace(/ё/g, 'е').trim().replace(/\s+/g, ' ')
    .replace(/(\d)\.(\d)/g, '$1,$2').replace(/(\d) %/g, '$1%')
    .replace(/([а-я])\.(?= |$)/g, '$1')
    .replace(/ \d+(?:,\d+)? ?(?:кг|г|гр|мл|л|шт)$/, '')
}

export function productCategories(value) {
  const name = receiptName(value)
  return rules.filter(([pattern]) => pattern.test(name)).flatMap(([, names]) => names)
}

function result(category = '', categorySource = '', categoryHint = '', categoryAmbiguous = false) {
  return { category, categorySource, categoryHint, categorySuggested: categorySource === 'receipt', categoryAmbiguous }
}

function choose(ambiguous = false) {
  return result('', '', ambiguous
    ? 'Категория неоднозначна. Выберите её вручную.'
    : 'Выберите категорию вручную.', ambiguous)
}

export function receiptCategory(item, { categories, known, row, same, ambiguous, pantry }) {
  const receipt = item.captureMode === 'receipt' && !item.manual && !item.barcode
  const options = Array.isArray(categories) ? categories : []
  const available = labels => options.filter(option => labels.includes(option?.name))
  // Preserve the existing non-receipt path and callers without category metadata.
  function prior(label, source, hint) {
    if (receipt && categories !== undefined && available([label]).length !== 1) return choose(true)
    return result(label, source, receipt ? hint : '')
  }

  if (item.categorySource === 'manual' && !item.category) return result('', 'manual')
  if (item.category && (item.manual || item.categorySource === 'manual')) return prior(item.category, 'manual', '')
  // An existing checkout target keeps its own category. Pantry rows are editable.
  if (!pantry && row?.category) return prior(row.category, 'plan', 'Категория из списка покупок.')
  if (known?.category) return prior(known.category, 'memory', 'Категория из сохранённой поправки.')
  if (row?.category) return prior(row.category, 'plan', 'Категория из списка покупок.')
  const family = new Set(same.map(product => product.category).filter(Boolean))
  if (receipt && (ambiguous || family.size > 1 || (same.length && same.every(p => p.needs_review))))
    return choose(true)
  if (family.size === 1) return prior([...family][0], 'family', 'Категория как в кладовой.')
  if (!receipt || !item.name?.trim()) return result()
  // No guessing over a saved correction with a deliberately empty category.
  if (known) return choose()

  const name = receiptName(item.name)
  const labels = productCategories(item.name)
  const matching = available(labels)
  if (matching.length !== 1)
    return choose(matching.length > 1 || /[+/;]| (?:и|с) |, |^(?:масло|паста|перец|мол)$/u.test(name))
  const category = matching[0].name
  return result(category, 'receipt', 'По названию предложена категория «' + category + '». Проверьте её.')
}
