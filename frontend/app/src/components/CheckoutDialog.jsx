import { useEffect, useState } from 'react'
import { pantryApi, shoppingApi } from '../api/client.js'
import { defaultBestBeforeOf, expiryHint, displayProductName, editableQuantity } from '../lib/pantry.js'
import { DateInput } from './DateInput.jsx'
import { AddPurchaseDialog } from './AddPurchaseDialog.jsx'
import { FormAlert } from './FormAlert.jsx'
import { PackageFields } from './PackageFields.jsx'
import { checkoutErrors, checkoutItem, chooseTarget, needsChoice, planDifference, targetOf } from '../lib/checkout.js'
import { checkoutDraft, checkoutDraftKey, readCheckoutDraft, resumeCheckout } from '../lib/checkoutDraft.js'
import { writeDraft } from '../lib/formDraft.js'
import { useAuth } from '../auth/useAuth.js'
import { DraftChoice } from './DraftChoice.jsx'
import { ScanPanel } from './ScanPanel.jsx'
import { importReceipt } from '../lib/receiptImport.js'
import { memoryKey, rememberCorrections } from '../lib/importReview.js'
import { reviewDelivery } from '../lib/delivery.js'
import { ArrowLeftIcon, CheckIcon } from './icons.jsx'
import '../styles/dialog.css'
import '../styles/shopping.css'

import { placeIdOf, announceStorage, storageLabel } from '../lib/storagePlace.js'

function toRows(items, places) {
  return items.map((item) => ({
    id: item.id,
    name: item.name,
    category: item.category,
    unit: item.unit ?? '',
    quantity: editableQuantity(item.quantity),
    needed: Number(item.quantity),
    categoryId:item.category_id,
    baseId:item.base_product_id,
    fromMeal:!!item.meal_source,
    planCheck: item.plan_check,
    planQuantity: item.plan_quantity,
    price: '',
    expires_in:item.expires_in,
    bestBefore: '',
    unknownExpiry:Boolean(defaultBestBeforeOf(item)),
    placeId: places.length ? placeIdOf(places, item.name, item.category) : '',
    checked: true,
    errors: {},
  }))
}

export function CheckoutDialog(props) {
  const { user } = useAuth()
  const scope = checkoutDraftKey(user, props.groupId, props.purchaseId)
  return <CheckoutEditor key={scope} {...props} storageKey={scope} />
}

