import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { pantryApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AppHeader } from '../components/AppHeader.jsx'
import { ConsumptionView } from '../components/ConsumptionView.jsx'
import { InsightsView } from '../components/InsightsView.jsx'
import { MealProgress } from '../components/MealProgress.jsx'
import { FeedbackProvider } from '../components/PredictionFeedback.jsx'
import { PredictionsView } from '../components/PredictionsView.jsx'
import { ForecastCard } from '../components/ForecastCard.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { PageState } from '../components/PageState.jsx'
import { BagIcon, BarsIcon, ClockIcon, SparkIcon, UtensilsIcon, WarningIcon } from '../components/icons.jsx'
import { mergeMatchingProducts, expiryGroup } from '../lib/pantry.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/forecast.css'

const TABS = [
  { key: 'dates', title: 'Сроки', icon: <WarningIcon /> },
  { key: 'usage', title: 'Потребление', icon: <BarsIcon /> },
  { key: 'predictions', title: 'Прогноз', icon: <SparkIcon /> },
  { key: 'insights', title: 'Расходы', icon: <BagIcon /> },
  { key: 'meals', title: 'Блюда', icon: <UtensilsIcon /> },
]

export default function ForecastPage() {
  const { user } = useAuth()
  const groupId = user.groups?.[0]?.id

  const [products, setProducts] = useState([])
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [params, setParams] = useSearchParams()
  const tab = TABS.find(item => item.key === params.get('tab'))?.key ?? 'dates'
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
    if (tab === 'dates') load()
  }, [load, tab])

  usePurchaseChanged(useCallback(() => {
    if (tab === 'dates') load(true)
  }, [load, tab]))

  const sections = useMemo(() => {
    const groups = {
      expired: [],
      soon: [],
      fresh: [],
      estimated: [],
      unknown: [],
    }

    for (const product of products) {
      groups[expiryGroup(product)].push(product)
    }
    groups.estimated.sort((a,b)=>a.estimated_best_before.localeCompare(b.estimated_best_before))

    return [
      { key: 'expired', title: 'Просрочено', icon: <WarningIcon />, items: groups.expired },
      { key: 'soon', title: 'Скоро испортится', icon: <ClockIcon />, items: groups.soon },
      { key: 'estimated', title: 'Расчётный срок', icon: <ClockIcon />, items: groups.estimated },
      { key: 'unknown', title: 'Уточнить срок', icon: <ClockIcon />, items: groups.unknown },
      { key: 'fresh', title: 'Позже', icon: <ClockIcon />, items: groups.fresh },
    ]
  }, [products])

  return (
    <div className="pantry pantry--list pantry--analytics">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          <div className="segmented analytics-tabs" role="group" aria-label="Раздел аналитики">
            {TABS.map((item) => (
              <button
                key={item.key}
                className={`segmented__item${tab === item.key ? ' is-active' : ''}`}
                type="button"
                aria-pressed={tab === item.key}
                onClick={() => setParams(item.key === 'dates' ? {} : { tab: item.key }, {replace:true})}
              >
                {item.icon}
                {item.title}
              </button>
            ))}
          </div>

          {tab === 'dates' && state === 'loading' && (
            <PageState loading title="Считаем сроки…" />
          )}

          {tab === 'dates' && state === 'error' && (
            <PageState title="Не удалось получить сроки" detail={error} onRetry={() => load()} />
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
                <PageState title="Пока нет продуктов" detail="Добавьте первую партию, чтобы увидеть сроки хранения.">
                  <Link className="btn btn--primary" to="/pantry?add=1">Добавить продукт</Link>
                </PageState>
              )}
            </>
          )}

          {!groupId && tab !== 'dates' && <p className="pantry__message">Выберите семью для просмотра аналитики.</p>}
          {groupId && tab === 'usage' && <ConsumptionView groupId={groupId} />}
          {groupId && tab === 'predictions' && (
            <FeedbackProvider groupId={groupId}>
              <PredictionsView groupId={groupId} />
            </FeedbackProvider>
          )}
          {groupId && tab === 'insights' && <InsightsView groupId={groupId} />}
          {groupId && tab === 'meals' && <MealProgress key={groupId} groupId={groupId} />}
        </main>
      </div>

      <PantryDock />

      <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  )
}
