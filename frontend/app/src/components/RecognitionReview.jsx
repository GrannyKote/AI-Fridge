import { useEffect, useRef, useState } from 'react'
import { announceStorage } from '../lib/storagePlace.js'
import { expiryHint } from '../lib/pantry.js'
import { pantryApi, request } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import {
  captureItems, forgetCorrection, importProblem, measures, memoryKey, mergeImport, pantryImport,
  proposeLine, readCorrections, rememberCorrections, searchBaseNames, suggestPlace,
} from '../lib/importReview.js'
import { receiptCheck } from '../lib/receiptCheck.js'
import { submitImport } from '../lib/receiptReview.js'
import { receiptIssues } from '../lib/receiptQuality.js'
import { editedReceiptFields, reviewClock } from '../lib/reviewTime.js'
import { ReceiptQualityHint, ReceiptQualitySummary } from './ReceiptQuality.jsx'
import { RecognitionInput } from './RecognitionInput.jsx'
import { DuplicateNotice, ReceiptDictation, ReceiptSource } from './ReceiptTools.jsx'
import { FormAlert } from './FormAlert.jsx'
import '../styles/recognition.css'

function newKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16))
  return 'receipt_' + Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('')
}

function Options({label, options, value, change, useName = false}) {
  return <label className="field">
    <span>{label}</span>
    <select className="field__input field__select" value={value} onChange={e => change(e.target.value)}>
      <option value="">Не указано</option>
      {options.map(item => <option key={item.id} value={useName ? item.name : item.id}>{item.name}</option>)}
    </select>
  </label>
}

function categoryPatch(category, categorySource = 'manual') {
  return {category, categorySource, categoryHint:'', categorySuggested:false, categoryAmbiguous:false}
}

function NameSearch({names,choose}) {
  const [query,setQuery] = useState('')
  const matches = searchBaseNames(names,query)
  const panel = useRef(null)
  return <details ref={panel}>
    <summary>Найти в словаре</summary>
    <label className="field">
      <span>Первые буквы слова</span>
      <input className="field__input" value={query} maxLength={50} autoComplete="off" placeholder="Например, фил"
        onChange={e=>setQuery(e.target.value)} />
    </label>
    {query.trim().length >= 2 && !matches.length && <small role="status">Нет совпадений. Введите название вручную.</small>}
    <div className="scan__modes">
      {matches.map(name=><button key={name} type="button" className="btn btn--ghost" onClick={()=>{
        choose(name)
        setQuery('')
        panel.current.open=false
        panel.current.querySelector('summary').focus()
      }}>{name}</button>)}
    </div>
  </details>
}

