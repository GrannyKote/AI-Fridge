import { useState } from 'react'
import { pantryApi } from '../api/client.js'
import { FormAlert } from './FormAlert.jsx'
import { ScanPanel } from './ScanPanel.jsx'

function targetKey(item) {
  return item.base_product_id + ':' + (item.variant_id ?? '')
}

export function ReceiptLine({ groupId, bases, onChange, onPick, ...props }) {
  return <>
    <details className="scan-rules">
      <summary>Одна строка чека и правила семьи</summary>
      <FamilyRule groupId={groupId} bases={bases} onChange={onChange} onPick={onPick} />
    </details>
    <ScanPanel pantry groupId={groupId} {...props} />
  </>
}

function FamilyRule({ groupId, bases, onChange, onPick }) {
  const [line, setLine] = useState('')
  const [preview, setPreview] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [selection, setSelection] = useState('')
  const [removing, setRemoving] = useState(false)

  function show(result) {
    setPreview(result)
    setRemoving(false)
    setSelection(result.candidates.length === 1 ? targetKey(result.candidates[0]) : '')
  }

  async function parse(event) {
    event.preventDefault()
    if (!line.trim() || busy) return
    setBusy(true)
    setError('')
    setPreview(null)
    try {
      show(await pantryApi.previewReceipt(groupId, line))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const amount = preview?.amount
  const saved = preview?.household_alias_id
  const choices = [...(preview?.candidates ?? [])]
  for (const base of bases) {
    for (const variant of [null, ...base.variants]) {
      const item = { base_product_id: base.id, variant_id: variant?.id ?? null,
        category: base.category, name: variant?.name ?? base.name }
      if (!preview?.candidates.some((c) => targetKey(c) === targetKey(item))) choices.push(item)
    }
  }
  const selected = choices.find((item) => targetKey(item) === selection)
  const unchanged = saved && selection === targetKey(preview.candidates[0])

  async function remember() {
    if (!selected || busy) return
    setBusy(true)
    setError('')
    try {
      const rule = await pantryApi.rememberAlias(groupId, {
        text: preview.original, base_product_id: selected.base_product_id,
        variant_id: selected.variant_id, expected_id: saved ?? null,
      })
      show({ ...preview, household_alias_id: rule.id, candidates: [selected], status: 'suggested' })
      onChange()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function forget() {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      await pantryApi.forgetAlias(groupId, saved)
      onChange()
      setPreview(null)
      show(await pantryApi.previewReceipt(groupId, line))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <form className="form add__form" onSubmit={parse}>
      <label className="field" htmlFor="receipt-line">
        <span className="field__label">Одна строка чека без цены</span>
        <input id="receipt-line" className="field__input" maxLength={512}
          placeholder="МОЛ ПРОСТОКВ ПАСТ 3.2% 930МЛ"
          value={line} disabled={busy}
          onChange={(event) => { setLine(event.target.value); setPreview(null); setError('') }} />
      </label>
      <button className="btn btn--primary" disabled={busy || !line.trim()} type="submit">
        {busy ? 'Проверяем…' : 'Разобрать строку'}
      </button>
      <FormAlert>{error}</FormAlert>
      {preview && (
        <div className="form" aria-live="polite">
          <p>{amount
            ? amount.count + ' × ' + amount.size + ' ' + amount.unit + ' = ' + amount.quantity + ' ' + amount.base_unit
            : 'Количество не определено. Укажите его вручную.'}</p>
          <p>{saved ? 'Выбор семьи: ' + preview.normalized + ' → ' + preview.candidates[0].name
            : preview.status === 'unknown'
            ? 'Совпадений нет. Выберите продукт из каталога.'
            : preview.status === 'ambiguous' ? 'Несколько совпадений. Выберите подходящее.'
            : 'Проверьте предложенное название.'}</p>
          <label className="field">
            <span className="field__label">Продукт или разновидность</span>
            <select className="field__input field__select" value={selection} disabled={busy}
              onChange={(e) => { setSelection(e.target.value); setRemoving(false); setError('') }}>
              <option value="">Выберите продукт</option>
              {choices.map((item) => (
                <option key={targetKey(item)} value={targetKey(item)}>
                  {item.name} · {item.category}
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="btn btn--primary" disabled={!selected || busy}
            onClick={() => onPick(selected, amount)}>
            {unchanged ? 'Заполнить форму' : 'Использовать один раз'}
          </button>
          {!unchanged && (
            <>
              <small>Сохранится только название «{preview.normalized}», без количества. Правило увидят все участники семьи.</small>
              <button type="button" className="btn btn--ghost" disabled={!selected || busy} onClick={remember}>
                {saved ? 'Заменить выбор семьи' : 'Запомнить для семьи'}
              </button>
            </>
          )}
          {saved && (removing ? (
            <>
              <p>Удалить правило для всей семьи? Запасы не изменятся.</p>
              <button type="button" className="btn btn--ghost" disabled={busy} onClick={forget}>Да, удалить</button>
              <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => setRemoving(false)}>Отмена</button>
            </>
          ) : (
            <button type="button" className="btn btn--ghost" disabled={busy}
              onClick={() => setRemoving(true)}>Забыть соответствие</button>
          ))}
        </div>
      )}
    </form>
  )
}
