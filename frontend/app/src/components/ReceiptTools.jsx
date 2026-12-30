import { useEffect, useRef, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { correction, fragment, previousReceipt } from '../lib/receiptReview.js'
import { startVoice, voiceNotice, voiceSupported } from '../lib/voiceInput.js'

export function DuplicateNotice({groupId,selected}) {
  const [history,setHistory] = useState(null)
  useEffect(()=>{
    let active = true
    pantryApi.history(groupId).then(rows=>{ if (active) setHistory(rows) })
      .catch(()=>{ if (active) setHistory(false) })
    return ()=>{active=false}
  },[groupId])
  if (history === null) return <small role="status">Сравниваем с недавними чеками…</small>
  if (!history) return <small role="status">Не удалось проверить повторы в истории.</small>
  const match = previousReceipt(selected,history)
  return match ? <p role="alert" className="receipt-quality__hint">Похожий чек уже добавлен {new Date(match.created_at).toLocaleString('ru-RU')}.
    Совпали товары, количества и цены. Продолжайте, только если это другая покупка.</p> : null
}

export function ReceiptSource({file,boxes}) {
  const [open,setOpen] = useState(false)
  const [full,setFull] = useState(false)
  const [zoom,setZoom] = useState(false)
  const canvas = useRef(null)
  const [failed,setFailed] = useState(false)
  const crop = fragment(boxes)
  useEffect(()=>{
    if (!open) return
    const url = URL.createObjectURL(file)
    const image = new Image()
    image.onload = ()=>{
      const {top,left,width,height} = (!full && fragment(boxes)) || {top:0,left:0,width:1,height:1}
      const w = image.naturalWidth, h = image.naturalHeight
      const scale = Math.min(1,1800/Math.max(width*w,height*h))
      const target = canvas.current
      target.width = Math.max(1,Math.round(width*w*scale))
      target.height = Math.max(1,Math.round(height*h*scale))
      target.getContext('2d').drawImage(image,left*w,top*h,width*w,height*h,0,0,target.width,target.height)
    }
    image.onerror = ()=>setFailed(true)
    image.src = url
    return ()=>{ image.onload = image.onerror = null; URL.revokeObjectURL(url) }
  },[file,boxes,open,full])
  return <details onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>{crop ? 'Сверить фрагмент чека' : 'Сверить с фото чека'}</summary>
    {open && <><div style={{overflow:'auto',maxHeight:'45vh'}}>
      <canvas ref={canvas} style={{width:zoom?'220%':'100%',maxWidth:'none'}} aria-label="Оригинал чека"/>
    </div>
    {failed && <p role="alert">Не удалось открыть фото.</p>}
    <button type="button" className="btn btn--ghost" onClick={()=>setZoom(!zoom)}>{zoom?'Уменьшить':'Увеличить'}</button>
    {crop && <button type="button" className="btn btn--ghost" onClick={()=>setFull(!full)}>{full?'К строке':'Весь чек'}</button>}</>}
  </details>
}

export function ReceiptDictation({apply}) {
  const [text,setText] = useState('')
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const stop = useRef(null)
  useEffect(()=>()=>stop.current?.(),[])
  const values = correction(text)
  function listen() {
    setBusy(true); setText(''); setError('')
    stop.current = startVoice({onText:setText,onError:setError,onEnd:()=>setBusy(false)})
  }
  return <details onToggle={e=>{if (!e.currentTarget.open) stop.current?.()}}>
    <summary>Исправить голосом или текстом</summary>
    <small>{voiceNotice}</small>
    <label className="field">Например: «два литра молока», «название рис» или «цена 90»
      <input className="field__input" value={text} maxLength={512} disabled={busy} onChange={e=>setText(e.target.value)}/>
    </label>
    {voiceSupported() && <button className="btn btn--ghost" type="button" onClick={busy?()=>stop.current?.():listen}>
      {busy?'Остановить':'Начать запись'}</button>}
    {error && <p role="alert">{error}</p>}
    {text && !values && <small>Не удалось разобрать одну правку. Уточните фразу.</small>}
    {values && <button className="btn btn--ghost" type="button" onClick={()=>{apply(values);setText('')}}>
      Применить: {values.price ? 'цена ' + values.price + ' ₽' : [values.name,values.quantity,values.unit].filter(Boolean).join(' ')}
    </button>}
  </details>
}
