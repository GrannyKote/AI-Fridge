import { useCallback, useEffect, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { newsApi, pantryApi, shoppingApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { mergeMatchingProducts } from '../lib/pantry.js'
import { dueReminder, readReminder, reminderKey, writeReminder } from '../lib/repeatReminder.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { CheckoutDialog } from './CheckoutDialog.jsx'
import { FeedbackDialog } from './FeedbackDialog.jsx'
import { NewsDialog } from './NewsDialog.jsx'
import { NotificationsDialog } from './NotificationsDialog.jsx'
import { PlanPurchaseDialog } from './PlanPurchaseDialog.jsx'
import { PlannedPurchaseBanner } from './PlannedPurchaseBanner.jsx'
import { BellIcon, FeedbackIcon, NewsIcon } from './icons.jsx'

export function AppHeader({ onToast }) {
  const { user } = useAuth()
  const { pathname } = useLocation()
  const title = pathname === '/shopping' ? 'Покупки' : pathname === '/' ? 'Кладовая' : user.login
  const navigate = useNavigate()
  const groupId = user.groups?.[0]?.id
  const showPlan = pathname !== '/settings'
  const key = reminderKey(user)
  const [repeat, setRepeat] = useState(null)

  const [planDate, setPlanDate] = useState(null)
  const [items, setItems] = useState([])
  // Продукты из групп «Просрочено» и «Скоро испортится»: счётчик и список в форме.
  const [attention, setAttention] = useState([])
  const [dialogProducts, setDialogProducts] = useState([])
  const [planOpen, setPlanOpen] = useState(false)
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [purchaseId, setPurchaseId] = useState(null)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [newsOpen, setNewsOpen] = useState(false)
  const [unreadNews, setUnreadNews] = useState(0)
  const [feedbackOpen, setFeedbackOpen] = useState(false)

  useEffect(() => {
    if (!showPlan || !key || !readReminder(key).days) return
    let active = true
    function refresh() {
      if (!readReminder(key).days) { setRepeat(null); return }
      shoppingApi.status(groupId).then(p => {
        if (active) setRepeat(dueReminder(readReminder(key),p) ? p : null)
      }).catch(() => { if (active) setRepeat(null) })
    }
    refresh()
    window.addEventListener('storage',refresh)
    window.addEventListener('focus',refresh)
    return () => {
      active = false
      window.removeEventListener('storage',refresh)
      window.removeEventListener('focus',refresh)
    }
  }, [key, groupId, showPlan, items])

  const loadNews = useCallback(async () => {
    const news = await newsApi.list().catch(() => [])
    setUnreadNews(news.filter((item) => !item.is_seen).length)
  }, [])

  const load = useCallback(async () => {
    if (!groupId) {
      setPlanDate(null)
      setItems([])
      setAttention([])
      return
    }

    const [header, purchaseList, reminders] = await Promise.all([
      shoppingApi.header(groupId).catch(() => null),
      shoppingApi.list(groupId).catch(() => []),
      pantryApi.reminders(groupId).catch(() => []),
    ])

    setPlanDate(header?.plan_date ?? null)
    setPurchaseId(header?.id ?? null)
    setItems(purchaseList)
    setAttention(mergeMatchingProducts(reminders))
  }, [groupId])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    loadNews()
  }, [loadNews])

  usePurchaseChanged(load)

  const markRemindersSeen = useCallback(async () => {
    if (!groupId) {
      return
    }

    await pantryApi.markRemindersSeen(groupId).catch(() => {})
    await load()
  }, [groupId, load])

  function toast(message) {
    onToast?.(message)
  }

  return (
    <>
      <header className="app-header">
        <div className="topbar">
          <h1 className="topbar__name">{title}</h1>

          <div className="topbar__actions">
            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => {
                setDialogProducts(attention)
                setNotificationsOpen(true)
              }}
              aria-label={
                attention.length > 0
                  ? `Требуют внимания, ${attention.length}`
                  : 'Требуют внимания'
              }
              aria-expanded={notificationsOpen}
            >
              <BellIcon />
              {attention.length > 0 && (
                <span className="icon-btn__badge">{attention.length}</span>
              )}
            </button>

            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => setNewsOpen(true)}
              aria-label={unreadNews > 0 ? `Новости, ${unreadNews}` : 'Новости'}
              aria-expanded={newsOpen}
            >
              <NewsIcon />
              {unreadNews > 0 && <span className="icon-btn__badge">{unreadNews}</span>}
            </button>

            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => setFeedbackOpen(true)}
              aria-label="Обратная связь"
              aria-expanded={feedbackOpen}
            >
              <FeedbackIcon />
            </button>
          </div>
        </div>

        {showPlan && pathname !== '/shopping' && planDate && (
          <div className="app-header__plan">
            <PlannedPurchaseBanner
              planDate={planDate}
              onChangeDate={() => setPlanOpen(true)}
              onStartShopping={() => {
                if (items.length === 0) {
                  toast('Сначала добавьте товары в список')
                  return
                }

                setCheckoutOpen(true)
              }}
            />
          </div>
        )}
        {showPlan && repeat && !items.length && dueReminder(readReminder(key),repeat) &&
          <div className="app-header__plan" role="status">
            <p>Запланировать следующую закупку?</p>
            <button type="button" onClick={() => {
              writeReminder(key,{...readReminder(key),dismissed:repeat.id})
              setRepeat(null)
              navigate('/shopping')
            }}>К покупкам</button>
            <button type="button" onClick={() => {
              writeReminder(key,{...readReminder(key),dismissed:repeat.id})
              setRepeat(null)
            }}>Пропустить</button>
            <button type="button" onClick={() => {
              if (!writeReminder(key,{days:0})) toast('Не удалось сохранить настройку')
              setRepeat(null)
            }}>Отключить</button>
          </div>}
      </header>

      {notificationsOpen && (
        <NotificationsDialog
          key={groupId}
          groupId={groupId}
          products={dialogProducts}
          onClose={() => setNotificationsOpen(false)}
          onViewed={markRemindersSeen}
          onGo={() => {
            setNotificationsOpen(false)
            navigate('/')
          }}
        />
      )}

      {newsOpen && (
        <NewsDialog
          onClose={() => setNewsOpen(false)}
          onChanged={loadNews}
        />
      )}

      {feedbackOpen && (
        <FeedbackDialog
          onClose={() => setFeedbackOpen(false)}
          onSent={() => {
            setFeedbackOpen(false)
            toast('Спасибо за отзыв')
          }}
        />
      )}

      {planOpen && groupId && (
        <PlanPurchaseDialog
          groupId={groupId}
          onClose={() => setPlanOpen(false)}
          onPlanned={(label) => {
            setPlanOpen(false)
            toast(`День покупок запланирован на ${label}`)
            notifyPurchaseChanged()
          }}
        />
      )}

      {checkoutOpen && groupId && (
        <CheckoutDialog
          purchaseId={purchaseId}
          groupId={groupId}
          items={items}
          onClose={() => setCheckoutOpen(false)}
          onDone={(count) => {
            setCheckoutOpen(false)
            toast(count === 1 ? 'Товар добавлен в кладовую' : `В кладовую добавлено: ${count}`)
            notifyPurchaseChanged()
          }}
        />
      )}
    </>
  )
}
