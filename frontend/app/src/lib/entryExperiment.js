export const entries = {
  plan: {
    title:'Что купить для ужинов на неделю?',
    subtitle:'Выберите блюда и порции. Сверьте остатки, чтобы в список попало только то, чего не хватает.',
    example:'На два ужина нужно 500 г риса. Дома есть 200 г. В список пойдёт 300 г.',
    action:'Составить план блюд',
  },
  stock: {
    title:'Что осталось дома перед поездкой в магазин?',
    subtitle:'Проверьте запасы и сроки годности. Если количество неизвестно, его можно уточнить позже.',
    example:'В пачке осталось 30% от 500 г. Укажите долю, и в кладовой будет 150 г.',
    action:'Начать с кладовой',
  },
}

export function entryVariant(search) {
  const key = new URLSearchParams(search).get('variant')
  return Object.hasOwn(entries,key) ? key : null
}

export function trackEntry(variant, event) {
  if (!Object.hasOwn(entries,variant) || !['view','start','registered'].includes(event)) return
  try {
    const key = 'pd31:v1:' + variant + ':' + event
    if (!sessionStorage.getItem(key)) sessionStorage.setItem(key,new Date().toISOString())
  } catch { /* Запрет хранилища не мешает регистрации. */ }
}
