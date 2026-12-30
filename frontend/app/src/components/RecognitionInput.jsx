import { useEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { captureForm, isReceiptPdf, validatePhoto } from '../lib/importReview.js'
import { startVoice, voiceNotice, voiceSupported } from '../lib/voiceInput.js'
import { voiceProducts } from '../lib/voiceProducts.js'
import { FormAlert } from './FormAlert.jsx'

const methods = {
  receipt:['Фото чека или PDF', 'Рис 0,3 кг 42,00\nМолоко 900 мл 89,90'],
  qr:['QR чека', 't=…&s=…&fn=…&i=…&fp=…&n=1'],
  barcode:['Штрихкод', '4601234567893'],
  product:['Фото этикетки', 'Молоко 900 мл'],
  appearance:['Продукт по фото'],
  expiry:['Срок с упаковки', 'Годен до 20.12.2027'],
  voice:['Голос или текст', 'Два литра молока и полкило риса'],
}

function ReceiptPhoto({file,onFile,findBox,box,setBox,useBox,setUseBox}) {
  const [preview,setPreview] = useState('')
  useEffect(()=>{
    if (!file || isReceiptPdf(file)) return
    const url = URL.createObjectURL(file)
    setPreview(url)
    return ()=>URL.revokeObjectURL(url)
  },[file])
  return <>
    <p>Снимите товары с ценами или выберите один чек в PDF. QR-код не нужен. Закройте личные данные.</p>
    {isReceiptPdf(file) ? <p role="status">PDF выбран. Проверьте, что в нём один чек, не более 10 страниц.</p> : file ? <>
      {preview && <div className="scan__frame">
        <img className="scan__preview" src={preview} alt="Выбранный чек перед отправкой" />
        {box && <span className="scan__box" aria-hidden="true" style={{
          inset:box[0]*100+'% '+(1-box[1])*100+'% '+(1-box[2])*100+'% '+box[3]*100+'%',
        }} />}
      </div>}
      <small>Убедитесь, что видны все строки и нет бликов.</small>
      {findBox && !box && <>
        <button className="btn btn--ghost" type="button" onClick={findBox}>Найти область товаров</button>
        <small>Эксперимент. Для поиска отправим фото на сервер приложения. По умолчанию читаем весь чек.</small>
      </>}
      {box && <>
        <details>
          <summary>Поправить рамку</summary>
          {['Верх','Справа','Низ','Слева'].map((label,i)=><label className="scan__edge" key={label}>
            {label}
            <input type="range" min={i===1 || i===2 ? Math.ceil(box[(i+2)%4]*100)+6 : 0}
              max={i===0 || i===3 ? Math.floor(box[(i+2)%4]*100)-6 : 100}
              value={Math.round(box[i]*100)} onChange={event=>{
                setBox(box.map((v,index)=>index===i ? Number(event.target.value)/100 : v))
                setUseBox(false)
              }} />
          </label>)}
        </details>
        <label className="scan__check"><input type="checkbox" checked={useBox}
          onChange={e=>setUseBox(e.target.checked)} />Распознать только выделенное</label>
        <small>Строки за рамкой, включая «ИТОГО», не попадут в результат при обрезке.</small>
      </>}
    </> : <div className="scan__modes">
      <label className="btn btn--ghost scan__pick">Снять чек
        <input type="file" capture="environment" accept="image/jpeg,image/png,image/webp" onChange={onFile} />
      </label>
      <label className="btn btn--ghost scan__pick">Выбрать фото
        <input type="file" accept="image/jpeg,image/png,image/webp" onChange={onFile} />
      </label>
      <label className="btn btn--ghost scan__pick scan__pdf">Выбрать PDF
        <input type="file" accept="application/pdf,.pdf" onChange={onFile} />
      </label>
    </div>}
  </>
}

export function RecognitionInput({groupId, initialMode, onResult, hasReceipt, attachedReceipt, receiptOnly = false}) {
  const [mode,setMode] = useState(attachedReceipt ? 'product' : initialMode)
  const [text,setText] = useState('')
  const [file,setFile] = useState(null)
  const [busy,setBusy] = useState(false)
  const [speaking,setSpeaking] = useState(false)
  const [error,setError] = useState('')
  const [appearance,setAppearance] = useState(false)
  const [bounds,setBounds] = useState(false)
  const [box,setBox] = useState(null)
  const [useBox,setUseBox] = useState(false)
  const stop = useRef(null)
  const active = useRef(false)
  useEffect(() => {
    active.current = true
    return () => {
      active.current = false
      stop.current?.()
    }
  }, [])
  useEffect(() => {
    let current = true
    request('/groups/' + groupId + '/recognition/status').then(status => {
      if (current) setAppearance(status?.appearance === true)
      if (current) setBounds(status?.receipt_bounds === true)
    }).catch(() => { if (current) setAppearance(false) })
    return () => { current = false }
  },[groupId,receiptOnly])

  function selectFile(e) {
    const next = e.target.files?.[0]
    if (!next) return
    setBox(null)
    setUseBox(false)
    try { validatePhoto(next,mode); setFile(next); setError('') }
    catch (err) { setError(err.message); setFile(null); e.target.value = '' }
  }

  async function findBox() {
    if (busy || !file) return
    setBusy(true)
    setError('')
    try {
      const form=captureForm('bounds',file,'')
      const result=await request('/groups/'+groupId+'/recognition/bounds',{method:'POST',form})
      if (active.current) setBox(result.box)
    } catch (err) {
      setError(err.message)
    } finally { setBusy(false) }
  }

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
        const form = captureForm(mode,file,text,mode==='receipt' && file && useBox ? box : null)
        const photo = mode === 'receipt' && file && !isReceiptPdf(file)
        result = await request('/groups/' + groupId + '/recognition/' + mode + (photo?'?boxes=true':''), {method:'POST',form})
      }
      if (!active.current) return
      onResult(result, result.mode === 'receipt' && result.source === 'photo' ? file : null)
      if (mode === 'qr') setMode('receipt')
      setFile(null)
      setText('')
    } catch (err) {
      setError(err.message)
    } finally { setBusy(false) }
  }
  return <fieldset disabled={busy} className="scan__input">
    <legend>{receiptOnly ? 'Кассовый чек' : 'Получить данные'}</legend>
    {!receiptOnly && <div className="scan__modes">
      {Object.entries(methods).filter(([id]) => id !== 'appearance' || appearance).map(([id,[label]]) => (
        <button key={id} type="button" className="btn btn--ghost" aria-pressed={mode === id}
          disabled={(hasReceipt && id === 'qr') || (attachedReceipt && id === 'receipt')}
          onClick={() => { if (mode !== id) changeMode(id) }}>{label}</button>
      ))}
    </div>}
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
      {mode === 'product' && <small>Сфотографируйте читаемые названия на этикетках. Этот режим распознаёт только текст.</small>}
      {mode === 'appearance' && <small>Снимите один продукт крупным планом. Проверьте предложенное название, количество и единицу укажите сами.</small>}
      {mode === 'barcode' && <small>EAN-8, EAN-13 или UPC-A. Для незнакомого кода укажите товар самостоятельно.</small>}
      {mode === 'expiry' && <small>Нужна пометка «Годен до» или EXP. Дату изготовления не используем.</small>}
      {mode === 'receipt' ? <ReceiptPhoto file={file} onFile={selectFile} findBox={bounds ? findBox : null}
        box={box} setBox={setBox} useBox={useBox} setUseBox={setUseBox} /> : <label className="field">
        <span>Снять или выбрать фото</span>
        <input key={mode + Boolean(file)} type="file" accept="image/jpeg,image/png,image/webp"
          onChange={selectFile} />
      </label>}
      <small>{mode === 'receipt' ? 'JPEG, PNG, WebP или PDF до 8 МиБ. ' : 'JPEG, PNG или WebP до 8 МиБ. '}{mode === 'appearance'
        ? 'Фото отправится на сервер после нажатия «Разобрать фото».'
        : mode === 'receipt' ? 'Файл или текст отправится на сервер только по вашему нажатию.'
        : 'На сервер отправится только выбранное фото или текст после нажатия «Разобрать». Закройте личные данные.'}</small>
      {file && <button type="button" className="btn btn--ghost" onClick={() => setFile(null)}>
        {isReceiptPdf(file) ? 'Убрать PDF' : 'Убрать фото'} · {file.name}
      </button>}
    </>}
    {!receiptOnly && !file && mode !== 'appearance' && <label className="field">
      <span>{mode === 'voice' ? 'Товары и количество' : 'Или введите текст'}</span>
      <textarea rows={3} className="field__input" value={text} maxLength={32000}
        disabled={speaking} placeholder={methods[mode][1]} onChange={e => setText(e.target.value)} />
    </label>}
    <FormAlert>{error}</FormAlert>
    <button type="button" className={receiptOnly ? 'btn btn--primary' : 'btn btn--ghost'} onClick={parse} disabled={speaking || (!file && !text.trim())}>
      {busy ? 'Проверяем…' : receiptOnly ? 'Распознать товары' : mode === 'voice' ? 'Разобрать заметку' : isReceiptPdf(file) ? 'Разобрать PDF' : file || mode === 'appearance' ? 'Разобрать фото' : 'Разобрать текст'}
    </button>
  </fieldset>
}
