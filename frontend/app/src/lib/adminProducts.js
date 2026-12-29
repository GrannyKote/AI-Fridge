// Связь с основой без процента сама по себе не привязывает конкретный вариант.
export function aliasEdit(result, baseId, variantId) {
  const matches = result.aliases.some(a => a.base_product_id === baseId && a.variant_id === variantId)
  return { text: result.original, base_product_id: baseId, variant_id: variantId,
    operation: matches ? 'remove' : 'add' }
}
