import { formatNumber } from './pantry.js'

const RATIO_PRESETS = [
  { key: '25', label: '25%', ratio: 0.25 },
  { key: '50', label: '50%', ratio: 0.5 },
  { key: '75', label: '75%', ratio: 0.75 },
  { key: 'all', label: 'Всё', ratio: 1 },
]

function percentLabel(portion, available) {
  if (available <= 0) {
    return '0%'
  }

  const percent = (portion / available) * 100

  if (Math.abs(percent - 100) < 0.05) {
    return '100%'
  }

  if (Math.abs(percent - Math.round(percent)) < 0.05) {
    return `${Math.round(percent)}%`
  }

  return `${percent.toFixed(1)}%`
}

export function defaultPresetPortion(available, unit) {
  const presets = presetsFor(available, unit)
  const portion = presets[0]?.portion ?? 0
  return portion > 0 ? formatNumber(portion) : ''
}

export function presetsFor(available, unit) {
  if (unit !== 'шт' || available < 1) {
    return RATIO_PRESETS.map((preset) => ({
      ...preset,
      portion: shareOf(available, preset.ratio),
    }))
  }

  const first = {
    key: '1',
    label: percentLabel(1, available),
    portion: 1,
  }

  // Как у остальных единиц — четыре варианта; минимум — 1 шт, дальше 50%, 75% и «Всё».
  const rest = RATIO_PRESETS.slice(1).map((preset) => ({
    ...preset,
    portion: shareOf(available, preset.ratio),
  }))

  return [first, ...rest]
}

function shareOf(available, ratio) {
  // «Всё» — это ровно остаток, без округления дробной части.
  if (ratio === 1) {
    return available
  }

  const value = available * ratio

  if (Number.isInteger(available) && value >= 1) {
    return Math.round(value)
  }

  return Number(value.toFixed(2)) || value
}
