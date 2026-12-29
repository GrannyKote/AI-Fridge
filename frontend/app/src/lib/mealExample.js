import { shiftDay } from './calendarDays.js'

export const totalGrams = 600
export const servingGrams = 200

export function newExample(today) {
  return {
    stage: 'add',
    days: Array.from({length: totalGrams / servingGrams}, (_, i) => shiftDay(today, i)),
    stock: [
      { name: 'Овсяные хлопья', available: 300, needed: 120, unit: 'г' },
      { name: 'Молоко', available: 750, needed: 480, unit: 'мл' },
    ],
    bestBefore: '',
    error: '',
    remaining: 0,
    eaten: 0,
  }
}

export function mealExample(state, action) {
  switch (action.type) {
    case 'reset':
      return newExample(state.days[0])
    case 'add':
      if (state.stage !== 'add') return state
      return { ...state, stage: 'check' }
    case 'check':
      if (state.stage !== 'check') return state
      if (state.stock.some(item => item.available < item.needed)) return state
      return { ...state, stage: 'cook' }
    case 'expiry':
      if (state.stage !== 'cook') return state
      return { ...state, bestBefore: action.date, error: '' }
    case 'cook': {
      if (state.stage !== 'cook') return state
      const date = state.bestBefore
      if (!date || shiftDay(date, 0) !== date) {
        return { ...state, error: 'Укажите срок годности готовой каши.' }
      }
      if (date < state.days.at(-1)) {
        return { ...state, error: 'Эта дата не покрывает все три завтрака. Выберите учебную дату.' }
      }
      return { ...state, stage: 'eat', remaining: totalGrams, error: '',
        stock: state.stock.map(item => ({ ...item, available: item.available - item.needed })) }
    }
    case 'eat': {
      if (state.stage !== 'eat' || action.day !== state.days[state.eaten]) return state
      const remaining = state.remaining - servingGrams
      return { ...state, remaining, eaten: state.eaten + 1, stage: remaining ? 'eat' : 'done' }
    }
    default:
      return state
  }
}
