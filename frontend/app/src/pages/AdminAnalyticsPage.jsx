import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { AdminShell } from '../components/AdminShell.jsx'
import '../styles/pilot.css'

const waves = { preliminary: 'Предварительная волна', main: 'Основная волна' }
const counts = [
  ['started', 'Начали наблюдение'],
  ['active_7d', 'Активны за 7 суток'],
  ['active_30d', 'Активны за 30 суток'],
  ['repeat_30d', 'Повтор за 30 суток'],
]
const gaps = [
  ['ocr_errors', 'Ошибки распознавания', 'missing_verified_reference',
    'Нет пар «результат распознавания и проверенный эталон».'],
  ['corrections', 'Доля исправлений', 'missing_before_after',
    'Не связаны исходное предложение и подтверждённое значение.'],
  ['forecast_quality', 'Качество прогноза', 'missing_forecast_outcome',
    'Не сохранена пара «прогноз на дату и последующий факт».'],
]

export function AnalyticsReport({ data }) {
  const rows = data.cohorts.filter(row => Object.hasOwn(waves, row.wave))
  return <>
    <section className="pilot-card">
      <h2>Активность семей</h2>
      <p>Рабочие определения, ещё не утверждены. На {new Date(data.as_of).toLocaleString('ru-RU',
        { timeZone: 'Europe/Moscow' })} МСК.</p>
      <p>Активность: семья составила план, сверила запасы, проверила список, записала покупку
        или подтвердила цикл. Каждая семья считается один раз за период.</p>
      <p>Повтор: активность минимум в две разные даты по Москве за 30 суток.
        Это не N2: второй самостоятельный цикл не требуется.</p>
      <p className="pilot-note">Только реальные семьи с действующим согласием, без тестовых прогонов.
        Аналитику видны когорты от 5 стартовавших семей. За пределами наблюдения события не собираются.</p>
      {!rows.length && <p role="status">Нет данных по доступным когортам.</p>}
    </section>
    {rows.map(row => <section key={JSON.stringify([row.wave, row.build, row.version])} className="pilot-card">
      <h2>{waves[row.wave]}</h2>
      <p className="pilot-note">Сборка: {row.build} · Согласие: {row.version}</p>
      <dl className="pilot-counts">
        {counts.map(([key, label]) => <div key={key}>
          <dt>{label}</dt><dd>{Number.isSafeInteger(row[key]) ? row[key] : 'Нет данных'}</dd>
        </div>)}
      </dl>
    </section>)}
    <section className="pilot-card">
      <h2>Что пока нельзя измерить</h2>
      {gaps.map(([key, title, code, reason]) => <div key={key}>
        <h3>{title}</h3>
        <p>Нет данных. {data.unavailable?.[key] === code ? reason : 'Источник не подтверждён.'}</p>
      </div>)}
    </section>
  </>
}

export default function AdminAnalyticsPage() {
  const [refresh, setRefresh] = useState(0)
  const [result, setResult] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/admin/analytics', { signal }).then(
      data => { if (!signal.aborted) setResult({ data }) },
      () => { if (!signal.aborted) setResult({ failed: true }) },
    )
    return () => controller.abort()
  }, [refresh])

  return <AdminShell title="Продуктовая аналитика">
    <button className="btn btn--ghost" type="button" disabled={!result}
      onClick={() => { setResult(null); setRefresh(n => n + 1) }}>
      {result ? 'Обновить данные' : 'Загружаем показатели…'}
    </button>
    {result?.failed && <p role="alert">Не удалось загрузить показатели. Повторите запрос.</p>}
    {result?.data && <AnalyticsReport data={result.data} />}
  </AdminShell>
}