function ImportLine({line, number, issue, hints, rows, pantry, places, categories, products, patch, forget, names, bases}) {
  function match(target) {
    const row = rows.find(r => String(r.id) === target)
    patch(row ? {target, name:row.name, suggestedName:'', nameChoices:[], ...categoryPatch(row.category,'plan'), placeId:row.placeId, hint:'Из списка', distinct:false}
      : {target, distinct:false})
  }
  function correct(values) {
    const {name, category} = {...line,...values}
    const place = line.manualPlace ? {} : suggestPlace(name,category,places,products)
    const inStock = products.some(p => p.remaining > 0 && p.name.toLowerCase() === name.trim().toLowerCase())
    patch({...values, ...place, distinct:false, inStock, ...('name' in values && {suggestedName:'',nameChoices:[]})})
  }
  return <article className="scan__line" id={'receipt-line-'+(number-1)} tabIndex={-1}>
    <label className="scan__check">
      <input type="checkbox" checked={line.checked} onChange={e => patch({checked:e.target.checked})} />
      <strong>{number}. {line.name || 'Без названия'}</strong>
    </label>
    {line.raw && <small className="scan__original">Исходная строка: {line.raw}</small>}
    {line.photo && <ReceiptSource file={line.photo} boxes={line.boxes}/>}
    {line.receiptLine && !hints.length && <small>Название, количество и цена заполнены. Сверьте с чеком.</small>}
    <ReceiptQualityHint issues={hints} />
    {line.billing && <small>По чеку до скидки: {line.billing.rate.toLocaleString('ru-RU')} ₽ за единицу.
      {' '}Скидка {line.billing.percent != null ? line.billing.percent.toLocaleString('ru-RU')+'%' :
        line.billing.discount.toLocaleString('ru-RU')+' ₽'} уже учтена в сумме строки.</small>}
    {line.categoryHint && <small>{line.categoryHint}</small>}
    {line.inStock && <small>Уже есть в кладовой. При зачислении появится новая партия.</small>}
    {!line.checked && (!line.quantity || !line.unit) && <small>Отметьте, чтобы уточнить количество и единицу.</small>}
    {line.ambiguous && !line.target && <small>В списке несколько совпадений. Укажите нужную позицию.</small>}
    {line.checked && <>
      {!pantry && <label className="field">Куда перенести
        <select className="field__input field__select" value={line.target} onChange={e => match(e.target.value)}>
          <option value="">Выберите позицию</option>
          {rows.filter(r => !r.replacement).map(row =>
            <option key={row.id} value={row.id}>{row.name} · {row.needed} {row.unit} · №{row.id}</option>)}
          <option value="extra">Отдельный внеплановый товар</option>
        </select>
      </label>}
      {(pantry || line.target === 'extra' || !line.target) && <>
        <label className="field">Название
          <input className="field__input" maxLength={512} value={line.name}
            onChange={e => correct({name:e.target.value, ...(line.categorySource !== 'manual' && categoryPatch('',''))})} />
        </label>
        {line.receiptLine && <ReceiptDictation apply={values=>correct({...values,
          ...(values.name && line.categorySource !== 'manual' && categoryPatch('',''))})}/>}
        {line.nameChoices?.map(name => <button key={name} type="button" className="btn btn--ghost"
          onClick={() => correct({name,...(line.categorySource !== 'manual' && categoryPatch('',''))})}>
          Использовать «{name}»</button>)}
        {line.receiptLine && names.length > 0 && <NameSearch names={names}
          choose={name=>correct({name,...(line.categorySource !== 'manual' && categoryPatch('',''))})} />}
        <Options label="Категория" useName options={categories} value={line.category} change={category => correct(categoryPatch(category))} />
      </>}
      <div className="scan__pair">
        <label className="field">Количество
          <input className="field__input" inputMode="decimal" value={line.quantity}
            onChange={e => patch({quantity:e.target.value})} />
        </label>
        <label className="field">Единица
          <select className="field__input field__select" value={line.unit} onChange={e => patch({unit:e.target.value})}>
            <option value="">Выберите</option>
            {measures.map(unit => <option key={unit}>{unit}</option>)}
          </select>
        </label>
      </div>
      <label className="field">Цена за всю позицию, ₽
        <input className="field__input" inputMode="decimal" value={line.price} placeholder="Необязательно"
          onChange={e => patch({price:e.target.value})} />
      </label>
      <Options label="Место хранения" options={places} value={line.placeId}
        change={placeId => patch({placeId, manualPlace:true, hint:''})} />
      {line.hint && <small>{line.hint}. Можно изменить.</small>}
      <label className="field">Годен до
        <input className="field__input" type="date" disabled={!!line.unknownExpiry} value={line.bestBefore}
          onChange={e => patch({bestBefore:e.target.value})} />
      </label>
      {pantry && <label className="scan__check"><input type="checkbox" checked={!!line.unknownExpiry}
        onChange={e => patch({unknownExpiry:e.target.checked, bestBefore:''})} /> Не знаю срок</label>}
      {pantry && line.unknownExpiry && <small role="status">{expiryHint(line,bases)}</small>}
      {(line.distinct || issue.startsWith('Повтор')) &&
        <label className="scan__check"><input type="checkbox" checked={!!line.distinct}
          onChange={e => patch({distinct:e.target.checked})} /> Это отдельная партия, не дубль</label>}
      {line.memoryId && <label className="scan__check">
        <input type="checkbox" checked={line.remember} onChange={e => patch({remember:e.target.checked})} />
        {line.remembered ? 'Обновить' : 'Запомнить'} название, категорию и место на устройстве
      </label>}
      {line.remembered && <button type="button" className="btn btn--ghost" onClick={forget}>Забыть подсказку</button>}
      {issue && <p className="field__error">{issue}</p>}
    </>}
  </article>
}

