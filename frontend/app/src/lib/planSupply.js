import { shortage } from './mealNeeds.js'

export function planSupply(group, review, today, projection) {
  const manual = shortage(group, review, today)
  if (group.total == null || group.incompatible || !manual.reason ||
      (review && (review.state !== 'confirmed' || !review.changed))) return manual
  const missing = projection?.find(row => row.name === group.key && row.unit === group.unit)?.plan_quantity
  if (!Number.isFinite(missing) || missing < 0 || missing > group.total + 1e-9) return manual
  return {automatic:true, used:Math.max(0,Number((group.total - missing).toFixed(9))), missing}
}
