import { useState } from 'react'
import { familyDay, slots } from '../lib/servings.js'
import { useMealMembers } from '../lib/mealMembers.js'

function PersonFields({person, entry, change}) {
  const { id, name } = person
  return <div className="serving-person">
    <label><input type="checkbox" name="person" value={id} checked={!!entry}
      onChange={e=>change(e.target.checked ? {user_id:id, daily:1, slot:'Любое время'} : null)} /> {name}</label>
    {entry && <div className="meals-range">
      <label>Порций в день
        <input type="number" name={'daily_' + id} min="1" max="1000" inputMode="numeric"
          aria-label={'Порций в день: ' + name} required value={entry.daily}
          onChange={e=>change({...entry,daily:e.target.value})} />
      </label>
      <label>Приём пищи
        <select name={'slot_' + id} aria-label={'Приём пищи: ' + name} value={entry.slot}
          onChange={e=>change({...entry,slot:e.target.value})}>
          {slots.map(s=><option key={s}>{s}</option>)}
        </select>
      </label>
    </div>}
  </div>
}

export function ServingFields({ row, requiredWeight = false, planned = 1, weights, onWeightsChange,
  expiry, onExpiryChange }) {
  const [localExpiry,setLocalExpiry] = useState(row?.best_before || '')
  const date = expiry ?? localExpiry
  const existing = !!row || !!onExpiryChange
  const [local, setLocal] = useState({total_g:row?.remaining_g ?? '', serving_g:row?.serving_g ?? ''})
  const { total_g:total, serving_g:size } = weights ?? local
  function changeWeight(e) {
    const next = { total_g:total, serving_g:size, [e.target.name]:e.target.value }
    if (onWeightsChange) onWeightsChange(next)
    else setLocal(next)
  }
  const [daily, setDaily] = useState(row?.daily || 1)
  const { people, state, selfId } = useMealMembers()
  const [personal,setPersonal] = useState(!!row?.allocations?.length)
  const [assigned,setAssigned] = useState(() => row?.allocations?.length ? row.allocations :
    [{user_id:selfId, daily:1, slot:'Любое время'}])
  const pace = personal ? assigned.reduce((n,p)=>n+Number(p.daily),0) : daily
  const unavailable = assigned.some(a=>!people.some(p=>p.id === a.user_id))
  const count = total && size ? Math.ceil(total / size) : null
  const today = familyDay()
  return <>
    <div className="meals-range">
      <label>{row ? 'Остаток, г' : 'Вес блюда, г'}
        <input name="total_g" type="number" inputMode="numeric" min="1" max="1000000" required={requiredWeight || !!size}
          placeholder="600" value={total} onChange={changeWeight} />
      </label>
      <label>Порция, г
        <input name="serving_g" type="number" inputMode="numeric" min="1" max="100000" required={requiredWeight || !!total}
          placeholder="200" value={size} onChange={changeWeight} />
      </label>
    </div>
    {!requiredWeight && !total && !size && (row ?
      <label>Остаток в порциях<input name="count" type="number" min="1" max="1000" required defaultValue={row.remaining ?? planned} /></label>
      : <small>Без веса используем число порций из рецепта: {planned}.</small>)}
    <div className="serving-mode" role="group" aria-label="Распределение порций">
      <input type="hidden" name="mode" value={personal ? 'people' : 'family'} />
      <button type="button" aria-pressed={!personal} onClick={()=>setPersonal(false)}>Вся семья</button>
      <button type="button" aria-pressed={personal} disabled={state !== 'loaded'}
        onClick={()=>setPersonal(true)}>По участникам</button>
    </div>
    {personal ? <fieldset className="serving-people">
      <legend>Кому запланировать порции?</legend>
      {people.map(person=><PersonFields key={person.id} person={person} entry={assigned.find(a=>a.user_id===person.id)}
        change={entry=>setAssigned(current=>[
          ...current.filter(a=>a.user_id !== person.id), ...(entry ? [entry] : []),
        ])} />)}
      {unavailable && <div role="status">{state === 'loading' ? 'Загружаем участников…' :
        state === 'failed' ? 'Не удалось проверить состав семьи.' : 'Состав семьи изменился.'}
        <input type="hidden" name="roster_incomplete" value="1" />
        {state === 'loaded' && <button type="button"
          onClick={()=>setAssigned(assigned.filter(a=>people.some(p=>p.id===a.user_id)))}>Убрать недоступных</button>}
      </div>}
      {!assigned.length && <p role="status">Выберите хотя бы одного участника.</p>}
      <small>Всего в день: {pace} порц. Остаток общий. Сначала планируем более ранние приёмы пищи.</small>
    </fieldset> : <div className="meals-range">
      <label>Порций в день
        <input name="daily" type="number" inputMode="numeric" min="1" max="1000" required
          value={daily} onChange={e => setDaily(e.target.value)} />
      </label>
      <label>Приём пищи
        <select name="slot" defaultValue={row?.slot || 'Любое время'}>
          {slots.map(slot => <option key={slot}>{slot}</option>)}
        </select>
      </label>
    </div>}
    {count > 0 && pace > 0 && <p role="status">Порций: {count} · по плану дней: {Math.ceil(count / pace)}
      {total % size > 0 && ' · последняя порция ' + total % size + ' г'}</p>}
    <label>Годно до включительно (обязательно)
      <input name="best_before" type="date" min={existing ? undefined : today} required value={date}
        onChange={e=>(onExpiryChange || setLocalExpiry)(e.target.value)} />
    </label>
    {existing && date && date < today && <p className="ready-warning expired" role="status">
      Просрочено. Блюдо не войдёт в план питания.
    </p>}
    <small>Укажите фактический срок с учётом условий хранения. Он не зависит от числа порций.</small>
  </>
}
