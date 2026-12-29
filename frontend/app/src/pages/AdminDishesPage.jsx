import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { AdminShell } from '../components/AdminShell.jsx'
import { dishForm, dishPayload, emptyIngredient, filterDishes, macros, stages } from '../lib/adminDishes.js'
import { thumbnail } from '../lib/dishThumbnail.js'
import '../styles/adminDishes.css'

const path = '/admin/dishes'

function RecipeForm({recipe, options, save, cancel, busy}) {
  const [form, setForm] = useState(() => dishForm(recipe))
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  function change(name, value) {
    setForm(previous => ({...previous, [name]:value}))
  }
  function field(name) {
    return {value:form[name], onChange:e => change(name, e.target.value)}
  }
  function ingredient(index, patch) {
    change('ingredients', form.ingredients.map((item, i) => i === index ? {...item, ...patch} : item))
  }
  async function upload(e) {
    const file = e.target.files[0]
    e.target.value = ''
    if (!file) return
    setLoading(true)
    setError('')
    try { change('photo', await thumbnail(file)) }
    catch (err) { setError(err.message) }
    finally { setLoading(false) }
  }
  function submit(e) {
    e.preventDefault()
    setError('')
    try { save(dishPayload(form)) }
    catch (err) { setError(err.message) }
  }
  return <form onSubmit={submit}>
    <fieldset disabled={busy || loading}>
      <legend>{recipe ? 'Редактирование' : 'Новое блюдо'}</legend>
      <label>Название<input required maxLength={120} {...field('name')} /></label>
      <div className="dish-admin-pair">
        <label>Категория<input required maxLength={32} {...field('category')} /></label>
        <label>Сложность<input required maxLength={30} {...field('difficulty')} /></label>
        <label>Порций<input type="number" required min="1" max="1000" {...field('base_portions')} /></label>
        <label>Выход, г<input type="number" min="1" max="1000000" {...field('yield_g')} /></label>
        <label>Время, мин<input type="number" required min="1" max="10080" {...field('minutes')} /></label>
        <small>{form.yield_g > 0 && form.base_portions > 0 ?
          'На порцию: ' + (form.yield_g / form.base_portions).toLocaleString('ru-RU',{maximumFractionDigits:1}) + ' г'
          : 'Выход нужен перед проверкой'}</small>
      </div>
      <h3>Состав на всё блюдо</h3>
      {form.ingredients.map((item, i) => <div className="dish-admin-item" key={i}>
        <input aria-label={'Ингредиент ' + (i+1)} required maxLength={120} placeholder="Продукт"
          value={item.name} onChange={e => ingredient(i,{name:e.target.value})} />
        <input aria-label={'Количество ' + (i+1)} type="number" required step="0.0001" min="0.0001"
          max="1000000000" value={item.amount} onChange={e => ingredient(i,{amount:e.target.value})} />
        <select aria-label={'Единица ' + (i+1)} value={item.unit} onChange={e => ingredient(i,{unit:e.target.value})}>
          {['г','мл','шт','кг','л'].map(unit => <option key={unit}>{unit}</option>)}
        </select>
        <button type="button" aria-label={'Удалить ингредиент ' + (i+1)} disabled={form.ingredients.length === 1}
          onClick={() => change('ingredients',form.ingredients.filter((_,j) => j !== i))}>×</button>
      </div>)}
      <button type="button" disabled={form.ingredients.length >= 150}
        onClick={() => change('ingredients',[...form.ingredients, emptyIngredient()])}>Добавить ингредиент</button>
      <label>Приготовление, шаг на строку
        <textarea required rows={5} maxLength={4000} {...field('steps')} /></label>
      <h3>Фото блюда</h3>
      {form.photo && <><img src={form.photo} alt="Миниатюра блюда" />
        <button type="button" onClick={() => change('photo',null)}>Убрать фото</button></>}
      <label>Своё фото: JPEG, PNG или WebP до 8 МБ
        <input type="file" accept="image/jpeg,image/png,image/webp" onChange={upload} /></label>
      <small>{loading ? 'Готовим миниатюру…' : 'Сохраним JPEG до 480 пикселей без метаданных.'}</small>
      <h3>КБЖУ на порцию</h3>
      <label className="dish-admin-check">
        <input type="checkbox" checked={!!form.per_portion} onChange={e =>
          change('per_portion',e.target.checked ? {kcal:'',protein:'',fat:'',carbs:''} : null)} />
        Указать вручную вместо расчёта по составу
      </label>
      {form.per_portion && <div className="dish-admin-pair">
        {Object.entries(macros).map(([k,label]) => <label key={k}>{label}
          <input type="number" min="0" max={k === 'kcal' ? 100000 : 10000} step="any" required
            value={form.per_portion[k]} onChange={e =>
              change('per_portion',{...form.per_portion,[k]:e.target.value})} /></label>)}
      </div>}
      <label>{form.per_portion ? 'Источник КБЖУ' : 'Примечание к расчёту по USDA FoodData Central'}
        <input required={!!form.per_portion} maxLength={300} {...field('nutrition_source')} /></label>
      <h3>Дополнительные аллергены</h3>
      <small>Метки из справочника сохраняются автоматически. Проверьте итог после сохранения.</small>
      <div className="dish-admin-pair">{options.map(tag => <label className="dish-admin-check" key={tag}>
        <input type="checkbox" checked={form.allergens.includes(tag)} onChange={e =>
          change('allergens',e.target.checked ? [...form.allergens,tag] : form.allergens.filter(t => t !== tag))} />
        {tag}</label>)}</div>
      {error && <p role="alert">{error}</p>}
      <button className="dish-admin-primary" type="submit">Сохранить черновик</button>
      <button type="button" onClick={cancel}>Отменить редактирование</button>
    </fieldset>
  </form>
}

