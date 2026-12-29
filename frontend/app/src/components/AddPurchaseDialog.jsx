import { useEffect, useState } from 'react'
import { pantryApi, shoppingApi } from '../api/client.js'
import { catalogSuggestions } from '../lib/catalog.js'
import { useCatalog } from '../lib/useCatalog.js'
import { displayProductName, quantityForUnitChange } from '../lib/pantry.js'
import { FormAlert } from './FormAlert.jsx'
import { SuggestInput } from './SuggestInput.jsx'
import { ArrowLeftIcon } from './icons.jsx'
import { useAuth } from '../auth/useAuth.js'
import { draftKey, readDraft, writeDraft } from '../lib/formDraft.js'
import { DraftChoice } from './DraftChoice.jsx'
import '../styles/dialog.css'

const EMPTY_FORM = {
  name: '',
  productId: null,
  category: '',
  unitId: '',
  quantity: '1',
}

export function AddPurchaseDialog(props) {
  const { user } = useAuth()
  const scope = draftKey(user, props.groupId, props.draftOnly ? 'extra' : 'purchase')
  return <PurchaseEditor key={scope} {...props} storageKey={props.initial ? null : scope} />
}

function PurchaseEditor({ groupId, purchaseId, categories, onClose, onCreated, initial, draftOnly,
  storageKey, cachedUnits, submitManual, queueOnly }) {
  const [saved, setSaved] = useState(() => readDraft(storageKey))
  const [dirty, setDirty] = useState(false)
  const [failed, setFailed] = useState(false)
  const { bases, aliases } = useCatalog(groupId)
  const [form, setForm] = useState(() => initial ?
    {...EMPTY_FORM, name:initial.name, quantity:initial.quantity} : EMPTY_FORM)
  const [units, setUnits] = useState([])
  const [nameSuggestions, setNameSuggestions] = useState([])
  const [errors, setErrors] = useState({})
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)

  useEffect(() => {
    if (storageKey && dirty) setFailed(!writeDraft(storageKey, form))
  }, [storageKey, dirty, form])

  useEffect(() => {
    let cancelled = false

    const unitsRequest = cachedUnits?.length ? Promise.resolve(cachedUnits) : pantryApi.units()
    unitsRequest
      .then((list) => {
        if (cancelled) {
          return
        }

        setUnits(list)
        setForm((current) => ({
          ...current,
          unitId: current.unitId || String(list.find((unit) => unit.name === (initial?.unit || 'шт'))?.id ?? ''),
        }))
      })
      .catch((error) => setFormError(error.message))

    return () => {
      cancelled = true
    }
  }, [initial, cachedUnits])

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        onClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  useEffect(() => {
    const query = form.name.trim()

    if (query.length < 1) {
      setNameSuggestions([])
      return undefined
    }

    let active = true
    const timer = setTimeout(async () => {
      try {
        const found = await catalogSuggestions(pantryApi.searchProducts, bases, query, aliases)
        if (!active) return
        setNameSuggestions(
          found.map((product) => ({
            key: product.id ?? product.suggestionKey,
            label: displayProductName(product.name),
            meta: [product.category, product.hint].filter(Boolean).join(' · '),
            product,
          })),
        )
      } catch {
        if (active) setNameSuggestions([])
      }
    }, 250)

    return () => { active = false; clearTimeout(timer) }
  }, [form.name, bases, aliases])

  function update(patch) {
    setDirty(true)
    setForm((current) => ({ ...current, ...patch }))
  }

  function clearError(field) {
    setErrors((current) => ({ ...current, [field]: '' }))
  }

  function validate() {
    const quantity = Number(form.quantity.replace(',', '.'))

    return {
      name: form.name.trim() ? '' : 'Введите название',
      category: form.category ? '' : 'Выберите категорию',
      unitId: form.unitId ? '' : 'Выберите единицу',
      quantity:
        form.quantity.trim() === ''
          ? 'Введите количество'
          : Number.isFinite(quantity) && quantity > 0
            ? ''
            : 'Количество должно быть больше нуля',
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    setFormError('')

    const nextErrors = validate()
    setErrors(nextErrors)

    if (Object.values(nextErrors).some(Boolean)) {
      return
    }

    setPending(true)
    try {
      const payload = {
        purchase_id: purchaseId,
        meal_source: initial?.source,
        name: displayProductName(form.name),
        category: form.category,
        unit_id: Number(form.unitId),
        quantity: Number(form.quantity.replace(',', '.')),
        product_id: form.productId,
      }
      if (draftOnly) {
        onCreated({...payload,unit:units.find(u => u.id === payload.unit_id)?.name})
        writeDraft(storageKey, null)
        return
      }
      const created = submitManual ? await submitManual(payload) : await shoppingApi.add(groupId, payload)
      writeDraft(storageKey, null)
      onCreated(created)
    } catch (error) {
      setFormError(error.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="dialog dialog--page" role="dialog" aria-modal="true" aria-labelledby="buy-title">
      <div className="add">
        <header className="add__head">
          <button className="icon-btn icon-btn--round" type="button" onClick={onClose} aria-label="Назад">
            <ArrowLeftIcon />
          </button>
          <h2 className="add__title" id="buy-title">
            {draftOnly ? 'Внеплановая покупка' : 'Добавить в список'}
          </h2>
        </header>

        {saved ? <div className="form add__form">
          <DraftChoice saved={saved} onResume={() => {
            update({...saved, unitId:saved.unitId || form.unitId})
            setSaved(null)
          }} onDiscard={() => {
            setFailed(!writeDraft(storageKey, null))
            setSaved(null)
          }} />
        </div> : <form className="form add__form" onSubmit={handleSubmit} noValidate>
          <SuggestInput
            label="Название"
            value={form.name}
            onChange={(value) => {
              update({ name: value, productId: null })
              clearError('name')
            }}
            onPick={({ product }) => {
              update({
                name: displayProductName(product.name),
                productId: product.id,
                category: product.category ?? '',
              })
              clearError('name')
              clearError('category')
            }}
            suggestions={nameSuggestions}
            error={errors.name}
            placeholder="Начните вводить..."
            autoFocus
          />

          <div className={`field${errors.category ? ' field--invalid' : ''}`}>
            <label className="field__label" htmlFor="buy-category">
              Категория
            </label>
            <div className="field__control">
              <select
                id="buy-category"
                className="field__input field__select"
                value={form.category}
                onChange={(event) => {
                  update({ category: event.target.value, productId: null })
                  clearError('category')
                }}
              >
                <option value="">Выберите категорию</option>
                {categories.map((category) => (
                  <option key={category.id} value={category.name}>
                    {category.name}
                  </option>
                ))}
              </select>
            </div>
            {errors.category && <p className="field__error">{errors.category}</p>}
          </div>

          <div className="dialog__row">
            <div className={`field${errors.quantity ? ' field--invalid' : ''}`}>
              <label className="field__label" htmlFor="buy-quantity">
                Количество
              </label>
              <div className="field__control">
                <input
                  id="buy-quantity"
                  className="field__input"
                  type="text"
                  inputMode="decimal"
                  value={form.quantity}
                  onChange={(event) => {
                    update({ quantity: event.target.value })
                    clearError('quantity')
                  }}
                />
              </div>
              {errors.quantity && <p className="field__error">{errors.quantity}</p>}
            </div>

            <div className={`field${errors.unitId ? ' field--invalid' : ''}`}>
              <label className="field__label" htmlFor="buy-unit">
                Единица
              </label>
              <div className="field__control">
                <select
                  id="buy-unit"
                  className="field__input field__select"
                  value={form.unitId}
                  onChange={(event) => {
                    const unitId = event.target.value
                    const unit = units.find((item) => String(item.id) === unitId)
                    update({
                      unitId,
                      quantity: quantityForUnitChange(form, units, unit),
                    })
                    clearError('unitId')
                    clearError('quantity')
                  }}
                >
                  <option value="">Выберите</option>
                  {units.map((unit) => (
                    <option key={unit.id} value={unit.id}>
                      {unit.name}
                    </option>
                  ))}
                </select>
              </div>
              {errors.unitId && <p className="field__error">{errors.unitId}</p>}
            </div>
          </div>

          <FormAlert>{formError}</FormAlert>
          {failed && <p role="alert">Не удалось обновить черновик на устройстве.</p>}
          {dirty && storageKey && !failed && <small>Черновик сохранён на этом устройстве</small>}

          <button className="btn btn--primary" type="submit" disabled={pending}>
            {pending ? 'Добавляем...' : queueOnly ? 'Сохранить в очередь' : 'Добавить'}
          </button>
        </form>}
      </div>
    </div>
  )
}
