import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { changeText, costText, money, purchaseComparison, reportRange, reportToday } from '../lib/insights.js'
import { MonthlyBudget } from './MonthlyBudget.jsx'
import { PageState } from './PageState.jsx'
import '../styles/insights.css'

const metrics = [
  ['spending','Расходы семьи'],
  ['food','Домашнее питание'],
  ['waste','Выброшено'],
]
const date = iso => iso.split('-').reverse().join('.')
const dates = ({start,end}) => start === end ? date(start) : date(start) + ' – ' + date(end)

function PeriodPicker({mode,anchor,today,period,onSelect}) {
  const month = mode === 'month'
  const [input,setInput] = useState(month ? anchor.slice(0,7) : anchor)
  function change(value) {
    setInput(value)
    const day = month ? value + '-01' : value
    if (day >= '1900-01-01' && day <= today && reportRange(mode,day,today)) onSelect(mode,day)
  }
  const previous = period.previous
  const next = period.next
  return <div className="insights-picker">
    <div className="insights-modes" role="group" aria-label="Период отчёта">
      <button type="button" aria-pressed={month} onClick={() => onSelect('month',today)}>Месяц</button>
      <button type="button" aria-pressed={!month} onClick={() => onSelect('week',today)}>Неделя</button>
    </div>
    <div className="insights-range">
      <button type="button" aria-label={month ? 'Предыдущий месяц' : 'Предыдущая неделя'}
        disabled={previous < '1900-01-01'} onClick={() => onSelect(mode,previous)}>‹</button>
      <label>{month ? 'Месяц расходов' : 'Любой день недели'}
        <input type={month ? 'month' : 'date'} value={input}
          min={month ? '1900-01' : '1900-01-01'} max={month ? today.slice(0,7) : today}
          onChange={e => change(e.target.value)} onBlur={() => setInput(month ? anchor.slice(0,7) : anchor)} />
      </label>
      <button type="button" aria-label={month ? 'Следующий месяц' : 'Следующая неделя'}
        disabled={next > today} onClick={() => onSelect(mode,next)}>›</button>
    </div>
  </div>
}

function Cost({metric}) {
  return <div>
    <strong>{costText(metric)}</strong>
    {!!metric.missing && <small className="insights-caution">Без цены: {metric.missing}</small>}
  </div>
}

function Summary({data,mode}) {
  return <section className="insights-card insights-summary">
    <h2>{mode === 'week' ? 'Недельный отчёт' : 'Отчёт за месяц'}</h2>
    <p>{dates(data)} · по датам записей, МСК</p>
    <div className="insights-metrics">
      {metrics.map(([key,title]) => <div key={key}>
        <h3>{title}</h3>
        <Cost metric={data[key]} />
      </div>)}
    </div>
    <p>Расходы семьи включают покупки и продукты, добавленные вручную. Стоимость съеденного и выброшенного рассчитана по цене и доле каждой партии. Эти суммы не прибавляются к покупкам.</p>
    <small>Домашнее питание включает расход на блюда и отдельно отмеченное потребление. Отменённые операции не учитываются.</small>
  </section>
}

function Comparison({data}) {
  return <section className="insights-card">
    <h3>Сравнение с предыдущим периодом</h3>
    <p>{dates(data.previous)} · столько же дней</p>
    {metrics.map(([key,title]) => <div className="insights-line" key={key}>
      <span>{title}<small>Было: {costText(data.previous[key])}</small></span>
      <strong>{changeText(data[key],data.previous[key],data.change[key])}</strong>
    </div>)}
    <small>Разница относится только к записям семьи. Она не показывает, почему изменилась сумма.</small>
  </section>
}

function Categories({data}) {
  const total = data.spending.amount
  return <section className="insights-card">
    <h3>Расходы по категориям</h3>
    {!data.categories.length && <p>За эти даты поступлений нет.</p>}
    {!!data.categories.length && <small>Доли рассчитаны только по известным ценам.</small>}
    {data.categories.map((row,i) => <div className="insights-item" key={i}>
      <div className="insights-line"><span>{row.name}</span><Cost metric={row} /></div>
      {total > 0 && row.amount != null && <progress value={Math.min(row.amount,total)} max={total}
        aria-label={'Доля расходов: ' + row.name} />}
    </div>)}
  </section>
}