function Preview({row}) {
  const {recipe:r, nutrition:n} = row
  const p = n.per_portion
  return <article>
    <h2>{r.name}</h2>
    <small>{r.category} · {r.minutes} мин · {r.difficulty}</small>
    {r.photo && <img src={r.photo} alt={r.name} />}
    <strong>Порций: {r.base_portions} · {r.yield_g ? 'Выход: ' + r.yield_g + ' г' : 'Выход не указан'}</strong>
    <ul>{r.ingredients.map(i => <li key={i.name}>{i.name}: {i.amount} {i.unit}</li>)}</ul>
    <ol>{r.steps.map((step,i) => <li key={i}>{step}</li>)}</ol>
    <h3>На порцию</h3>
    {p ? <span>{p.kcal} ккал · Б {p.protein} г · Ж {p.fat} г · У {p.carbs} г</span>
      : <span>Нет данных для расчёта КБЖУ</span>}
    <small>Источник: {n.attribution}</small>
    {n.assumptions.map((note,i) => <small key={i}>{note}</small>)}
    <strong>Аллергены: {n.allergens.join(', ') || 'нет отметок'}</strong>
    {!!n.missing.length && <p>Нет данных в справочнике: {n.missing.join(', ')}.</p>}
    <small>{n.warning}</small>
  </article>
}

