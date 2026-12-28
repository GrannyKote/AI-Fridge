export function replenishments(reviews, today) {
  const seen = new Set()
  return reviews.flatMap(r => {
    const key = r.name.trim().toLowerCase().replace(/\s+/g,' ') + ':' + r.unit
    if (seen.has(key)) return []
    seen.add(key)
    if (!(r.threshold > 0)) return []
    const uncertain = r.changed || r.state !== 'confirmed' || !Number.isFinite(r.amount) ||
      (r.amount > 0 && (!r.best_before || r.best_before < today))
    return [{...r, missing:uncertain ? null : Math.max(0,Number((r.threshold-r.amount).toFixed(9)))}]
  })
}
