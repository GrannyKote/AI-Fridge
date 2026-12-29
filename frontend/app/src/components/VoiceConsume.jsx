import { useEffect, useRef, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { toDisplayDate } from '../lib/pantry.js'
import { consumptionDraft } from '../lib/voiceConsume.js'
import { startVoice, voiceNotice, voiceSupported } from '../lib/voiceInput.js'
import '../styles/voiceConsume.css'

export function VoiceConsume({groupId, products, onConsumed, onWasted, onRefresh}) {
  const [text, setText] = useState('')
  const [draft, setDraft] = useState(null)
  const [chosen, choose] = useState(null)
  const [listening, listen] = useState(false)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const cancel = useRef(null)
  const panel = useRef(null)
  useEffect(() => () => cancel.current?.(), [])

  function change(value) {
    setText(value)
    setDraft(null)
    choose(null)
    setError('')
  }
  function check(value) {
    change(value)
    try {
      const next = consumptionDraft(value,products)
      setDraft(next)
      if (next.options.length === 1 && !next.options[0].error) choose(next.options[0])
    } catch(e) { setError(e.message) }
  }
  function record() {
    change('')
    listen(true)
    cancel.current = startVoice({onText:check, onError:setError, onEnd:()=>listen(false)})
  }
  async function confirm() {
    if (!chosen || pending) return
    setPending(true)
    try {
      const {product, amount, expected} = chosen
      const current = consumptionDraft(text,products).options.find(o=>o.product.id===product.id)
      if (!current || current.error || current.expected !== expected || current.amount !== amount ||
          current.product.best_before !== product.best_before || current.product.unit !== product.unit)
        throw Error('Партия изменилась. Проверьте команду заново.')
      if (draft.waste) {
        const updated = await pantryApi.wasteProduct(groupId,product.id,{reason:'spoiled',quantity:amount,expected})
        onWasted(updated,'spoiled')
      } else {
        const updated = await pantryApi.consumeProduct(groupId,product.id,amount,expected)
        onConsumed(updated)
      }
      change('')
      if (panel.current) panel.current.open = false
    } catch(e) {
      setDraft(null)
      choose(null)
      setError(e.message)
      onRefresh()
    } finally { setPending(false) }
  }

  return <details className="voice-use" ref={panel} onToggle={e=>{
    if (!e.currentTarget.open) cancel.current?.()
  }}>
    <summary>Списать голосом или текстом</summary>
    <div>
      <small>{voiceSupported() ? voiceNotice : 'Распознавание речи недоступно. Введите команду вручную.'}</small>
      <label>Один продукт, например «Съели 100 г риса» или «Выбросили 1 л молока»
        <input value={text} disabled={pending || listening} autoComplete="off" maxLength={512}
          onChange={e=>change(e.target.value)} /></label>
      <div className="voice-use-buttons">
        {voiceSupported() && <button className="btn" type="button" disabled={pending}
          onClick={()=>listening ? cancel.current?.() : record()}>{listening ? 'Остановить запись' : 'Продиктовать'}</button>}
        <button className="btn" type="button" disabled={pending || listening || !text.trim()}
          onClick={()=>check(text)}>Проверить команду</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {draft && <fieldset disabled={pending}>
        <legend>{draft.options.length > 1 ? 'Выберите партию' : 'Проверьте партию'}</legend>
        {draft.options.map(o=><label key={o.product.id}>
          <input type="radio" name="voice-lot" disabled={!!o.error} checked={chosen===o} onChange={()=>choose(o)} />
          {[o.product.name, o.product.brand, o.product.storage_place,
            o.expected+' '+o.product.unit, o.product.best_before ? 'до '+toDisplayDate(o.product.best_before) : 'без срока',
            '№ '+o.product.id, o.error].filter(Boolean).join(' · ')}
          {o.expired && <> <span className="card__badge card__badge--expired">Просрочено</span></>}
        </label>)}
        {chosen && <>
          <p>{draft.waste ? 'Испорчено' : 'Израсходовано'}: {chosen.amount} {chosen.product.unit}.
            Останется {Number((chosen.expected-chosen.amount).toPrecision(12))} {chosen.product.unit}.</p>
          <button className="btn btn--primary" type="button" onClick={confirm}>
            {pending ? 'Сохраняем…' : draft.waste ? 'Подтвердить порчу' : 'Подтвердить расход'}</button>
        </>}
      </fieldset>}
    </div>
  </details>
}