function CheckoutEditor({ groupId, purchaseId, items, onClose, onDone, storageKey }) {
  const { user } = useAuth()
  const [saved, setSaved] = useState(() => readCheckoutDraft(storageKey, purchaseId))
  const [dirty, setDirty] = useState(false)
  const [failed, setFailed] = useState(false)
  const [draftNotice, setDraftNotice] = useState('')
  const [categories, setCategories] = useState(null)
  const [scan, setScan] = useState(null)
  const [extraKey, setExtraKey] = useState(() => 'extra_' + crypto.getRandomValues(new Uint32Array(4)).join('_'))
  function addExtra(draft) {
    const [row] = toRows([draft], places)
    const {purchase_id, name, category, product_id, unit_id} = draft
    setDirty(true)
    setRows(current => [...current, {...row, id:Math.min(0,...current.map(r => r.id))-1, unplanned:true,
      extra:{purchase_id, name, category, product_id, unit_id}}])
    setCategories(null)
  }
  const [places, setPlaces] = useState([])
  const [rows, setRows] = useState(() => toRows(items, []))
  const hasExtras = rows.some(r => r.extra)
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)
  const [receipt, setReceipt] = useState(null)

  const [pasted, setPasted] = useState('')

  async function openScanner() {
    setPending(true)
    setFormError('')
    try {
      const [units, categories, products] = await Promise.all([
        pantryApi.units(), pantryApi.categories(), pantryApi.products(groupId).catch(() => []),
      ])
      setScan({units, categories, products})
    } catch (e) { setFormError(e.message) }
    finally { setPending(false) }
  }

  useEffect(() => {
    if (dirty && storageKey) setFailed(!writeDraft(storageKey, checkoutDraft(rows, extraKey, receipt)))
  }, [dirty, storageKey, rows, extraKey, receipt])

  function resume() {
    const restored = resumeCheckout(saved, toRows(items, places))
    setRows(restored.rows.map(row => ({
      ...row, placeId:places.length && !places.some(p => String(p.id) === row.placeId) ? '' : row.placeId,
    })))
    setExtraKey(saved.extraKey)
    setReceipt(restored.receipt)
    setDraftNotice(restored.changed
      ? 'Список или план изменился. Проверьте восстановленные строки и отметьте новые товары.'
      : 'Черновик восстановлен. Проверьте количество и сроки перед зачислением.')
    setSaved(null)
    setDirty(true)
  }

  async function loadReceipt(file) {
    if (!file || pending) return
    setPending(true)
    setFormError('')
    try {
      if (file.size > 1024 * 1024) throw new Error('Размер JSON не должен превышать 1 МБ')
      const input = JSON.parse(await file.text())
      const review = input?.source === 'delivery' ? reviewDelivery : importReceipt
      const result = review(input, toRows(items, places))
      setDirty(true)
      setReceipt({key:result.key, count:result.count, issues:result.issues})
      setRows(result.rows.map(row => ({...row, factEdited:row.checked})))
      setPasted('')
    } catch (e) {
      setFormError(e instanceof SyntaxError ? 'Не удалось прочитать JSON' : e.message)
      setRows(current => current.map(row => ({...row, checked:false})))
    } finally { setPending(false) }
  }

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape' && !categories && !pending) {
        if (scan) setScan(null)
        else onClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose, categories, pending, scan])

  useEffect(() => {
    let cancelled = false

    pantryApi
      .places()
      .then((list) => {
        if (cancelled) {
          return
        }

        setPlaces(list)
        setRows((current) =>
          current.map((row) => ({
            ...row,
            placeId: row.placeId
              ? list.some(p => String(p.id) === row.placeId) ? row.placeId : ''
              : placeIdOf(list, row.name, row.category),
          })),
        )
      })
      .catch((error) => setFormError(error.message))

    return () => {
      cancelled = true
    }
  }, [])

  function patchRow(id, patch) {
    if (Object.keys(patch).some(field => field !== 'expanded' && field !== 'options')) setDirty(true)
    setRows((current) => current.map((row) => (row.id === id ? { ...row, ...patch } : row)))
  }

  async function findReplacement(row) {
    const query = window.prompt('Что куплено вместо «' + row.name + '»? Введите название для поиска.')
    if (!query?.trim()) return
    setPending(true)
    setFormError('')
    try {
      const found = await pantryApi.searchProducts(query.trim())
      const options = found.filter(p => p.category_id === row.categoryId && p.name !== row.name &&
        (!row.baseId || p.base_product_id === row.baseId))
      if (!options.length) setFormError('Подходящей замены нет. Снимите отметку и добавьте товар отдельной строкой.')
      patchRow(row.id,{options})
    } catch (e) { setFormError(e.message) }
    finally { setPending(false) }
  }

  const selected = rows.filter(row => row.checked)
  const firstInvalid = selected.find(row => Object.keys(checkoutErrors(row)).length)

  function focusInvalid() {
    setRows(current => current.map(row => {
      const errors = checkoutErrors(row)
      const showDetails = errors.price || errors.placeId || (row.pack && errors.quantity)
      return {...row, errors, expanded:!!showDetails || row.expanded}
    }))
    document.getElementById('checkout-' + firstInvalid.id)?.focus()
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (pending || !places.length || !selected.length) return
    setFormError('')
    if (firstInvalid) {
      focusInvalid()
      return
    }
    setPending(true)
    try {
      await shoppingApi.checkout(
        groupId,
        selected.map(checkoutItem),
        receipt?.key || (selected.some(r => r.extra) ? extraKey : undefined),
      )
      if (!rememberCorrections(memoryKey(user,groupId),selected)) {
        window.alert('Закупка зачислена. Не все подсказки сохранены: проверьте, нет ли разных правок для одного названия и доступна ли память браузера.')
      }
      writeDraft(storageKey, null)
      announceStorage(selected,places)
      onDone(selected.length)
    } catch (error) {
      setFormError(error.message)
    } finally {
      setPending(false)
    }
  }

  if (categories) return <AddPurchaseDialog groupId={groupId} purchaseId={purchaseId}
    draftOnly categories={categories} onClose={() => setCategories(null)} onCreated={addExtra} />
  if (scan) return <div className="dialog dialog--page" role="dialog" aria-modal="true" aria-labelledby="scan-title">
    <div className="add">
      <header className="add__head">
        <button className="icon-btn icon-btn--round" type="button" onClick={() => setScan(null)} aria-label="Назад">
          <ArrowLeftIcon />
        </button>
        <h2 className="add__title" id="scan-title">Сверить покупки</h2>
      </header>
      <ScanPanel {...scan} groupId={groupId} purchaseId={purchaseId} places={places} rows={rows}
        attachedReceipt={receipt?.key}
        onDate={(id,bestBefore) => {
          patchRow(id,{bestBefore, unknownExpiry:false, errors:{}})
          setScan(null)
        }}
        onApply={(next,key,count) => {
          setRows(next)
          setDirty(true)
          if (key) setReceipt({key,count,issues:[]})
          setDraftNotice('Перенесено позиций: ' + count + '. Проверьте количество и сроки.')
          setScan(null)
        }} />
    </div>
  </div>
  return (
    <div className="dialog dialog--page" role="dialog" aria-modal="true" aria-labelledby="checkout-title">
      <div className="add">
        <header className="add__head">
          <button className="icon-btn icon-btn--round" type="button" disabled={pending} onClick={onClose} aria-label="Назад">
            <ArrowLeftIcon />
          </button>
          <h2 className="add__title" id="checkout-title">
            Зачислить в кладовую
          </h2>
        </header>

        {saved ? <DraftChoice saved={saved} onResume={resume} onDiscard={() => {
          setFailed(!writeDraft(storageKey, null))
          setSaved(null)
        }} /> : <form className="form add__form checkout-form" onSubmit={handleSubmit} noValidate inert={pending}>
          {failed ? <FormAlert>Не удалось сохранить черновик на устройстве</FormAlert>
            : draftNotice && <small role="status">{draftNotice}</small>}
          <button className="btn btn--ghost" type="button" disabled={pending || !places.length}
            onClick={openScanner}>Чек, фото, штрихкод или голос</button>
          {purchaseId && <button type="button" disabled={pending || !places.length} onClick={async () => {
            setPending(true)
            try { setCategories(await pantryApi.categories()) }
            catch (e) { setFormError(e.message) }
            finally { setPending(false) }
          }}>Добавить внеплановый товар</button>}
          {hasExtras && <p>Внеплановые товары попадут только в факт покупки. Для загрузки JSON удалите их.</p>}
          {!hasExtras && <details className="meals">
            <summary>{receipt ? 'Чек или доставка · перенесено: ' + receipt.count : 'Импорт JSON чека или доставки'}</summary>
            <p>Выберите подтверждённый JSON стенда или ответ продавца. Отметки и количества совпавших строк заменятся. Проверьте их перед зачислением.</p>
            <input aria-label="Подтверждённый JSON" type="file" accept=".json,application/json"
              disabled={pending || !places.length} onChange={event => {
                loadReceipt(event.target.files?.[0])
                event.target.value = ''
              }} />
            <label className="field">Или вставьте JSON
              <textarea rows={3} value={pasted} maxLength={1048576} disabled={pending}
                onChange={event => setPasted(event.target.value)} />
            </label>
            <button type="button" disabled={pending || !places.length || !pasted.trim()}
              onClick={() => loadReceipt(new Blob([pasted]))}>Сверить строки</button>
            {receipt && <>
              <p role="status">Совпало: {receipt.count}. Требуют проверки: {receipt.issues.length}.</p>
              {receipt.issues.map((issue,i) => <p key={i}>{issue}</p>)}
              <button type="button" disabled={pending} onClick={() => {
                setRows(toRows(items, places)); setReceipt(null); setFormError('')
              }}>Вернуться к списку без импорта</button>
            </>}
          </details>}
          <small>Проверьте место хранения каждого товара по упаковке. Изменить его можно в «Подробностях».</small>
          {rows.map((row) => (
            <article className={`checkout-card${row.checked ? '' : ' is-off'}`} key={row.id}
              id={`checkout-${row.id}`} tabIndex={-1}>
              <div className="checkout-card__head">
                <button
                  className={`checkout-card__check${row.checked ? ' is-on' : ''}`}
                  type="button"
                  onClick={() => patchRow(row.id, { checked: !row.checked, errors: {} })}
                  aria-pressed={row.checked}
                  aria-label={(row.checked ? 'Снять' : 'Отметить') + ' «' + displayProductName(row.name) + '»'}
                >
                  {row.checked && <CheckIcon />}
                </button>
                <h3 className="checkout-card__name">{displayProductName(row.name)}
                  {row.replacement && ' → ' + row.replacement.name}
                  {row.unplanned && ' · вне плана'}
                </h3>
              </div>
              {row.extra && <button type="button" disabled={pending}
                onClick={() => setRows(current => current.filter(r => r.id !== row.id))}>Убрать внеплановый товар</button>}
              {!row.checked ? <small>{row.extra ? 'Не будет зачислено.' : 'Не куплено. Позиция останется в списке.'}</small> : <>
                {row.planCheck && <p className="shop__plan-check">{row.planCheck}</p>}
                {needsChoice(row) && <div className="checkout-choice">
                  <p>{planDifference(row)}</p>
                  <div role="group" aria-label={'Цель покупки: ' + row.name}>
                    <button type="button" className="btn btn--ghost" aria-pressed={row.choice === 'list'}
                      onClick={() => patchRow(row.id, chooseTarget(row, 'list'))}>
                      Оставить {row.needed} {row.unit}
                    </button>
                    <button type="button" className="btn btn--ghost" aria-pressed={row.choice === 'plan'}
                      onClick={() => patchRow(row.id, chooseTarget(row, 'plan'))}>
                      {row.planQuantity ? 'Взять ' + row.planQuantity + ' ' + row.unit : 'Не покупать'}
                    </button>
                  </div>
                  {row.errors.choice && <p className="field__error">{row.errors.choice}</p>}
                </div>}
                <div className="dialog__row checkout-card__main">
                  <div className={`field${row.errors.quantity ? ' field--invalid' : ''}`}>
                    <label className="field__label" htmlFor={`qty-${row.id}`}>
                      {row.pack ? 'Всего' : 'Куплено'}
                    </label>
                    <div className="field__control">
                      <input
                        id={`qty-${row.id}`}
                        className="field__input field__input--with-suffix"
                        type="text"
                        inputMode="decimal"
                        value={row.quantity}
                        readOnly={Boolean(row.pack)}
                        onChange={event => patchRow(row.id, {
                          quantity:event.target.value, factEdited:true, errors:{...row.errors, quantity:''},
                        })}
                      />
                      <span className="field__suffix">{row.unit}</span>
                    </div>
                    {row.errors.quantity && <p className="field__error">{row.errors.quantity}</p>}
                  </div>
                  <div className={`field${row.errors.bestBefore ? ' field--invalid' : ''}`}>
                    <label className="field__label" htmlFor={`bb-${row.id}`}>Срок годности</label>
                    <div className="field__control">
                      <DateInput id={`bb-${row.id}`} value={row.unknownExpiry ? defaultBestBeforeOf(row.replacement || row) : row.bestBefore} disabled={row.unknownExpiry}
                        onChange={bestBefore => patchRow(row.id, {bestBefore, errors:{...row.errors, bestBefore:''}})} />
                    </div>
                    {row.errors.bestBefore && <p className="field__error">{row.errors.bestBefore}</p>}
                  </div>
                </div>
                <p className="storage-preview">Хранение: {storageLabel(row.replacement?.name || row.name,
                  places.find(p=>String(p.id)===row.placeId)?.name)}</p>
                <div className="checkout-card__actions">
                  <button type="button" aria-expanded={!!row.expanded}
                    onClick={() => patchRow(row.id,{expanded:!row.expanded})}>
                    {row.expanded ? 'Свернуть' : 'Подробности'}
                  </button>
                  <label><input type="checkbox" checked={!!row.unknownExpiry}
                    onChange={e => patchRow(row.id, {unknownExpiry:e.target.checked,
                      errors:{...row.errors,bestBefore:''}})} /> Не знаю срок</label>
                </div>
                {row.unknownExpiry && <small role="status">{expiryHint(row.replacement || row)}</small>}
                {row.expanded && <div className="checkout-card__details">
                  {!row.extra && !row.fromMeal && !row.replacement && <label><input type="checkbox"
                    checked={!!row.unplanned} onChange={e => patchRow(row.id,{unplanned:e.target.checked,options:[]})} />
                    Внеплановая покупка</label>}
                  {!row.unplanned && !row.replacement && <button type="button" disabled={pending}
                    onClick={() => findReplacement(row)}>Купил замену</button>}
                  {row.options?.map(p => <button type="button" key={p.id} onClick={() => {
                    if (window.confirm('Зачесть «'+p.name+'» вместо «'+row.name+'» в тех же единицах?'))
                      patchRow(row.id,{replacement:p,placeId:placeIdOf(places,p.name,p.category,p.storage_place_id),options:[],pack:null,brand:'',bestBefore:'',unknownExpiry:false,price:''})
                  }}>{p.name}</button>)}
                  {row.replacement && <p>Вместо исходного товара: {row.replacement.name}. Проверьте количество и срок.
                    <button type="button" onClick={() => patchRow(row.id,{replacement:null,placeId:placeIdOf(places,row.name,row.category),bestBefore:'',unknownExpiry:false,pack:null,brand:'',price:''})}>Отменить замену</button>
                  </p>}
                  <PackageFields needed={targetOf(row)} unit={row.unit} brand={row.brand} pack={row.pack} disabled={!row.checked}
                    onChange={(patch) => patchRow(row.id, { ...patch, factEdited:row.factEdited || 'quantity' in patch, errors: { ...row.errors, quantity: '' } })} />
                  <div className="dialog__row">
                    <div className={`field${row.errors.placeId ? ' field--invalid' : ''}`}>
                      <label className="field__label" htmlFor={`place-${row.id}`}>
                        Место хранения
                      </label>
                      <div className="field__control">
                        <select
                          id={`place-${row.id}`}
                          className="field__input field__select"
                          value={row.placeId}
                          disabled={!row.checked}
                          onChange={(event) =>
                            patchRow(row.id, {
                              placeId: event.target.value,
                              errors: { ...row.errors, placeId: '' },
                            })
                          }
                        >
                          <option value="">Выберите место</option>
                          {places.map((place) => (
                            <option key={place.id} value={place.id}>
                              {place.name}
                            </option>
                          ))}
                        </select>
                      </div>
                      {row.errors.placeId && <p className="field__error">{row.errors.placeId}</p>}
                    </div>

                    <div className={`field${row.errors.price ? ' field--invalid' : ''}`}>
                      <label className="field__label" htmlFor={`price-${row.id}`}>
                        Цена, ₽
                      </label>
                      <div className="field__control">
                        <input
                          id={`price-${row.id}`}
                          className="field__input field__input--with-suffix"
                          type="text"
                          inputMode="decimal"
                          value={row.price}
                          disabled={!row.checked}
                          onChange={(event) =>
                            patchRow(row.id, {
                              price: event.target.value,
                              errors: { ...row.errors, price: '' },
                            })
                          }
                        />
                        <span className="field__suffix">₽</span>
                      </div>
                      {row.errors.price && <p className="field__error">{row.errors.price}</p>}
                    </div>
                  </div>
                </div>}
              </>}
            </article>
          ))}
          <div className="checkout-footer">
            <FormAlert>{formError}</FormAlert>
            {firstInvalid && <button className="checkout-issue" type="button" onClick={focusInvalid}>
              {firstInvalid.name}: {Object.values(checkoutErrors(firstInvalid))[0]}
            </button>}
            <button className="btn btn--primary checkout-submit" type="submit" disabled={pending || !places.length || !selected.length}>
              {pending ? 'Подождите...' : `Зачислить в кладовую · ${selected.length} из ${rows.length}`}
            </button>
          </div>
        </form>}
      </div>
    </div>
  )
}
