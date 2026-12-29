export const stages = {draft:'Черновик', review:'На проверке', published:'Опубликовано'}
export const macros = {kcal:'Ккал', protein:'Белки, г', fat:'Жиры, г', carbs:'Углеводы, г'}

export function emptyIngredient() {
  return {name:'', amount:'', unit:'г'}
}

export function dishForm(recipe) {
  if (!recipe) return {
    name:'', category:'Обед', minutes:30, difficulty:'Легко', base_portions:2,
    yield_g:'', ingredients:[emptyIngredient()], steps:'', allergens:[],
    per_portion:null, nutrition_source:'', photo:null,
  }
  return {...recipe, yield_g:recipe.yield_g ?? '', steps:recipe.steps.join('\n'),
    ingredients:recipe.ingredients.map(i => ({...i})), allergens:[...recipe.allergens],
    per_portion:recipe.per_portion && {...recipe.per_portion}}
}

export function dishPayload(form) {
  const ingredients = form.ingredients.map(i => ({...i, name:i.name.trim(), amount:Number(i.amount)}))
  const names = ingredients.map(i => i.name.toLowerCase().replaceAll('ё','е').replace(/\s+/g,' '))
  if (new Set(names).size !== names.length) throw Error('Объедините повторяющиеся ингредиенты.')
  const steps = form.steps.split('\n').map(s => s.trim()).filter(Boolean)
  if (!steps.length || !form.name.trim() || names.includes('')) throw Error('Укажите название, состав и шаги.')
  const nutrition_source = form.nutrition_source.trim()
  if (form.per_portion && (!nutrition_source || Object.keys(macros).some(k =>
    form.per_portion[k] === '' || form.per_portion[k] == null)))
    throw Error('Для ручного ввода нужны четыре значения КБЖУ и источник.')
  return {...form, name:form.name.trim(), ingredients, steps, nutrition_source,
    minutes:Number(form.minutes), base_portions:Number(form.base_portions),
    yield_g:form.yield_g === '' ? null : Number(form.yield_g),
    per_portion:form.per_portion && Object.fromEntries(Object.keys(macros).map(k =>
      [k, Number(form.per_portion[k])]))}
}

export function filterDishes(items, query, stage) {
  const normalize = s => s.trim().toLowerCase().replaceAll('ё','е')
  const needle = normalize(query)
  return items.filter(row => (!stage || row.stage === stage) &&
    normalize(row.name + ' ' + row.category).includes(needle))
}