function DishList({data, open, create, busy}) {
  const [query, setQuery] = useState('')
  const [stage, setStage] = useState('')
  const [limit, setLimit] = useState(20)
  const rows = filterDishes(data.items, query, stage)
  return <fieldset disabled={busy}>
    <legend>Общие рецепты</legend>
    <button className="dish-admin-primary" onClick={create}>Новое блюдо</button>
    <label>Название или категория<input type="search" value={query}
      onChange={e => {setQuery(e.target.value); setLimit(20)}} /></label>
    <label>Этап<select value={stage} onChange={e => {setStage(e.target.value); setLimit(20)}}>
      <option value="">Все этапы</option>
      {Object.entries(stages).map(([key,name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <small role="status">Найдено: {rows.length}</small>
    {rows.slice(0,limit).map(r => <button className="dish-admin-entry" key={r.id} onClick={() => open(r.id)}>
      <strong>{r.name}</strong>
      <small>{r.category} · {stages[r.stage]} · версия {r.version}</small></button>)}
    {rows.length > limit && <button onClick={() => setLimit(limit+20)}>Показать ещё</button>}
  </fieldset>
}

export default function AdminDishesPage() {
  const [data, setData] = useState(null)
  const [row, setRow] = useState(null)
  const [editing, setEditing] = useState(false)
  const [history, setHistory] = useState(null)
  const [archived, setArchived] = useState(null)
  const [checked, setChecked] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const panel = useRef(null)

  useLayoutEffect(() => {
    if (error) {
      panel.current?.querySelector('[role="alert"]')?.scrollIntoView({block:'center'})
      return
    }
    panel.current?.focus({preventScroll:true})
    window.scrollTo(0, 0)
  }, [row, editing, history, error])

  useEffect(() => {
    let live = true
    request(path).then(result => {if (live) setData(result)})
      .catch(err => {if (live) setError(err.message)})
    return () => {live = false}
  }, [])

  async function run(task) {
    if (busy) return
    setBusy(true)
    setError('')
    try { await task() }
    catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  function show(next) {
    setRow(next)
    setEditing(false)
    setHistory(null)
    setArchived(null)
    setChecked(false)
    setError('')
  }
  function save(recipe) {
    run(async () => show(await (row ?
      request(path+'/'+row.id,{method:'PUT',body:{recipe, revision:row.revision}}) :
      request(path,{method:'POST',body:recipe}))))
  }
  function move(action) {
    run(async () => show(await request(path+'/'+row.id+'/'+action,
      {method:'POST', body:{revision:row.revision}})))
  }
  function back() {
    show(null)
    run(async () => setData(await request(path)))
  }
  return <AdminShell title="Каталог блюд">
    <section className="dish-admin" ref={panel} tabIndex={-1} aria-busy={busy}
      aria-label={editing ? 'Редактирование блюда' : history ? 'История публикаций' : row?.recipe.name || 'Список блюд'}>
      {!data && !error && <p role="status">Загрузка каталога…</p>}
      {data && !row && !editing && <DishList data={data} busy={busy}
        open={id => run(async () => show(await request(path+'/'+id)))}
        create={() => {setError(''); setEditing(true)}} />}
      {editing && <RecipeForm recipe={row?.recipe} options={data.allergen_options} save={save}
        busy={busy} cancel={() => show(row)} />}
      {row && !editing && <fieldset disabled={busy}>
        <button onClick={back}>К каталогу</button>
        {history ? <>
          <h3>История публикаций</h3>
          {history.map(h => <button key={h.version} onClick={() => run(async () =>
            setArchived(await request(path+'/'+row.id+'/history/'+h.version)))}>
            Версия {h.version} · {h.name} · {new Date(h.updated_at).toLocaleDateString('ru-RU')}
          </button>)}
          {archived && <><strong>Версия {archived.version} · только чтение</strong><Preview row={archived} /></>}
          <button onClick={() => show(row)}>К текущей версии</button>
        </> : <>
          <strong>{stages[row.stage]} · версия {row.version}</strong>
          {row.stage !== 'published' && <small>{row.published ?
            'Семьям доступна версия ' + row.published : 'Семьи пока не видят это блюдо'}</small>}
          <Preview row={row} />
          {row.stage === 'review' ? <>
            <label className="dish-admin-check"><input type="checkbox" checked={checked}
              onChange={e => setChecked(e.target.checked)} />
              Состав, фото, выход, КБЖУ и аллергены проверены. Новая версия станет доступна всем семьям.
            </label>
            <button className="dish-admin-primary" disabled={!checked} onClick={() => move('publish')}>
              Опубликовать версию {row.version}</button>
            <button onClick={() => move('return')}>Вернуть в черновик</button>
          </> : <>
            {row.stage === 'draft' && <button className="dish-admin-primary" onClick={() => move('review')}>
              Отправить на проверку</button>}
            <button onClick={() => {setError(''); setEditing(true)}}>
              {row.stage === 'draft' ? 'Изменить черновик' : 'Создать новую версию'}</button>
          </>}
          {row.published > 0 && <button onClick={() => run(async () =>
            setHistory(await request(path+'/'+row.id+'/history')))}>История публикаций</button>}
        </>}
      </fieldset>}
      {busy && <p role="status">Обновляем данные…</p>}
      {error && <p role="alert">{error}</p>}
      {!data && error && <button onClick={back} disabled={busy}>Повторить</button>}
    </section>
  </AdminShell>
}
