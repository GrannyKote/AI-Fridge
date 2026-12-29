import { useCallback, useEffect, useMemo, useState } from 'react'
import { pantryApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AppHeader } from '../components/AppHeader.jsx'
import { ConsumptionView } from '../components/ConsumptionView.jsx'
import { ForecastCard } from '../components/ForecastCard.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { BarsIcon, ClockIcon, WarningIcon } from '../components/icons.jsx'
import { mergeMatchingProducts, statusOf } from '../lib/pantry.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/forecast.css'

const TABS = [
  { key: 'dates', title: 'Сроки', icon: <WarningIcon /> },
  { key: 'usage', title: 'Потребление', icon: <BarsIcon /> },
]

export default function ForecastPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id

  const [products, setProducts] = useState([])
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [tab, setTab] = useState('dates')
  const [toast, setToast] = useToast()

  const load = useCallback(
    async (silent = false) => {
      if (!groupId) {
        setState('error')
        setError('У пользователя нет группы, прогноз построить не получится')
        return
      }

      if (silent !== true) {
        setState('loading')
      }

      try {
        setProducts(mergeMatchingProducts(await pantryApi.products(groupId)))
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

  const sections = useMemo(() => {
    const groups = {
      expired: [],
      soon: [],
      fresh: [],
      unknown: [],
    }

    for (const product of products) {
      groups[statusOf(product)].push(product)
    }

    return [
      { key: 'expired', title: 'Просрочено', icon: <WarningIcon />, items: groups.expired },
      { key: 'soon', title: 'Скоро испортится', icon: <ClockIcon />, items: groups.soon },
      { key: 'unknown', title: 'Уточнить срок', icon: <ClockIcon />, items: groups.unknown },
      { key: 'fresh', title: 'Позже', icon: <ClockIcon />, items: groups.fresh },
    ]
  }, [products])

  return (
    <div className="pantry pantry--list pantry--analytics">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          <div className="segmented" role="tablist" aria-label="Тип прогноза">
            {TABS.map((item) => (
              <button
                key={item.key}
                className={`segmented__item${tab === item.key ? ' is-active' : ''}`}
                type="button"
                role="tab"
                aria-selected={tab === item.key}
                onClick={() => setTab(item.key)}
              >
                {item.icon}
                {item.title}
              </button>
            ))}
          </div>

          {tab === 'dates' && state === 'loading' && (
            <p className="pantry__message">Считаем сроки...</p>
          )}

          {tab === 'dates' && state === 'error' && (
            <div className="pantry__message">
              <p>{error}</p>
              <button className="btn btn--ghost" type="button" onClick={() => load()}>
                Повторить
              </button>
            </div>
          )}

          {state === 'ready' && tab === 'dates' && (
            <>
              <div className="groups">
                {sections.map((section) =>
                  section.items.length === 0 ? null : (
                    <section className={`group group--${section.key}`} key={section.key}>
                      <h2 className="group__head">
                        {section.icon}
                        {section.title} · {section.items.length}
                      </h2>
                      <div className="group__list">
                        {section.items.map((product) => (
                          <ForecastCard key={product.id} product={product} />
                        ))}
                      </div>
                    </section>
                  ),
                )}
              </div>

              {products.length === 0 && (
                <p className="pantry__message">
                  Кладовая пуста — прогнозировать пока нечего.
                </p>
              )}
            </>
          )}

          {tab === 'usage' &&
            (groupId ? (
              <ConsumptionView groupId={groupId} />
            ) : (
              <p className="pantry__message">{error}</p>
            ))}
        </main>
      </div>

      <PantryDock />

      <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  )
}
