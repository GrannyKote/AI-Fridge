import { useRef, useState } from 'react'
import { request } from '../api/client.js'
import { useMealMembers } from '../lib/mealMembers.js'
import { slots } from '../lib/servings.js'
import { draftFoodLine, reviewFood } from '../lib/foodEntry.js'
import { packageUnits } from '../lib/packages.js'

function SourceRow({line,index,review,sources,patch,remove}) {
  const chosen = sources.find(s=>s.key === line.key)
  const units = chosen?.kind === 'meal' ? ['порц.',...(chosen.row.serving_g ? ['г','кг'] : [])] :
    chosen ? packageUnits(chosen.unit) : ['г','кг','мл','л','шт','порц.']
  const matching = sources.filter(s=>line.matches.includes(s.key))
  const others = sources.filter(s=>!line.matches.includes(s.key))
  function select(key) {
    const source = sources.find(s=>s.key === key)
    const options = source?.kind === 'meal' ? ['порц.', 'г','кг'] : packageUnits(source?.unit)
    // Never reinterpret 200 ml as 200 portions after a manual change of source.
    patch(key && !options.includes(line.unit) ? {key,unit:source.unit,amount:''} : {key})
  }
  const option = s=><option key={s.key} value={s.key}>{s.title}</option>
  return <fieldset className="food-note__row">
    <legend>{index+1}. {line.name || 'Уточните название'}</legend>
    <label>Откуда списать
      <select value={line.key} onChange={e=>select(e.target.value)}>
        <option value="">{matching.length > 1 ? 'Есть несколько совпадений' : 'Выберите из запасов'}</option>
        {matching.map(option)}
        {!!others.length && <optgroup label="Другие запасы">{others.map(option)}</optgroup>}
      </select>
    </label>
    {chosen && <small>{chosen.title}</small>}
    {review.expired && <strong className="food-note__warning">Просрочено. Отметку можно сохранить.</strong>}
    <div className="food-note__pair">
      <label>Количество
        <input inputMode="decimal" maxLength={18} value={line.amount} placeholder="Уточнить"
          onChange={e=>patch({amount:e.target.value})} />
      </label>
      <label>Единица
        <select value={line.unit} onChange={e=>patch({unit:e.target.value})}>
          {!units.includes(line.unit) && <option value={line.unit}>Уточнить</option>}
          {units.map(unit=><option key={unit}>{unit}</option>)}
        </select>
      </label>
    </div>
    <div className="food-note__actions">
      {review.error ? <span className="food-note__issue">{review.error}</span> :
        <strong>Спишется: {review.label.replace(/(\d)\.(\d)/g,'$1,$2')}</strong>}
      {remove && <button type="button" className="btn btn--ghost" aria-label={'Убрать: ' + line.name}
        onClick={remove}>Убрать</button>}
    </div>
  </fieldset>
}

export function FoodReview({groupId,draft,onBack,onDone}) {
  const {people,state,reload} = useMealMembers()
  const {sources,intent,day} = draft
  const [lines,setLines] = useState(()=>draft.items.map(i=>draftFoodLine(i,sources)))
  const [member,setMember] = useState(null)
  const [slot,setSlot] = useState(draft.slot)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [uncertain,setUncertain] = useState(false)
  const pending = useRef(false)
  const frozen = useRef(null)
  const reviews = reviewFood(lines,sources,intent,member,day)
  const invalid = !lines.length || reviews.some(r=>r.error)
  const eating = intent === 'eat'
  function patch(index,values) {
    setLines(old=>old.map((line,i)=>i===index ? {...line,...values} : line))
    setError('')
  }
  async function save() {
    if (pending.current || invalid) return
    pending.current=true
    setBusy(true)
    setError('')
    try {
      if (!crypto.randomUUID) throw Object.assign(new Error('Откройте приложение по HTTPS для сохранения.'),{status:400})
      if (!frozen.current) frozen.current = {operation_id:crypto.randomUUID(),day,slot,
        action:intent,member_id:member,items:reviews.map(r=>r.item)}
      await request('/groups/'+groupId+'/food-log',{method:'POST',body:frozen.current})
      onDone(eating ? 'Приём пищи записан. Остатки обновлены.' : 'Записали, что выбросили. Остатки обновлены.')
    } catch(err) {
      // If a response was lost, retry the exact same operation, not a newly edited batch.
      const lost = !err.status || err.status >= 500
      setUncertain(lost)
      if (!lost) frozen.current=null
      setError(lost ? 'Ответ не получен. Повторите отправку той же записи или сверьте журнал.' :
        err.message + (err.status===409 ? ' Вернитесь к фразе и разберите её заново.' : ''))
      pending.current=false
      setBusy(false)
    }
  }
  return <>
    <h3>{eating ? 'Что съели' : 'Что выбросили'} · сегодня</h3>
    <fieldset className="food-note__stack" disabled={busy || uncertain}>
      {eating && <div className="food-note__pair">
        <label>Приём пищи
          <select value={slot} onChange={e=>setSlot(e.target.value)}>
            {slots.map(s=><option key={s}>{s}</option>)}
          </select>
        </label>
        <label>Кто ел
          <select value={member ?? ''} onChange={e=>setMember(Number(e.target.value)||null)}>
            <option value="">Вся семья</option>
            {people.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </label>
      </div>}
      {eating && state==='failed' && <button className="btn btn--ghost" type="button" onClick={reload}>
        Обновить список участников</button>}
      {lines.map((line,i)=><SourceRow key={i} line={line} index={i} review={reviews[i]} sources={sources}
        patch={values=>patch(i,values)} remove={lines.length>1 ? ()=>setLines(lines.filter((_,j)=>j!==i)) : null} />)}
    </fieldset>
    <small>Проверьте все строки. Готовое блюдо уменьшит только остаток порций, не запас ингредиентов.</small>
    {error && <p role="alert">{error}</p>}
    <div className="food-note__actions">
      <button type="button" className="btn btn--primary" disabled={busy || invalid} onClick={save}>
        {busy ? 'Сохраняем…' : uncertain ? 'Повторить отправку' : (eating ? 'Съели' : 'Выбросили') + ' · ' + lines.length}
      </button>
      {!uncertain && <button type="button" className="btn btn--ghost" disabled={busy} onClick={onBack}>Изменить фразу</button>}
    </div>
  </>
}
