import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { request } from '../api/client.js'
import { reportPeriod, reportToday } from '../lib/insights.js'
import { discardedCostText, portionText, weightText } from '../lib/mealProgress.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { PageState } from './PageState.jsx'
import '../styles/insights.css'
import '../styles/mealProgress.css'

const date = iso => iso.split('-').reverse().join('.')

function Quantity({value}) {
  if (!value.portions) return <strong>Нет отметок</strong>
  return <div><strong>{portionText(value.portions)}</strong><small>{weightText(value)}</small></div>
}

function CurrentRisk({data}) {
  return <section className="insights-card">
    <h2>Риск списания сейчас</h2>
    <p>Срок истекает сегодня или завтра · на {date(data.today)}, МСК</p>
    {data.at_risk.portions ? <>
      <Quantity value={data.at_risk} />
      {data.risk_items.map((row,i) => <div className="insights-line" key={i}>
        <div><strong>{row.name}</strong><small>{row.best_before === data.today ? 'Сегодня' : 'Завтра'}</small></div>
        <Quantity value={row} />
      </div>)}
    </> : <p>Нет остатков с таким сроком.</p>}
    <Link className="btn btn--ghost" to="/menu?ready=1">Что съесть</Link>
  </section>
}

function Report({data,onWeek}) {
  const {week,today} = data
  const {previous,next} = reportPeriod('week',week.start)
  const current = week.end >= today
  return <div className="insights meal-progress">
    <div className="insights-picker">
      <div className="insights-range">
        <button type="button" aria-label="Предыдущая неделя" disabled={previous < '1900-01-01'}
          onClick={() => onWeek(previous)}>‹</button>
        <strong>{date(week.start)} – {date(week.end)}</strong>
        <button type="button" aria-label="Следующая неделя" disabled={current}
          onClick={() => onWeek(next === reportPeriod('week',today).start ? '' : next)}>›</button>
      </div>
      {!current && <button type="button" onClick={() => onWeek('')}>К текущей неделе</button>}
    </div>
    <section className="insights-card">
      <h2>План готовки на неделю</h2>
      {week.planned ? <>
        <strong>Приготовлено {week.completed} из {week.planned}</strong>
        <progress aria-label="Приготовлено по плану" max={week.planned} value={week.completed} />
        <p>По дате в плане, с понедельника по воскресенье. Готовая еда без приготовления не входит.</p>
      </> : <p>На эту неделю блюда не запланированы.</p>}
      {current && <Link className="btn btn--ghost" to="/menu">Открыть план</Link>}
    </section>
    <section className="insights-card">
      <h2>Готовые блюда за неделю</h2>
      <p>По датам отметок семьи, МСК. Сверки остатка не учитываются.</p>
      <div className="insights-metrics">
        <div><h3>Съели</h3><Quantity value={data.eaten} /></div>
        <div><h3>Выбросили</h3><Quantity value={data.discarded} /></div>
      </div>
      {data.discarded.portions > 0 && <>
        <div className="insights-line">
          <h3>Оценка стоимости выброшенных порций</h3>
          <strong>{discardedCostText(data.discarded_cost)}</strong>
        </div>
        <p>Стоимость списанных ингредиентов × доля выброшенного веса в готовом блюде. В расходы на покупки повторно не входит.</p>
        {!!data.discarded_cost?.missing && <p>Для оценки нужны цены всех ингредиентов, вес блюда при готовке и вес выброшенных порций. Для еды, добавленной уже готовой, оценки нет.</p>}
      </>}
      <div className="insights-line">
        <h3>Из съеденного: в последний день срока или накануне</h3>
        <Quantity value={data.near_expiry} />
      </div>
      <p>Близость срока не означает, что блюдо выбросили бы.</p>
      {!!data.unknown_expiry && <p>Срок на момент еды неизвестен: {portionText(data.unknown_expiry)}.</p>}
      <div className="insights-line">
        <h3>По оценке семьи</h3>
        <Quantity value={data.saved_by_reminder} />
      </div>
      <p>Из порций с близким сроком только те, для которых отметили «Без напоминания пришлось бы выбросить». Это не доказанная экономия.</p>
    </section>
    {current && <CurrentRisk data={data} />}
  </div>
}

export function MealProgress({groupId}) {
  const [day,setDay] = useState('')
  const [result,setResult] = useState(null)
  const [revision,setRevision] = useState(0)
  const reload = useCallback(() => setRevision(n => n + 1),[])
  usePurchaseChanged(reload)
  useEffect(() => {
    let today = reportToday()
    const timer = setInterval(() => {
      const now = reportToday()
      if (now !== today) {
        today = now
        reload()
      }
    },60000)
    window.addEventListener('focus',reload)
    return () => {
      clearInterval(timer)
      window.removeEventListener('focus',reload)
    }
  },[reload])
  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    const query = day ? '?day=' + day : ''
    request('/groups/' + groupId + '/insights/meals' + query,{signal}).then(data => {
      if (signal.aborted) return
      if (data.group_id !== groupId) throw new Error('Проверьте выбранную семью')
      setResult({data,day,revision})
    }).catch(error => {
      if (!signal.aborted) setResult({error:error.message,day,revision})
    })
    return () => controller.abort()
  },[groupId,day,revision])
  if (result?.day !== day || result.revision !== revision) return <PageState loading title="Считаем порции…" />
  if (!result.data) return <PageState title="Не удалось загрузить отчёт" detail={result.error} onRetry={reload} />
  return <Report data={result.data} onWeek={setDay} />
}