function BulkChanges({places, categories, apply, pantry}) {
  const [place,setPlace] = useState('')
  const [category,setCategory] = useState('')
  const [date,setDate] = useState('')
  const [unknown,setUnknown] = useState(false)
  return <details>
    <summary>Изменить отмеченные</summary>
    <div className="scan__bulk">
      <Options label="Общее место хранения" options={places} value={place} change={setPlace} />
      <Options label={pantry ? 'Общая категория' : 'Категория внеплановых товаров'} useName
        options={categories} value={category} change={setCategory} />
      <label className="field">Общий срок
        <input type="date" className="field__input" disabled={unknown} value={date} onChange={e => setDate(e.target.value)} />
      </label>
      {pantry && <label className="scan__check"><input type="checkbox" checked={unknown}
        onChange={e => { setUnknown(e.target.checked); setDate('') }} /> Срок неизвестен</label>}
      <button type="button" className="btn btn--ghost" disabled={!place && !category && !date && !unknown}
        onClick={() => apply(line => ({
          ...(place && {placeId:place, manualPlace:true, hint:''}),
          ...(category && (pantry || line.target === 'extra') && categoryPatch(category)),
          ...((date || unknown) && {bestBefore:date, unknownExpiry:unknown}),
        }))}>Применить к отмеченным</button>
    </div>
  </details>
}

