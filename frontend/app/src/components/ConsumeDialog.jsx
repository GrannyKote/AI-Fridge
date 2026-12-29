import { useEffect, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { notifyPurchaseChanged } from '../lib/purchaseEvents.js'
import { FormAlert } from './FormAlert.jsx'
import { QuantityPicker, ProductHead } from './QuantityPicker.jsx'
import { defaultPresetPortion } from '../lib/portions.js'
import { actionAmount, amountError, parseAmount, statusOf, toDisplayDate } from '../lib/pantry.js'
import '../styles/dialog.css'

export function ConsumeDialog({ groupId, product, onClose, onConsumed }) {
  const available = Number(product.remaining ?? product.quantity)
  const [quantity, setQuantity] = useState(() => defaultPresetPortion(available, product.unit))
  const [error, setError] = useState('')
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)
  const summary = actionAmount(quantity, product.unit)
  const [review, setReview] = useState(!!product.needs_review)
  const [remaining, setRemaining] = useState('')

  async function reconcile(value) {
    setPending(true)
    setFormError('')
    try {
      await pantryApi.reviewLot(groupId, product, value)
      onClose()
      notifyPurchaseChanged()
    } catch (e) { setFormError(e.message) }
    finally { setPending(false) }
  }

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        onClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')
    if (review) {
      const amount = Number(remaining.replace(',', '.'))
      if (!remaining.trim() || !Number.isFinite(amount) || amount < 0) {
        setFormError('Введите остаток или 0')
        return
      }
      return reconcile(amount)
    }

    const nextError = amountError(quantity, available, product.unit)
    setError(nextError)

    if (nextError) {
      return
    }

    setPending(true)
    try {
      const updated = await pantryApi.consumeProduct(groupId, product.id, parseAmount(quantity), available)
      onConsumed(updated)
    } catch (consumeError) {
      setFormError(consumeError.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="dialog" role="dialog" aria-modal="true" aria-label="Употребить продукт">
      <button className="dialog__backdrop" type="button" onClick={onClose} aria-label="Закрыть" />

      <div className="dialog__sheet">
        <div className="dialog__grabber" aria-hidden="true" />

        <form className="form" onSubmit={handleSubmit} noValidate>
          <ProductHead product={product} available={available} />
          {statusOf(product) === 'expired' && <span className="card__badge card__badge--expired">
            Просрочено. Срок истёк {toDisplayDate(product.best_before)}.
          </span>}

          {review ? <label className="field">Сколько осталось, {product.unit}?
            <input className="field__input" type="text" inputMode="decimal" value={remaining}
              placeholder="0, если закончилось" onChange={e => setRemaining(e.target.value)} />
          </label> : <QuantityPicker
            product={product}
            available={available}
            value={quantity}
            onChange={(value) => {
              setQuantity(value)
              setError('')
            }}
            label="Сколько списать?"
            error={error}
          />}

          <FormAlert>{formError}</FormAlert>

          <button className="btn btn--primary" type="submit" disabled={pending}>
            {pending ? 'Записываем...' : review ? 'Подтвердить остаток' : summary ? `Употребить ${summary}` : 'Употребить'}
          </button>
          {!product.needs_review && <button type="button" className="btn" disabled={pending}
            onClick={() => { setReview(!review); setFormError('') }}>
            {review ? 'Вернуться к расходу' : 'Указать остаток после сверки'}
          </button>}
          {!review && <button type="button" className="btn" disabled={pending}
            onClick={() => reconcile(null)}>Не знаю расход · отметить для сверки</button>}
        </form>
      </div>
    </div>
  )
}
