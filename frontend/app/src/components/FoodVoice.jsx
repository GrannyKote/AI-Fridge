import { useEffect, useRef, useState } from 'react'
import { pantryApi, request } from '../api/client.js'
import { MealMembers, useMealRoster } from '../lib/mealMembers.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { parseFoodVoice } from '../lib/foodVoice.js'
import { replayMessage } from '../lib/receiptReview.js'
import { foodSources } from '../lib/foodEntry.js'
import { readyVoiceDraft } from '../lib/readyVoiceDraft.js'
import { slots } from '../lib/servings.js'
import { voiceNotice, voiceSupported, startVoice } from '../lib/voiceInput.js'
import { CameraIcon, MicIcon } from './icons.jsx'
import { ReadyForm } from './Leftovers.jsx'
import { ScanPanel } from './ScanPanel.jsx'
import { FoodReview } from './FoodReview.jsx'
import { VoiceClip } from './VoiceClip.jsx'
import { clipWarning } from '../lib/voiceClip.js'
import '../styles/meals.css'
import '../styles/foodVoice.css'

const examples = [
  'Сегодня на завтрак съел порцию каши, два яйца и выпил 200 мл молока',
  'Купил литр молока и десять яиц',
  'Приготовил кашу 600 г, порция 200 г',
  'Выбросил 100 г сыра',
]

async function purchaseOptions(groupId) {
  const [products,places,units,categories] = await Promise.all([pantryApi.products(groupId),
    pantryApi.places(),pantryApi.units(),pantryApi.categories()])
  return {products,places,units,categories}
}

async function loadDraft(text,groupId,day) {
  const parsed = parseFoodVoice(text)
  if (parsed.intent === 'prepare') return {...parsed,initial:readyVoiceDraft(parsed.text)}
  if (parsed.intent === 'buy') return {...parsed,options:await purchaseOptions(groupId)}
  const [products,meals] = await Promise.all([pantryApi.products(groupId),request('/groups/'+groupId+'/meals/leftovers')])
  const sources = foodSources(products,meals)
  if (!sources.length) throw Error('Пока нечего списать. Сначала добавьте продукты или готовое блюдо.')
  return {...parsed,day,sources}
}

function FoodJournal({groupId,day,people,onToast}) {
  const [entries,setEntries] = useState([])
  const [revision,reload] = useState(0)
  const [failed,setFailed] = useState(false)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState('')
  const [confirm,setConfirm] = useState('')
  const path = '/groups/'+groupId+'/food-log'
  const refresh = ()=>reload(n=>n+1)
  usePurchaseChanged(refresh)
  useEffect(()=>{
    const controller = new AbortController()
    const {signal} = controller
    request(path+'?day='+day,{signal}).then(rows=>{
      if (!signal.aborted) { setEntries(rows); setFailed(false) }
    }).catch(()=>{ if (!signal.aborted) setFailed(true) })
    window.addEventListener('focus',refresh)
    return ()=>{ controller.abort(); window.removeEventListener('focus',refresh) }
  },[path,day,revision])
  async function undo(id) {
    if (busy || confirm!==id) return
    setBusy(id)
    setError('')
    try {
      await request(path+'/'+id+'/undo',{method:'POST'})
      notifyPurchaseChanged()
      onToast('Запись отменена. Остатки восстановлены.')
    } catch(err) { setError(err.message); refresh() }
    finally { setBusy(''); setConfirm('') }
  }
  if (failed) return <p role="alert">Не удалось обновить журнал. <button className="btn" onClick={refresh}>Повторить</button></p>
  if (!entries.length && !error) return null
  return <div className="food-note__journal">
    <h3>Быстрые записи за сегодня</h3>
    <small>Блюда из этих записей уже учтены в календаре.</small>
    {[...slots,'Выбросили'].map(slot=>{
      const rows = entries.filter(e=>(e.action==='discard' ? 'Выбросили' : e.slot)===slot)
      if (!rows.length) return null
      return <div key={slot}>
        <h4>{slot}</h4>
        {rows.map(e=><div key={e.operation_id} className="food-note__actions">
          <div>{e.member_id && <strong>{people.find(p=>p.id===e.member_id)?.name || 'Участник'}: </strong>}
            {e.items.map(i=>i.name+' · '+String(i.amount).replace('.',',')+' '+i.unit+(i.grams ? ' ('+i.grams+' г)' : '')).join(', ')}</div>
          {e.can_undo && (confirm===e.operation_id ? <div className="food-note__actions">
            <p>Отменить всю запись и вернуть продукты и порции в запасы?</p>
            <button className="btn btn--primary" disabled={!!busy} onClick={()=>undo(e.operation_id)}>
              {busy ? 'Отмена…' : 'Вернуть в запасы'}</button>
            <button className="btn btn--ghost" disabled={!!busy} onClick={()=>setConfirm('')}>Оставить запись</button>
          </div> : <button className="btn btn--ghost" disabled={!!busy} onClick={()=>setConfirm(e.operation_id)}>
            Отменить запись</button>)}
        </div>)}
      </div>
    })}
    {error && <p role="alert">{error}</p>}
  </div>
}