function Prices({rows}) {
  return <section className="insights-card">
    <h3>Динамика цен</h3>
    {!rows.length ? <p>Нет сопоставимых цен за период.</p> :
      <small>Средняя цена за день с учётом количества. Раскройте продукт, чтобы увидеть все даты.</small>}
    {rows.map(({name,unit,points},i) => {
      if (!points.length) return null
      const first = points[0]
      const last = points[points.length-1]
      const high = Math.max(...points.map(p => p.price))
      return <details className="insights-item" key={i}>
        <summary>{name} · за {unit}
          <small>{points.length > 1 ? money(first.price) + ' → ' + money(last.price) :
            money(first.price) + ' · одна дата'}</small>
        </summary>
        {points.map(p => <div className="insights-point" key={p.date}>
          <span>{date(p.date)}</span>
          {high > 0 && <progress aria-hidden="true" value={p.price} max={high} />}
          <b>{money(p.price)}</b>
        </div>)}
      </details>
    })}
  </section>
}

function Losses({rows}) {
  return <section className="insights-card">
    <h3>Что выбросили</h3>
    {!rows.length && <p>За период нет записей о выброшенных продуктах.</p>}
    {rows.map((row,i) => <div className="insights-line" key={i}>
      <span>{row.name}<small>{row.quantity.toLocaleString('ru-RU',{maximumFractionDigits:6})} {row.unit}</small></span>
      <Cost metric={row} />
    </div>)}
  </section>
}

function Purchases({rows}) {
  return <section className="insights-card">
    <h3>Закупки: план и факт</h3>
    {!rows.length ? <p>Нет закупок с фактическими покупками за период.</p> :
      <small>План взят из утверждённых списков. Отсутствие плана не означает нулевое количество.</small>}
    {rows.map((row,i) => <div className="insights-item" key={i}>
      <small>Закупка №{row.cycle_id}</small>
      <strong>{row.name}</strong>
      {row.replaced && <small>Вместо: {row.replaced}</small>}
      <p>{purchaseComparison(row)}</p>
    </div>)}
  </section>
}

function Weeks({rows}) {
  return <section className="insights-card">
    <h3>Итоги по неделям</h3>
    <small>С понедельника по воскресенье, только в пределах отчёта.</small>
    {rows.map(row => <details className="insights-item" key={row.start}>
      <summary>{dates(row)}<small>Расходы: {costText(row.spending)}</small></summary>
      {metrics.map(([key,title]) => <div className="insights-line" key={key}>
        <span>{title}</span><Cost metric={row[key]} />
      </div>)}
    </details>)}
  </section>
}

function Report({groupId,mode,start,end}) {
  const [data,setData] = useState(null)
  const [error,setError] = useState('')
  const [revision,refresh] = useState(0)
  function reload() { setError(''); setData(null); refresh(n => n + 1) }
  usePurchaseChanged(reload)
  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    request('/groups/' + groupId + '/insights?' + new URLSearchParams({start,end}),{signal})
      .then(report => { if (!signal.aborted) setData(report) })
      .catch(e => { if (!signal.aborted) setError(e.message) })
    return () => controller.abort()
  },[groupId,start,end,revision])
  if (error) return <PageState title="Не удалось загрузить отчёт" detail={error} onRetry={reload} />
  if (!data) return <PageState loading title="Считаем расходы семьи…" />
  return <>
    <Summary data={data} mode={mode} />
    {mode === 'month' && <MonthlyBudget groupId={groupId} month={start.slice(0,7)}
      spent={data.spending.amount} incomplete={data.spending.missing > 0} />}
    <div className="insights-grid">
      <Comparison data={data} />
      <Categories data={data} />
      {mode === 'month' && <Weeks rows={data.weeks} />}
      <Losses rows={data.wasted} />
      <Prices rows={data.prices} />
      <Purchases rows={data.plan} />
    </div>
  </>
}

export function InsightsView({groupId}) {
  const today = reportToday()
  const [{mode,anchor},select] = useState({mode:'month',anchor:today})
  const period = reportRange(mode,anchor,today)
  return <section className="insights" aria-label="Расходы семьи">
    <PeriodPicker key={mode + anchor} {...{mode,anchor,today,period}}
      onSelect={(mode,anchor) => select({mode,anchor})} />
    <Report key={[groupId,mode,period.start,period.end].join(':')}
      groupId={groupId} mode={mode} start={period.start} end={period.end} />
  </section>
}
