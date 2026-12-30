import { useEffect, useRef, useState } from 'react'
import { AdminShell } from '../components/AdminShell.jsx'
import { AdminReceiptSource, LocalPicker } from '../components/AdminReceiptSource.jsx'
import { DownloadIcon, PlusIcon, TrashIcon } from '../components/icons.jsx'
import { blindTask, compareLabels, emptyItem, inspectLabels, joinItems, labelUnits, newLabels,
  readLabels, receiptSource, verifiedLabels } from '../lib/receiptLabels.js'
import '../styles/adminReceipts.css'

function download(value, filename) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([JSON.stringify(value,null,2)], {type:'application/json'}))
  link.download = filename
  try { link.click() } finally { setTimeout(() => URL.revokeObjectURL(link.href), 30000) }
}

function Field({label, value, change, limit = 32, placeholder, decimal = false}) {
  return <label className="field">
    <span>{label}</span>
    <input className="field__input" value={value} placeholder={placeholder} maxLength={limit}
      inputMode={decimal ? 'decimal' : 'text'} autoCapitalize="off" autoComplete="off" spellCheck={false}
      onChange={event => change(event.target.value)} />
  </label>
}

function Item({index, row, error, patch, join, remove}) {
  return <fieldset className="labels-item">
    <legend>Позиция {index+1}</legend>
    <Field label="Полное название" value={row.name} limit={512} change={name => patch({name})} />
    <div className="labels-fields">
      <Field label="Количество" value={row.quantity} decimal change={quantity => patch({quantity})} />
      <label className="field">Единица
        <select className="field__input" value={row.unit} onChange={event => patch({unit:event.target.value})}>
          <option value="">Выбрать</option>
          {labelUnits.map(unit => <option key={unit}>{unit}</option>)}
        </select>
      </label>
      <Field label="Сумма, ₽" value={row.price} decimal change={price => patch({price})} />
    </div>
    <details open={row.rate ? true : undefined}>
      <summary>Проверить цену за единицу</summary>
      <Field label="Цена за единицу после скидки, ₽" value={row.rate} decimal change={rate => patch({rate})} />
      <small>Необязательно. Сравним произведение с суммой строки, округлив до копейки.</small>
    </details>
    {error && <small className="labels-error">{error}</small>}
    <div className="labels-bar">
      {index > 0 && <button type="button" className="btn btn--link" onClick={join}>Объединить с предыдущей</button>}
      <button type="button" className="btn btn--link labels-delete" onClick={remove}
        aria-label={'Удалить позицию ' + (index+1)}><TrashIcon />Удалить</button>
    </div>
  </fieldset>
}

function Differences({first, second, result}) {
  if (result.agrees) return <p className="labels-ok">Обе версии совпали: товары, повторы и итог.</p>
  return <div className="labels-error">
    <strong>Есть расхождения. Сверьте обе версии с оригиналом.</strong>
    {!result.totalsMatch && <p>Итог второй версии: {second.total} ₽.</p>}
    {[[first,result.mine,'Здесь'],[second,result.theirs,'Во второй версии']].map(([doc,indices,title]) =>
      indices.length > 0 && <div key={title}>
        <strong>{title} без пары:</strong>
        <ul>{indices.map(index => {
          const row = doc.items[index]
          return <li key={index}>№ {index+1}: {row.name} · {row.quantity} {row.unit} · {row.price} ₽</li>
        })}</ul>
      </div>)}
  </div>
}

