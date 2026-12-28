import { useCallback, useEffect, useState } from 'react'
import { pantryApi, shoppingApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AddPurchaseDialog } from '../components/AddPurchaseDialog.jsx'
import { MealCalendar } from '../components/MealCalendar.jsx'
import { AppHeader } from '../components/AppHeader.jsx'
import { CheckoutDialog } from '../components/CheckoutDialog.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { PlanPurchaseDialog } from '../components/PlanPurchaseDialog.jsx'
import { BagIcon, CalendarIcon, ShareIcon, SparkIcon, TrashIcon } from '../components/icons.jsx'
import { displayProductName, formatAmount } from '../lib/pantry.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { useToast } from '../lib/useToast.js'
import { sellerDraft } from '../lib/delivery.js'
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
  const [versions, setVersions] = useState([])
  const [saving, setSaving] = useState(false)
  const [confirmation, setConfirmation] = useState(null)
  const [closing, setClosing] = useState(false)
  const confirming = confirmation && confirmation.id === purchase?.id
  const finishing = confirmation?.action === 'finish'
  const startingNew = confirmation?.action === 'next'
  const [topUp, setTopUp] = useState(null)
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
        const [purchaseList, categoryList, current, history] = await Promise.all([
          shoppingApi.list(groupId),
          pantryApi.categories(),
          shoppingApi.status(groupId),
          shoppingApi.versions(groupId).catch(() => null),
        ])
        setPurchase(current)
        setVersions(history)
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

  async function revise(item) {
    const raw = window.prompt('Новое количество: ' + item.name + ', ' + item.unit, String(item.quantity))
    if (raw === null) return
    const quantity = Number(raw.trim().replace(',', '.'))
    if (!(quantity > 0 && quantity <= 1e9)) return setToast('Проверьте количество')
    try {
      await shoppingApi.revise(groupId,item.id,quantity)
      notifyPurchaseChanged()
    } catch (e) {
      setToast(e.message)
      await load(true)
    }
  }

  function exportList() {
    if (!window.confirm('Скачать список с названиями, количеством и единицами? Заказ не будет отправлен.')) return
    try {
      const data = sellerDraft(items)
      const link = document.createElement('a')
      link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}))
      link.download = 'products-order.json'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href),1000)
    } catch (e) { setToast(e.message) }
  }

  async function versionAction(version) {
    if (saving || !purchase) return
    if (!window.confirm(version ? 'Перенести количества как ручной список без старых дат и блюд? Кладовая не изменится.' :
      'Утвердить текущие позиции и количества для семьи?')) return
    setSaving(true)
    try {
      if (version) await shoppingApi.repeat(groupId,purchase.id,version.id)
      else await shoppingApi.approve(groupId,purchase.id,items.map(r => r.id))
      setToast(version ? 'Список перенесён. Проверьте запасы.' : 'Версия сохранена для семьи')
    } catch (e) { setToast(e.message) }
    finally { setSaving(false); notifyPurchaseChanged() }
  }

  async function handleClose() {
    if (!active || !confirming || closing) return
    setClosing(true)
    try {
      const action = startingNew ? shoppingApi.next : finishing ? shoppingApi.finish : shoppingApi.cancel
      const result = await action(groupId, purchase.id, confirmation.items?.map((item) => item.id))
      setPurchase(result)
      setItems([])
      setToast(startingNew ? 'Создана новая закупка' : finishing ? 'Закупка завершена' : 'Закупка отменена')
    } catch (err) {
      setToast(err.message)
    } finally {
      setConfirmation(null)
      setClosing(false)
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
          {groupId && <MealCalendar key={groupId} groupId={groupId} onAdd={setAddOpen} />}
          <div className="shop__toolbar">
            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={exportList}
              disabled={!active || !items.length}
              aria-label="Скачать список для продавца"
            >
              <ShareIcon />
            </button>
          </div>

          {state === 'ready' && purchase && (
            <section className="shop__status" aria-label="Статус закупки">
              <div className="shop__status-row">
                <div aria-live="polite">
                  <small>{active ? 'Текущая закупка' : 'Последняя закупка'} №{purchase.id}</small>
                  <strong>{statusLabels[purchase.status]}</strong>
                </div>
                {purchase.status === 'planned' && items.length > 0 && !confirming && (
                  <button type="button" className="btn btn--primary" disabled={!!deletingId}
                    onClick={() => setTopUp(items)}>Подтвердить покупки</button>
                )}
              </div>
              {active && items.length > 0 && !confirming && <button className="btn btn--ghost"
                type="button" disabled={saving} onClick={() => versionAction(null)}>Утвердить список</button>}
              {versions === null && <p role="alert">Не удалось загрузить версии списка</p>}
              {!!versions?.length && <details className="meals">
                <summary>Утверждённые списки · {versions.length}</summary>
                {versions.map(v => <article key={v.id}>
                  <strong>Закупка №{v.purchase_id} · версия {v.id}</strong>
                  <small>{v.author} · {new Date(v.approved_at).toLocaleString('ru-RU')}</small>
                  {v.purchase_id === purchase.id && active &&
                    <p>{v.items.length === items.length && v.items.every((r,i) => r.id === items[i].id)
                      ? v.items.some((r,i) => (r.plan_check ?? null) !== (items[i].plan_check ?? null))
                        ? 'Строки те же, но расчёт по блюдам изменился'
                        : 'Соответствует текущему списку'
                      : 'После утверждения список изменился'}</p>}
                  {v.items.map(r => <p key={r.id}>{r.name}: {formatAmount(r)}
                    {r.source && ' · по плану: '+r.source.ingredient}
                    {r.plan_check && <span className="shop__meta"> · При утверждении: {r.plan_check}</span>}</p>)}
                  {!items.length && purchase.status !== 'partial' && <button type="button" disabled={saving}
                    onClick={() => versionAction(v)}>Использовать снова</button>}
                </article>)}
              </details>}
              {purchase.status === 'partial' && !confirming && (
                <div className="shop__status-row">
                  {items.length > 0 && (
                    <button type="button" className="btn btn--primary" disabled={!!deletingId}
                      onClick={() => setTopUp(items)}>Докупить</button>
                  )}
                  <button type="button" className="btn btn--ghost" disabled={!!deletingId}
                    onClick={() => setConfirmation({ action: 'next', id: purchase.id, items })}>
                    Новая закупка
                  </button>
                </div>
              )}
              {active && !confirming && (
                <div className="shop__status-row">
                  {purchase.status === 'partial' && (
                    <button type="button" className="btn btn--ghost" disabled={!!deletingId}
                      onClick={() => setConfirmation({ action: 'finish', id: purchase.id, items })}>
                      Завершить закупку
                    </button>
                  )}
                  <button type="button" className="btn btn--ghost" disabled={!!deletingId}
                    onClick={() => setConfirmation({ action: 'cancel', id: purchase.id })}>
                    Отменить закупку
                  </button>
                </div>
              )}
              {active && confirming && (
                <>
                  {finishing || startingNew ? (
                    <>
                      <p>{startingNew
                        ? 'Завершить текущую закупку и открыть пустой список без даты? Купленные продукты останутся в кладовой.'
                        : 'Завершить закупку? Купленные продукты останутся в кладовой.'}</p>
                      {confirmation.items.length > 0 && (
                        <>
                          <p>Эти позиции уйдут из списка без зачисления в кладовую:</p>
                          <ul>
                            {confirmation.items.map((item) => (
                              <li key={item.id}>{displayProductName(item.name)}: {formatAmount(item)}</li>
                            ))}
                          </ul>
                        </>
                      )}
                    </>
                  ) : (
                    <p>Отменить закупку? Список очистится. Уже купленные продукты останутся в кладовой.</p>
                  )}
                  <div className="shop__status-row">
                    <button type="button" className="btn btn--ghost" disabled={closing}
                      onClick={() => setConfirmation(null)}>Оставить список</button>
                    <button type="button" className="btn btn--ghost" disabled={closing}
                      onClick={handleClose}>{startingNew ? 'Начать новую' : finishing ? 'Да, завершить' : 'Да, отменить'}</button>
                  </div>
                </>
              )}
            </section>
          )}

          <div className="shop__actions">
            <button
              className="btn btn--accent"
              type="button"
              onClick={() => {
                const plan = document.getElementById('meal-plan')
                if (!plan) return
                plan.open = true
                plan.querySelector('summary')?.focus()
                plan.scrollIntoView({block:'center'})
              }}
              disabled={!groupId}
            >
              <SparkIcon />
              Список по блюдам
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
              <p className="empty__hint">Выберите «Список по блюдам» и сверьте нужные продукты. Для ручной покупки нажмите «Добавить в список».</p>
            </div>
          )}

          {state === 'ready' && items.length > 0 && (
            <ul className="shop__list">
              {items.map((item) => (
                <li className="shop__item" key={item.id}>
                  <span className="shop__body">
                    <span className="shop__name">{displayProductName(item.name)}</span>
                    <span className="shop__meta">{formatAmount(item)} · {item.meal_source
                      ? 'По плану: ' + item.meal_source.ingredient : 'Вручную'}</span>
                    {item.author && <span className="shop__meta">Автор строки: {item.author}</span>}
                    {item.edits?.map(edit => <span key={edit.at} className="shop__meta">
                      {edit.author}: {edit.previous} → {edit.quantity} {item.unit}
                    </span>)}
                    <button type="button" disabled={confirming || !!deletingId}
                      onClick={() => revise(item)}>Изменить количество</button>
                    {item.plan_check && <span className="shop__meta">{item.plan_check}</span>}
                    {item.meal_source?.meals?.map(meal =>
                      <span className="shop__meta" key={meal.id}>
                        {meal.name} · при добавлении на {meal.planned_at.slice(0,10).split('-').reverse().join('.')} в {meal.planned_at.slice(11,16)}
                      </span>)}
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

      {topUp && (
        <CheckoutDialog
          purchaseId={purchase?.id}
          title={purchase?.status === 'partial' ? 'Докупить по текущему списку' : 'Подтвердить покупки'}
          groupId={groupId}
          items={topUp}
          onClose={() => setTopUp(null)}
          onDone={() => {
            setTopUp(null)
            setToast(purchase?.status === 'partial' ? 'Докупка добавлена в кладовую' : 'Покупки добавлены в кладовую')
            notifyPurchaseChanged()
          }}
        />
      )}

      {addOpen && (
        <AddPurchaseDialog
          initial={addOpen === true ? null : addOpen}
          groupId={groupId}
          purchaseId={active ? purchase.id : undefined}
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
