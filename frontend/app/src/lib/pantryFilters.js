export const clearFilters = {query:'', category:'all', place:'all'}

export function filteredProducts(products, {query, category, place}) {
  const term = query.trim().toLowerCase()
  return products.filter(p => (category === 'all' || p.category_id === category) &&
    (place === 'all' || p.storage_place_id === place) &&
    (!term || [p.name, p.brand].some(value => value?.toLowerCase().includes(term))))
}