export function FoodVoice({groupId,day,userId,onToast}) {
  const members = useMealRoster(groupId,userId)
  const [open,setOpen] = useState(false)
  const [text,setText] = useState('')
  const [error,setError] = useState('')
  const [draft,setDraft] = useState(null)
  const [listening,setListening] = useState(false)
  const [recording,setRecording] = useState(false)
  const [busy,setBusy] = useState(false)
  const cancel = useRef(null)
  const input = useRef(null)
  const heading = useRef(null)
  const panel = useRef(null)
  const returnFocus = useRef(false)
  useEffect(()=>()=>cancel.current?.(),[])
  useEffect(()=>{
    if (draft) heading.current?.focus({preventScroll:true})
    else if (open) input.current?.focus({preventScroll:true})
    else if (returnFocus.current) panel.current?.focus({preventScroll:true})
    if (open || returnFocus.current) panel.current?.scrollIntoView({block:'start'})
    returnFocus.current = false
  },[draft,open])
  function listen() {
    if (listening) { cancel.current?.(); return }
    setError('')
    setListening(true)
    cancel.current=startVoice({onText:setText,onError:setError,onEnd:()=>setListening(false)})
  }
  async function analyze() {
    setBusy(true)
    setError('')
    try { setDraft(await loadDraft(text,groupId,day)) }
    catch(err) { setError(err.message) }
    finally { setBusy(false) }
  }
  async function openReceipt() {
    setBusy(true)
    setError('')
    try {
      const options = await purchaseOptions(groupId)
      setDraft({intent:'receipt',options})
      setOpen(true)
    } catch(err) { setError(err.message) }
    finally { setBusy(false) }
  }
  function close() {
    cancel.current?.()
    returnFocus.current = true
    setOpen(false)
    setDraft(null)
    setText('')
    setError('')
  }
  function done(message) {
    close()
    notifyPurchaseChanged()
    onToast(message)
  }
  return <MealMembers.Provider value={members}>
    <section ref={panel} tabIndex={-1} className="today-block food-note" aria-label="Быстрая запись">
      {!open ? <div className="food-note__actions">
        <div><h2>Быстрая запись</h2><p>Что съели, купили, приготовили или выбросили?</p></div>
        <button type="button" className="btn btn--primary" disabled={busy} onClick={()=>{setError('');setOpen(true)}}>
          <MicIcon />Голосом или текстом</button>
        <button type="button" className="btn btn--ghost" disabled={busy} onClick={openReceipt}>
          <CameraIcon />{busy ? 'Открываем…' : 'Фото чека или PDF'}</button>
        {error && <p role="alert">{error}</p>}
      </div> : !draft ? <>
        <label className="food-note__input">Что произошло сегодня?
          <textarea rows={3} maxLength={1500} ref={input} placeholder={examples[0]} value={text}
            disabled={busy || listening || recording} onChange={e=>{setText(e.target.value); setError('')}} />
        </label>
        <details>
          <summary>Примеры фраз</summary>
          {examples.map(example=><button key={example} type="button" disabled={busy || listening || recording}
            onClick={()=>{setError(''); setText(example); input.current.focus()}}>{example}</button>)}
        </details>
        {error && <p role="alert">{error}</p>}
        <VoiceClip key={groupId} groupId={groupId} disabled={busy || listening} lock={setRecording}
          onText={phrase=>{
            const next = [text.trim(),phrase].filter(Boolean).join(' ')
            setText(next)
            setError(clipWarning(next))
            requestAnimationFrame(()=>input.current?.focus())
          }} />
        <small>{voiceSupported() ? voiceNotice : 'Диктовка браузера недоступна. Можно ввести фразу вручную.'}</small>
        {listening && <p role="status">Слушаю… Назовите одно действие.</p>}
        <div className="food-note__actions">
          {voiceSupported() && <button type="button" className="btn btn--ghost" onClick={listen} disabled={busy || recording}>
            <MicIcon />{listening ? 'Прервать запись' : 'Продиктовать'}</button>}
          <button type="button" className="btn btn--primary" disabled={!text.trim() || listening || busy || recording || text.length>1500} onClick={analyze}>
            {busy ? 'Проверяем…' : 'Разобрать фразу'}</button>
          <button type="button" className="btn btn--ghost" onClick={close} disabled={busy}>Отмена</button>
        </div>
        {text.length>1500 && <p role="alert">Сократите фразу до 1500 знаков.</p>}
      </> : <>
        {draft.intent==='receipt' ? <h2 ref={heading} tabIndex={-1}>Товары из чека</h2> :
          <p ref={heading} tabIndex={-1}>Ваша фраза: «{text}»</p>}
        {draft.intent==='receipt' ? <>
          <ScanPanel pantry receiptOnly groupId={groupId} {...draft.options}
            onBusy={setBusy} onImported={({replayed})=>done(replayed ? replayMessage : 'Товары из чека добавлены в кладовую.')} />
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={close}>Закрыть</button>
        </> : draft.intent==='buy' ? <>
          <h3>Покупка в кладовую</h3>
          <p>План закупки не изменится. Для сверки с планом используйте «Покупки».</p>
          <ScanPanel pantry groupId={groupId} {...draft.options} initialItems={draft.items}
            onBusy={setBusy} onImported={({replayed})=>done(replayed ? replayMessage : 'Покупки добавлены в кладовую.')} />
          <button type="button" className="btn btn--ghost" disabled={busy} onClick={()=>setDraft(null)}>Изменить фразу</button>
        </> : draft.intent==='prepare' ? <div className="meals ready">
          <ReadyForm groupId={groupId} initial={draft.initial} onDone={done} onClose={()=>setDraft(null)} />
        </div> : <FoodReview groupId={groupId} draft={draft} onDone={done} onBack={()=>setDraft(null)} />}
      </>}
      <FoodJournal groupId={groupId} day={day} people={members.people} onToast={onToast}/>
    </section>
  </MealMembers.Provider>
}
