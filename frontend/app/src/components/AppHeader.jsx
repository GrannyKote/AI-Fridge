import { useCallback, useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { newsApi, pantryApi, shoppingApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { mergeMatchingProducts } from '../lib/pantry.js'
import { usePageFocus } from '../lib/usePageFocus.js'
import { dueReminder, readReminder, reminderKey, writeReminder } from '../lib/repeatReminder.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { CheckoutDialog } from './CheckoutDialog.jsx'
import { StorageNotice } from './StorageNotice.jsx'
import { FeedbackDialog } from './FeedbackDialog.jsx'
import { NewsDialog } from './NewsDialog.jsx'
import { NotificationsDialog } from './NotificationsDialog.jsx'
import { useReadyMeals } from '../lib/useReadyMeals.js'
import { PlanPurchaseDialog } from './PlanPurchaseDialog.jsx'
import { PlannedPurchaseBanner } from './PlannedPurchaseBanner.jsx'
import { BellIcon, FeedbackIcon, NewsIcon, UserIcon } from './icons.jsx'

const titles = {
  '/': 'Сегодня',
  '/pantry': 'Кладовая',
  '/menu': 'Меню',
  '/shopping': 'Покупки',
  '/forecast': 'Аналитика',
  '/settings': 'Настройки',
}

export function AppHeader({ onToast }) {
  const { user } = useAuth()
  const pathname = useLocation().pathname.replace(/\/+$/, '') || '/'
  const title = titles[pathname]
  const heading = usePageFocus(title)
  const navigate = useNavigate()
  const groupId = user.groups?.[0]?.id
  const showPlan = pathname === '/pantry' || pathname === '/forecast'
  const showReminder = pathname === '/' || pathname === '/shopping'
  const key = reminderKey(user)
  const [repeat, setRepeat] = useState(null)

  const [planDate, setPlanDate] = useState(null)
  const [items, setItems] = useState([])
  // Продукты из групп «Просрочено» и «Скоро испортится»: счётчик и список в форме.
  const [attention, setAttention] = useState([])
  const { alerts, error:readyError, loading:readyLoading } = useReadyMeals()
  const attentionCount = attention.length + alerts.length
  const [dialogProducts, setDialogProducts] = useState([])
  const [planOpen, setPlanOpen] = useState(false)
  const [checkoutOpen, setCheckoutOpen] = useState(false)
  const [purchaseId, setPurchaseId] = useState(null)
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [newsOpen, setNewsOpen] = useState(false)
  const [unreadNews, setUnreadNews] = useState(0)
  const [feedbackOpen, setFeedbackOpen] = useState(false)

  useEffect(() => {
    if (!showReminder || !groupId || !key || !readReminder(key).days) return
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
  }, [key, groupId, showReminder, items])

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
      showPlan ? shoppingApi.header(groupId).catch(() => null) : null,
      showPlan || (showReminder && key && readReminder(key).days)
        ? shoppingApi.list(groupId).catch(() => []) : [],
      pantryApi.reminders(groupId).catch(() => []),
    ])

    setPlanDate(header?.plan_date ?? null)
    setPurchaseId(header?.id ?? null)
    setItems(purchaseList)
    setAttention(mergeMatchingProducts(reminders))
  }, [groupId, showPlan, showReminder, key])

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
          <h1 className="topbar__name" ref={heading} tabIndex={-1}>{title}</h1>
          <a className="skip-nav" href="#app-navigation">К основной навигации</a>

          <div className="topbar__actions">
            <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => {
                setDialogProducts(attention)
                setNotificationsOpen(true)
              }}
              aria-label={
                attentionCount > 0
                  ? `Требуют внимания, ${attentionCount}`
                  : 'Требуют внимания'
              }
              aria-expanded={notificationsOpen}
            >
              <BellIcon />
              {attentionCount > 0 && (
                <span className="icon-btn__badge">{attentionCount}</span>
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

            {pathname !== '/settings' ? (
              <Link className="icon-btn icon-btn--round" to="/settings" aria-label="Настройки" title="Настройки">
                <UserIcon />
              </Link>
            ) : <button
              className="icon-btn icon-btn--round"
              type="button"
              onClick={() => setFeedbackOpen(true)}
              aria-label="Обратная связь"
              aria-expanded={feedbackOpen}
            >
              <FeedbackIcon />
            </button>}
          </div>
        </div>

        {showPlan && planDate && (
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
        {showReminder && repeat && !items.length && dueReminder(readReminder(key),repeat) &&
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
      <StorageNotice key={groupId} />

      {notificationsOpen && (
        <NotificationsDialog
          key={groupId}
          groupId={groupId}
          products={dialogProducts}
          dishes={alerts}
          mealStatus={readyError ? 'Не удалось проверить сроки блюд.' : readyLoading ? 'Проверяем сроки блюд…' : ''}
          onMeals={() => { setNotificationsOpen(false); navigate('/menu?ready=1') }}
          onClose={() => setNotificationsOpen(false)}
          onViewed={markRemindersSeen}
          onGo={() => {
            setNotificationsOpen(false)
            navigate('/pantry')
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
