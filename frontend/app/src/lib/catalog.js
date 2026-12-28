function key(name) {
  return name.trim().toLowerCase().replace(/\s+/g, ' ')
    .replace(/(\d)\s+%/g, '$1%').replace(/(\d)\.(?=\d+%)/g, '$1,')
}

export async function catalogSuggestions(search, bases, query, aliases) {
  const prefix = key(query)
  const normalized = prefix.replace(/([а-яёa-z])\.(?= |$)/g, '$1')
  const saved = aliases.find((item) => item.name_key === normalized)
  if (saved) {
    const base = bases.find((item) => item.id === saved.base_product_id)
    const target = saved.variant_id == null ? base : base?.variants.find((v) => v.id === saved.variant_id)
    if (target) {
      return [{ id: null, name: target.name, category: base.category,
        suggestionKey: 'family-' + saved.id, hint: 'Выбор семьи' }]
    }
  }
  return withCatalog(await search(query), bases, query)
}

// Подсказка справочника не является товаром и не получает его ID.
export function withCatalog(products, bases, query) {
  const prefix = key(query)
  const suggestions = []
  const result = products.map((product) => {
    const base = bases.find((b) => b.id === product.base_product_id)
    const variant = base?.variants.find((v) => v.id === product.variant_id)
    return { ...product, hint: variant ? base.name + ' · ' + variant.name : base?.name }
  })
  for (const base of bases) {
    for (const variant of [null, ...base.variants]) {
      const name = variant?.name ?? base.name
      if (!key(name).startsWith(prefix)) continue
      if (result.some((item) => item.category_id === base.category_id &&
        key(item.name) === key(name))) continue
      suggestions.push({
        id: null, name, category: base.category,
        suggestionKey: 'base-' + base.id + '-' + (variant?.id ?? 'any'),
        hint: variant ? base.name + ' · разновидность' : 'Без уточнения разновидности',
      })
    }
  }
  return [...result, ...suggestions].sort((a, b) =>
    Number(key(b.name) === prefix) - Number(key(a.name) === prefix)).slice(0, 16)
}
