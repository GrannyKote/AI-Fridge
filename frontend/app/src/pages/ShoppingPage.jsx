import { useCallback, useEffect, useState } from 'react'
import { pantryApi, shoppingApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AddPurchaseDialog } from '../components/AddPurchaseDialog.jsx'
import { AppHeader } from '../components/AppHeader.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { PlanPurchaseDialog } from '../components/PlanPurchaseDialog.jsx'
import { BagIcon, CalendarIcon, ShareIcon, SparkIcon, TrashIcon } from '../components/icons.jsx'
import { displayProductName, formatAmount } from '../lib/pantry.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/shopping.css'

const statusLabels = {
  planned: 'Запланирована',
  partial: 'Частично выполнена',
  completed: 'Завершена',
  cancelled: 'Отменена',
}

export default function ShoppingPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id

  const [items, setItems] = useState([])
  const [purchase, setPurchase] = useState(null)
  const [cancelId, setCancelId] = useState(null)
  const [cancelling, setCancelling] = useState(false)
  const active = purchase?.status === 'planned' || purchase?.status === 'partial'
  const [categories, setCategories] = useState([])
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [addOpen, setAddOpen] = useState(false)
  const [planOpen, setPlanOpen] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [toast, setToast] = useToast()

  const load = useCallback(
    async (silent = false) => {
      if (!groupId) {
        setState('error')
        setError('У пользователя нет группы, список покупок показать не получится')
        return
      }

      if (silent !== true) {
        setState('loading')
      }

      try {
        const [purchaseList, categoryList, current] = await Promise.all([
          shoppingApi.list(groupId),
          pantryApi.categories(),
          shoppingApi.status(groupId),
        ])
        setPurchase(current)
        setItems(purchaseList)
        setCategories(categoryList)
        setState('ready')
      } catch (loadError) {
        setError(loadError.message)
        setState('error')
      }
    },
    [groupId],
  )

  useEffect(() => {
    load()
  }, [load])

  usePurchaseChanged(useCallback(() => load(true), [load]))

  function handleCreated(item) {
    setAddOpen(false)
    setItems((current) => [...current, item])
    setToast(`«${displayProductName(item.name)}» добавлен в список`)
    notifyPurchaseChanged()
  }

  async function handleCancel() {
    if (!active || cancelId !== purchase.id || cancelling) return
    setCancelling(true)
    try {
      const closed = await shoppingApi.cancel(groupId, cancelId)
      setPurchase(closed)
      setItems([])
      setToast('Закупка отменена')
    } catch (err) {
      setToast(err.message)
    } finally {
      setCancelId(null)
      setCancelling(false)
      notifyPurchaseChanged()
    }
  }

  async function handleDelete(item) {
    if (deletingId) {
      return
    }

    setDeletingId(item.id)
    try {
      await shoppingApi.remove(groupId, item.id)
      setItems((current) => current.filter((entry) => entry.id !== item.id))
      setToast(`«${displayProductName(item.name)}» удалён из списка`)
      notifyPurchaseChanged()
    } catch (deleteError) {
      setToast(deleteError.message)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <div className="pantry pantry--shop">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          <div className="shop__toolbar">
            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => setToast('Отправка списка в разработке')}
              aria-label="Поделиться списком"
            >
              <ShareIcon />
            </button>
          </div>

          {state === 'ready' && purchase && (
            <section className="shop__status" aria-label="Статус закупки">
              <div className="shop__status-row">
                <div aria-live="polite">
                  <small>{active ? 'Текущая закупка' : 'Последняя закупка'}</small>
                  <strong>{statusLabels[purchase.status]}</strong>
                </div>
                {active && cancelId !== purchase.id && (
                  <button type="button" className="btn btn--ghost" onClick={() => setCancelId(purchase.id)}>
                    Отменить закупку
                  </button>
                )}
              </div>
              {active && cancelId === purchase.id && (
                <>
                  <p>Отменить закупку? Список очистится. Уже купленные продукты останутся в кладовой.</p>
                  <div className="shop__status-row">
                    <button type="button" className="btn btn--ghost" disabled={cancelling}
                      onClick={() => setCancelId(null)}>Оставить список</button>
                    <button type="button" className="btn btn--ghost" disabled={cancelling}
                      onClick={handleCancel}>Да, отменить</button>
                  </div>
                </>
              )}
            </section>
          )}

          <div className="shop__actions">
            <button
              className="btn btn--accent"
              type="button"
              onClick={() => setToast('Умный список в разработке')}
            >
              <SparkIcon />
              Сформировать умный список
            </button>

            <button
              className="btn btn--ghost"
              type="button"
              onClick={() => setPlanOpen(true)}
            >
              <CalendarIcon />
              Запланировать день покупок
            </button>
          </div>

          {state === 'loading' && <p className="pantry__message">Загружаем список...</p>}

          {state === 'error' && (
            <div className="pantry__message">
              <p>{error}</p>
              <button className="btn btn--ghost" type="button" onClick={() => load()}>
                Повторить
              </button>
            </div>
          )}

          {state === 'ready' && items.length === 0 && (
            <div className="empty">
              <div className="empty__icon" aria-hidden="true">
                <BagIcon />
              </div>
              <p className="empty__title">Список пуст</p>
              <p className="empty__hint">Нажмите «Добавить в список»</p>
            </div>
          )}

          {state === 'ready' && items.length > 0 && (
            <ul className="shop__list">
              {items.map((item) => (
                <li className="shop__item" key={item.id}>
                  <span className="shop__body">
                    <span className="shop__name">{displayProductName(item.name)}</span>
                    <span className="shop__meta">{formatAmount(item)}</span>
                  </span>
                  <button
                    className="icon-btn icon-btn--danger"
                    type="button"
                    onClick={() => handleDelete(item)}
                    disabled={deletingId === item.id}
                    aria-label={`Удалить «${displayProductName(item.name)}»`}
                  >
                    <TrashIcon />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </main>
      </div>

      <div className="composer">
        <div className="composer__inner">
          <button className="btn btn--primary" type="button" onClick={() => setAddOpen(true)}>
            Добавить в список
          </button>
        </div>
      </div>

      <PantryDock />

      {addOpen && (
        <AddPurchaseDialog
          groupId={groupId}
          categories={categories}
          onClose={() => setAddOpen(false)}
          onCreated={handleCreated}
        />
      )}

      {planOpen && (
        <PlanPurchaseDialog
          groupId={groupId}
          onClose={() => setPlanOpen(false)}
          onPlanned={(label) => {
            setPlanOpen(false)
            setToast(`День покупок запланирован на ${label}`)
            notifyPurchaseChanged()
          }}
        />
      )}

      <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  )
}