export default function AdminReceiptsPage() {
  const [doc,setDoc] = useState(newLabels)
  const [source,setSource] = useState(null)
  const [other,setOther] = useState(null)
  const [confirmed,setConfirmed] = useState(false)
  const [anonymous,setAnonymous] = useState(false)
  const [dirty,setDirty] = useState(false)
  const [busy,setBusy] = useState(false)
  const [message,setMessage] = useState('')
  const [error,setError] = useState('')
  const [undo,setUndo] = useState(null)
  const [showProblems,setShowProblems] = useState(false)
  const rows = useRef(null)
  const check = inspectLabels(doc)
  const comparison = other && compareLabels(doc,other)

  useEffect(() => {
    if (!dirty) return
    const warn = event => { event.preventDefault(); event.returnValue = true }
    window.addEventListener('beforeunload',warn)
    return () => window.removeEventListener('beforeunload',warn)
  },[dirty])

  function resetChecks() {
    setConfirmed(false)
    setOther(null)
    setMessage('')
    setError('')
  }
  function edit(fields, reversible = false) {
    resetChecks()
    setUndo(reversible ? doc.items : null)
    setDoc({...doc,...fields})
    if ('text' in fields || 'id' in fields || 'reviewer' in fields || fields.items) setAnonymous(false)
    setDirty(true)
  }
  function checkPaste(event) {
    const {maxLength, value, selectionEnd, selectionStart} = event.target
    if (!maxLength || maxLength < 0) return
    const pasted = event.clipboardData.getData('text').replace(/\r\n?/gu,'\n')
    if (pasted.includes('\0') || value.length + pasted.length - (selectionEnd - selectionStart) > maxLength) {
      event.preventDefault()
      setError('Вставка отменена. Проверьте текст и ограничение поля: до ' + maxLength + ' знаков.')
    }
  }
  function replace(next) {
    if ((dirty || source) && !window.confirm('Закрыть оригинал и заменить текущую разметку? Несохранённые изменения пропадут.')) return
    resetChecks()
    setSource(null)
    setDoc(next)
    setDirty(false)
    setAnonymous(false)
    setShowProblems(false)
    setUndo(null)
  }
  async function open(file, mode) {
    setBusy(true)
    setError('')
    setMessage('')
    if (mode === 'compare') resetChecks()
    try {
      if (mode === 'source') {
        const local = await receiptSource(file)
        resetChecks()
        setSource(local)
        return
      }
      if (file.size > 4 * 1024 * 1024) throw Error('Допустим JSON до 4 МиБ.')
      const next = readLabels(await file.text(),mode === 'compare')
      if (mode === 'compare') {
        compareLabels(doc,next)
        setOther(next)
      } else replace(next)
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  function exportFile(kind) {
    if (!anonymous) return
    setError('')
    try {
      const data = kind === 'task' ? blindTask(doc) : kind === 'gold'
        ? verifiedLabels(doc,other,confirmed && Boolean(source)) : doc
      download(data, 'receipt-' + kind + (kind === 'gold' ? '' : '-v1') + '.json')
      if (kind === 'draft') setDirty(false)
      setMessage('Проверьте загруженный файл. Храните его вне проекта и синхронизируемых папок.')
    } catch (err) { setError(err.message) }
  }
  function join(index) {
    try { edit({items:joinItems(doc.items,index)},true) }
    catch (err) { setError(err.message) }
  }
  function add() {
    edit({items:[...doc.items,emptyItem()]})
    requestAnimationFrame(() => rows.current?.lastElementChild?.querySelector('input')?.focus())
  }

  return <AdminShell title="Разметка чеков">
    <fieldset className="labels-work" disabled={busy} aria-label="Локальная разметка" translate="no" onPaste={checkPaste}>
      <div className="labels-bar">
        <strong className="labels-status">{dirty ? 'Есть несохранённые изменения' : 'Локальная работа'}</strong>
        <LocalPicker accept=".json,application/json" onFile={file => open(file,'draft')}>Открыть JSON</LocalPicker>
        <button type="button" className="btn btn--ghost" onClick={() => replace(newLabels())}>Новый чек</button>
      </div>
      <p>Вносите товары вручную по оригиналу, без подсказок распознавания. Перед выходом скачайте черновик: автосохранения нет.</p>
      {error && <p role="alert" className="labels-alert">{error}</p>}
      {message && <p role="status" className="labels-ok">{message}</p>}
      <div className="labels-columns">
        <AdminReceiptSource source={source} open={file => open(file,'source')}
          invalid={() => { setSource(null); resetChecks(); setError('Не удалось показать изображение. Проверьте оригинал.') }}
          close={() => { setSource(null); resetChecks() }} />
        <div className="labels-right">
          <section className="labels-panel">
            <h2>Данные чека</h2>
            <div className="labels-pair">
              <Field label="Код чека" value={doc.id} limit={64} change={id => edit({id})} />
              <Field label="Код разметчика" value={doc.reviewer} placeholder="Например, R01" limit={64}
                change={reviewer => edit({reviewer})} />
            </div>
            <label className="field">Обезличенный текст OCR
              <textarea className="field__input field__textarea" spellCheck={false} autoComplete="off"
                value={doc.text} maxLength={32000} onChange={event => edit({text:event.target.value})}
                placeholder="Вставьте весь текст, сохранив переносы и служебные строки" />
            </label>
            <small>Заранее замените реквизиты и личные данные нейтральными метками. Не исправляйте ошибки OCR по оригиналу.</small>
          </section>
          <section className="labels-panel">
            <div className="labels-bar">
              <h2>Товары · {doc.items.length}</h2>
              {undo && <button type="button" className="btn btn--link" onClick={() => edit({items:undo})}>Отменить изменение</button>}
            </div>
            <small>Повторные покупки оставляйте отдельными. Укажите стоимость всей позиции после скидок. Объединяйте только части одной строки.</small>
            <div className="labels-rows" ref={rows}>
              {doc.items.map((row,index) => <Item key={index} index={index} row={row}
                error={showProblems || row.price ? check.rows[index].error : ''}
                patch={patch => edit({items:doc.items.map((item,i) => index === i ? {...item,...patch} : item)})}
                join={() => join(index)} remove={() => edit({items:doc.items.filter((_,i) => i !== index)},true)} />)}
            </div>
            <button type="button" className="btn btn--ghost" onClick={add} disabled={doc.items.length >= 500}>
              <PlusIcon />Добавить товар
            </button>
            <div className="labels-pair">
              <Field label="Итого на чеке, ₽" value={doc.total} decimal change={total => edit({total})} />
              <div className="labels-sum">Сумма строк<strong>{check.sum === null ? 'Нет всех цен' : check.sum + ' ₽'}</strong></div>
            </div>
            {check.balanced && <p className="labels-ok">Сумма строк совпадает с итогом.</p>}
            {showProblems && check.problems.length > 0 && <ul className="labels-error" role="alert">
              {check.problems.map(problem => <li key={problem}>{problem}</li>)}
            </ul>}
            <button type="button" className="btn btn--ghost" onClick={() => setShowProblems(true)}>Проверить разметку</button>
            {showProblems && check.ready && <p role="status">Поля заполнены. Можно сравнить со второй версией.</p>}
          </section>
          <section className="labels-panel">
            <h2>Сохранение и сверка</h2>
            <label className="labels-tick"><input type="checkbox" checked={anonymous}
              onChange={event => setAnonymous(event.target.checked)} />
              В тексте, названиях и кодах нет личных данных и реквизитов.</label>
            <div className="labels-bar">
              <button type="button" className="btn btn--primary" disabled={!anonymous} onClick={() => exportFile('draft')}>
                <DownloadIcon />Черновик JSON
              </button>
              <button type="button" className="btn btn--ghost" disabled={!anonymous} onClick={() => exportFile('task')}>
                Задание без ответов
              </button>
            </div>
            <small>Передайте второму разметчику оригинал и задание, а не свой черновик. Сравните его готовый черновик со своим. Любая правка сбросит сверку.</small>
            <LocalPicker accept=".json,application/json" disabled={!check.ready}
              onFile={file => open(file,'compare')}>Сравнить со вторым JSON</LocalPicker>
            {comparison && <Differences first={doc} second={other} result={comparison} />}
            {comparison?.agrees && <>
              {!source && <small>Откройте оригинал и повторите сравнение перед подтверждением.</small>}
              <label className="labels-tick"><input type="checkbox" disabled={!source} checked={confirmed}
                onChange={event => setConfirmed(event.target.checked)} />
                Два человека независимо сверили с оригиналом все позиции и итог. Неясных значений нет.</label>
            </>}
            <button type="button" className="btn btn--primary" disabled={!anonymous || !confirmed || !source || !comparison?.agrees}
              onClick={() => exportFile('gold')}><DownloadIcon />Эталон для оценщика</button>
          </section>
        </div>
      </div>
    </fieldset>
  </AdminShell>
}
