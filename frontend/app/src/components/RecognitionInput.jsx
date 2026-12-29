import { useEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { validatePhoto } from '../lib/importReview.js'
import { startVoice, voiceNotice, voiceSupported } from '../lib/voiceInput.js'
import { voiceProducts } from '../lib/voiceProducts.js'
import { FormAlert } from './FormAlert.jsx'

const methods = {
  receipt:['Фото чека', 'Рис 0,3 кг 42,00\nМолоко 900 мл 89,90'],
  qr:['QR чека', 't=…&s=…&fn=…&i=…&fp=…&n=1'],
  barcode:['Штрихкод', '4601234567893'],
  product:['Фото продуктов', 'Молоко 900 мл'],
  expiry:['Срок с упаковки', 'Годен до 20.12.2027'],
  voice:['Голос или текст', 'Два литра молока и полкило риса'],
}

export function RecognitionInput({groupId, initialMode, onResult, hasReceipt, attachedReceipt}) {
  const [mode,setMode] = useState(attachedReceipt ? 'product' : initialMode)
  const [text,setText] = useState('')
  const [file,setFile] = useState(null)
  const [busy,setBusy] = useState(false)
  const [speaking,setSpeaking] = useState(false)
  const [error,setError] = useState('')
  const stop = useRef(null)
  const active = useRef(false)
  useEffect(() => {
    active.current = true
    return () => {
      active.current = false
      stop.current?.()
    }
  }, [])

  function changeMode(next) {
    stop.current?.()
    setMode(next)
    setFile(null)
    setText('')
    setError('')
  }
  function record() {
    setError('')
    setSpeaking(true)
    stop.current = startVoice({
      onText:words => setText(current => current ? current + '\n' + words : words),
      onError:setError, onEnd:() => setSpeaking(false),
    })
  }
  async function parse() {
    if (busy || speaking || (!text.trim() && !file)) return
    setBusy(true)
    setError('')
    try {
      let result
      if (mode === 'voice') {
        const items = voiceProducts(text)
        if (!items.length) throw new Error('Назовите продукт и количество.')
        result = {mode, items, warning:'Сверьте названия, количество и единицы.'}
      } else {
        const form = new FormData()
        if (file) {
          validatePhoto(file)
          form.append('file',file)
        } else form.append('text',text.trim())
        result = await request('/groups/' + groupId + '/recognition/' + mode, {method:'POST',form})
      }
      if (!active.current) return
      onResult(result)
      if (mode === 'qr') setMode('receipt')
      setFile(null)
      setText('')
    } catch (err) {
      setError(err.message)
    } finally { setBusy(false) }
  }
  return <fieldset disabled={busy} className="scan__input">
    <legend>Получить данные</legend>
    <div className="scan__modes">
      {Object.entries(methods).map(([id,[label]]) => (
        <button key={id} type="button" className="btn btn--ghost" aria-pressed={mode === id}
          disabled={(hasReceipt && id === 'qr') || (attachedReceipt && id === 'receipt')}
          onClick={() => { if (mode !== id) changeMode(id) }}>{label}</button>
      ))}
    </div>
    {attachedReceipt && <small>Чек уже привязан. Для другого чека завершите текущую проверку или вернитесь к списку без импорта.</small>}
    {mode === 'voice' ? <>
      <small>{voiceSupported() ? voiceNotice : 'Здесь нет распознавания речи. Введите товары текстом.'}</small>
      {voiceSupported() && <button type="button" className="btn btn--ghost"
        onClick={speaking ? () => stop.current?.() : record}>
        {speaking ? 'Идёт запись · отменить' : 'Продиктовать товары'}
      </button>}
      <small>Разделите продукты союзом «и», запятой или новой строкой.</small>
    </> : <>
      {mode === 'qr' && <small>Из QR получим только сумму и дату. Для позиций пригодится фото чека или ввод вручную.</small>}
      {mode === 'product' && <small>Сфотографируйте читаемые названия на этикетках. Продукты без надписей по виду не определяются.</small>}
      {mode === 'barcode' && <small>EAN-8, EAN-13 или UPC-A. Для незнакомого кода укажите товар самостоятельно.</small>}
      {mode === 'expiry' && <small>Нужна пометка «Годен до» или EXP. Дату изготовления не используем.</small>}
      <label className="field">
        <span>Снять или выбрать фото</span>
        <input key={mode + Boolean(file)} type="file" accept="image/jpeg,image/png,image/webp"
          onChange={e => {
            const next = e.target.files?.[0]
            if (!next) return
            try { validatePhoto(next); setFile(next); setError('') }
            catch (err) { setError(err.message); setFile(null); e.target.value = '' }
          }} />
      </label>
      <small>JPEG, PNG или WebP до 8 МиБ. На сервер отправится только выбранное фото или текст после нажатия «Разобрать». Закройте личные данные.</small>
      {file && <button type="button" className="btn btn--ghost" onClick={() => setFile(null)}>
        Убрать фото · {file.name}
      </button>}
    </>}
    {!file && <label className="field">
      <span>{mode === 'voice' ? 'Товары и количество' : 'Или введите текст'}</span>
      <textarea rows={3} className="field__input" value={text} maxLength={32000}
        disabled={speaking} placeholder={methods[mode][1]} onChange={e => setText(e.target.value)} />
    </label>}
    <FormAlert>{error}</FormAlert>
    <button type="button" className="btn btn--ghost" onClick={parse} disabled={speaking || (!file && !text.trim())}>
      {busy ? 'Проверяем…' : mode === 'voice' ? 'Разобрать заметку' : file ? 'Разобрать фото' : 'Разобрать текст'}
    </button>
  </fieldset>
}