export function RecognitionReview({
  groupId, places, products, units, categories, initialMode = 'receipt', initialItems, receiptOnly = false,
  pantry = false, rows = [], purchaseId, onApply, onDate, onImported, onBusy, attachedReceipt,
}) {
  const { user } = useAuth()
  const key = memoryKey(user,groupId)
  const [lines,setLines] = useState(()=>{
    if (!initialItems) return []
    const context = {rows,products,places,categories,corrections:readCorrections(key),pantry}
    return initialItems.map(item=>proposeLine({...item,quantity:item.amount,manual:true},context))
  })
  const [receipt,setReceipt] = useState(null)
  const [papers,setPapers] = useState([])
  const [filter,setFilter] = useState(null)
  const [names,setNames] = useState([])
  const [bases,setBases] = useState([])
  useEffect(()=>{
    let active = true
    if (pantry) pantryApi.bases().then(b=>{ if (active) setBases(b) }).catch(()=>{})
    return ()=>{active=false}
  },[pantry])
  const [receiptId,setReceiptId] = useState(null)
  const [operation] = useState(newKey)
  const [warning,setWarning] = useState('')
  const [expiry,setExpiry] = useState('')
  const [destination,setDestination] = useState('')
  const [onlyImported,setOnlyImported] = useState(true)
  const [error,setError] = useState('')
  const [confirm,setConfirm] = useState(false)
  const [busy,setBusy] = useState(false)
  const heading = useRef(null)
  const clock = useRef(null)
  const [seconds,setSeconds] = useState(null)
  const timing = seconds !== null
  useEffect(() => {
    if (!timing || confirm) return
    const visibility = () => clock.current?.mark(!document.hidden)
    visibility()
    document.addEventListener('visibilitychange',visibility)
    return () => document.removeEventListener('visibilitychange',visibility)
  },[timing,confirm])
  function activity() {
    if (!confirm && !document.hidden) clock.current?.mark()
  }
  const selected = lines.filter(line => line.checked)
  const issues = lines.map(line => line.checked ? importProblem(line,lines,rows,pantry) : '')
  const hints = receiptIssues(lines)
  const needsReview = lines.map((l,i)=>Boolean(hints[i].length || issues[i] || !l.receiptLine ||
    (pantry ? !l.category : !l.target)))
  const hasErrors = issues.some(Boolean)
  const tooMany = pantry && selected.length > 100
  const checks = receiptCheck(papers,receipt,selected)

  function append(items,photo=null) {
    if (lines.length + items.length > 500) throw new Error('Допустимо до 500 строк. Разделите ввод на части.')
    const context = {rows,products,places,categories,corrections:readCorrections(key),pantry}
    const added = items.map(item => {
      const line = proposeLine(item,context)
      if (!line.receiptLine) return line
      const {name,quantity,unit,price} = line
      return {...line,photo,boxes:item.boxes,initialFields:{name,quantity,unit,price}}
    })
    setFilter(null)
    setLines(current => [...current,...added])
  }

  function capture(result,photo) {
    setError('')
    if (result.mode === 'qr') {
      setReceipt(result.receipt)
      setReceiptId(result.operation_id)
    } else if (result.mode === 'expiry') {
      setExpiry(result.best_before)
      setDestination('')
    } else {
      append(captureItems(result),photo)
      if (result.mode === 'receipt') {
        if (Array.isArray(result.base_names)) setNames(result.base_names)
        const paper = {total:result.receipt_total, prices:result.items.map(item => item.price)}
        setPapers(current => [...current,paper])
        if (!receiptId) setReceiptId(result.operation_id)
      }
    }
    setWarning(result.warning)
    heading.current?.focus()
  }

  function patch(index, values) {
    setLines(current => current.map((line,i) => i === index ? {...line,...values} : line))
    setError('')
  }
  function applyDate() {
    if (destination.startsWith('line:')) {
      patch(Number(destination.slice(5)), {bestBefore:expiry, unknownExpiry:false, checked:true})
      setExpiry('')
    } else onDate(Number(destination),expiry)
  }
  function remember() {
    if (!selected.some(line => line.remember)) return true
    return rememberCorrections(key,selected)
  }
  async function submit() {
    if (busy || !selected.length || hasErrors || tooMany) return
    setError('')
    if (pantry && !confirm) {
      if (clock.current) setSeconds(clock.current.mark(false))
      setConfirm(true)
      heading.current?.focus()
      return
    }
    try {
      if (!pantry) {
        const next = mergeImport(rows,lines,{purchaseId,units,onlyImported})
        onApply(next,receiptId,selected.length)
        return
      }
      const body = pantryImport(lines,units,receiptId || operation)
      if (papers.length) body.receipt = true
      setBusy(true)
      onBusy(true)
      const result = await submitImport(body,
        payload => request('/groups/' + groupId + '/products/import',{method:'POST',body:payload}),
        message => window.confirm(message))
      if (!result) {
        setError('Повторное зачисление отменено. Кладовая не изменилась.')
        return
      }
      if (!result.replayed && !remember()) {
        window.alert('Партии зачислены. Не все подсказки сохранены: проверьте, нет ли разных правок для одного названия и доступна ли память браузера.')
      }
      if (!result.replayed) announceStorage(selected,places)
      onImported(result)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
      onBusy?.(false)
    }
  }
  return <div className="scan" onPointerDown={activity} onKeyDown={activity} onChange={activity} onScrollCapture={activity}>
    {!confirm && !initialItems && !(receiptOnly && receiptId) && <RecognitionInput key={initialMode} groupId={groupId} initialMode={initialMode} onResult={capture}
      receiptOnly={receiptOnly}
      attachedReceipt={!!attachedReceipt} hasReceipt={!!(receiptId || attachedReceipt)} />}
    <div ref={heading} tabIndex={-1} className="scan__summary" aria-live="polite">
      {receipt && <strong>QR: {receipt.date} · сумма {receipt.total} ₽</strong>}
      {checks.map(message => <p key={message}>{message}</p>)}
      {warning && <p>{warning}</p>}
      {receiptOnly && receiptId && !confirm && <strong>Строк в черновике: {lines.length}. Выберите товары для кладовой.</strong>}
      {confirm && <strong>Проверьте партии перед зачислением</strong>}
      {confirm && timing && <p>Сверка: {seconds} с. Изменено полей чека: {editedReceiptFields(lines)}.</p>}
    </div>
    {!confirm && expiry && <div className="scan__line">
      <label className="field">Прочитан срок<input type="date" className="field__input" value={expiry}
        onChange={e => setExpiry(e.target.value)} /></label>
      <label className="field">Для какого товара
        <select className="field__input field__select" value={destination} onChange={e => setDestination(e.target.value)}>
          <option value="">Выберите товар</option>
          {lines.map((line,i) => <option key={i} value={'line:' + i}>Строка {i+1}: {line.name}</option>)}
          {!lines.length && rows.map(row => <option key={row.id} value={row.id}>{row.name} · {row.needed} {row.unit}</option>)}
          {pantry && !lines.length && <option value="0">Открыть ручную форму</option>}
        </select>
      </label>
      <button type="button" className="btn btn--ghost" disabled={!destination || !expiry}
        onClick={applyDate}>Подставить срок</button>
    </div>}
    {!confirm && <button type="button" className="btn btn--ghost" disabled={lines.length >= 500}
      onClick={() => append([{name:'',manual:true}])}>Добавить строку вручную</button>}
    {!!lines.length && !confirm && <>
      <p>Отметьте нужные товары. Сверьте строки с оригиналом: возможны пропуски и повторы.</p>
      <ReceiptQualitySummary issues={hints} />
      {papers.length > 0 && <>
        <label className="scan__check"><input type="checkbox" checked={!!filter}
          onChange={e=>setFilter(e.target.checked ? needsReview : null)}/>
          Только требующие сверки · {needsReview.filter(Boolean).length}</label>
        {filter && <small>Исправленные строки остаются видимыми до снятия фильтра. Массовые действия относятся ко всему списку.</small>}
        <button className="btn btn--ghost" type="button" onClick={()=>{
          setFilter(null)
          setLines(lines.map((l,i)=>needsReview[i] ? l : {...l,checked:true}))
        }}>Отметить заполненные без замечаний · {needsReview.filter(v=>!v).length}</button>
      </>}
      {pantry && papers.length > 0 && <label className="scan__check">
        <input type="checkbox" checked={timing} onChange={event => {
          clock.current = event.target.checked ? reviewClock() : null
          setSeconds(event.target.checked ? 0 : null)
        }} />
        Замерить время сверки с этого момента. Результат только на этом экране.
      </label>}
      <div className="scan__modes">
        <button type="button" className="btn btn--ghost" onClick={() => setLines(lines.map(l => ({...l, checked:true})))}>
          Отметить все
        </button>
        <button type="button" className="btn btn--ghost" onClick={() => setLines(lines.map(l => ({...l, checked:false})))}>
          Снять все
        </button>
      </div>
      <BulkChanges places={places} categories={categories} pantry={pantry}
        apply={values => setLines(lines.map(line => line.checked ? {...line,...values(line)} : line))} />
      {lines.map((line,index) => (!filter || filter[index] || needsReview[index]) && <ImportLine bases={bases} key={index} line={line} number={index+1} issue={issues[index]} hints={hints[index]} names={names}
        rows={rows} pantry={pantry} categories={categories} products={products} places={places}
        patch={values => patch(index,values)} forget={() => {
          if (forgetCorrection(key,line.memoryId)) patch(index,{remembered:false,remember:false})
          else setError('Не удалось удалить подсказку на этом устройстве.')
        }} />)}
      {!pantry && <label className="scan__check"><input type="checkbox" checked={onlyImported}
        onChange={e => setOnlyImported(e.target.checked)} /> Снять отметки с остальных товаров в списке</label>}
      <small>{pantry ? 'Запасы изменятся только после подтверждения.' : 'Перенос изменит черновик. Зачисление выполняется отдельно.'}
        {' '}Подсказки сохраняются после зачисления только на этом устройстве для текущей семьи и пользователя.
        Разные правки одного названия не запоминаются одновременно.</small>
    </>}
    {confirm && <>
      {papers.length > 0 && <DuplicateNotice key={groupId} groupId={groupId} selected={selected}/>}
      {selected.map((line,i) => <div key={i} className="scan__line">
        <strong>{line.name} · {line.quantity} {line.unit}</strong>
        <span>{line.category} · {places.find(p => String(p.id) === line.placeId)?.name || 'Место по умолчанию'}</span>
        <span>{line.unknownExpiry ? expiryHint(line,bases) : 'До ' + line.bestBefore}{line.price && ' · ' + line.price + ' ₽'}</span>
      </div>)}
      <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => setConfirm(false)}>Исправить</button>
    </>}
    <FormAlert>{error}</FormAlert>
    {!!lines.length && <div className="scan__footer">
      {tooMany ? <small>За один раз можно зачислить не более 100 позиций.</small> :
        hasErrors && <small>Проверьте строки: {issues.flatMap((reason,i) => reason ? [i+1] : []).join(', ')}</small>}
      <button type="button" className="btn btn--primary" disabled={!selected.length || busy || hasErrors || tooMany}
        onClick={submit}>
        {busy ? 'Зачисляем…' : !pantry ? 'Перенести в форму' : confirm ? 'Зачислить в кладовую' : 'Проверить партии'}
        {' · '}{selected.length} из {lines.length}
      </button>
    </div>}
  </div>
}
