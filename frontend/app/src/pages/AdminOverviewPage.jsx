import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { request } from '../api/client.js'
import { AdminShell } from '../components/AdminShell.jsx'
import { review, waves } from '../lib/pilotReview.js'
import '../styles/pilot.css'

const filters = [['overdue','Просрочено'],['urgent','Срочные'],['unanswered','Без ответа'],['unassigned','Без назначения']]
const jobs = [['backup','Резервная копия'],['restore','Контрольное восстановление'],['push','Отправка уведомлений']]
const time = value => new Date(value).toLocaleString('ru-RU', {timeZone:'Europe/Moscow',dateStyle:'short',timeStyle:'short'}) + ' МСК'
const query = ({wave,build,version}) => new URLSearchParams({wave,build,version}).toString()

export function Overview({ data }) {
  const { current, support, health, cohorts } = data
  const flagged = cohorts.filter(row => review(row).length)
  const active = current && cohorts.find(row => query(row) === query(current))
  return <>
    <section className="overview-mode">
      <div><strong>{current ? waves[current.wave] : 'Наблюдение выключено'}</strong>
        {current && <p>Сборка {current.build} · Согласие {current.version}</p>}</div>
      <span>Обновлено {time(health.checked_at)}</span>
    </section>
    <section className="pilot-card">
      <h2>Обращения в работе</h2>
      <div className="overview-counts">
        {filters.map(([id,label]) => <Link key={id} to={'/admin/feedback?filter=' + id}>
          <strong className={support[id] && ['overdue','urgent'].includes(id) ? 'is-urgent' : ''}>{support[id] ?? 'Нет данных'}</strong>
          {label}
        </Link>)}
      </div>
      <Link to="/admin/feedback?filter=open">Все открытые обращения: {support.open}</Link>
    </section>
    <div className="overview-columns">
      <section className="pilot-card">
        <h2>Путь семьи</h2>
        {active ? <dl className="pilot-counts">
          {[['started','Вошли'],['plan_created','Составили план'],['stock_reviewed','Сверили запасы'],
            ['list_approved','Проверили список'],['purchase_recorded','Записали покупку'],
            ['cycle_completed','Подтвердили закупку'],['n2','Самостоятельный повтор в срок']].map(([key,title]) =>
              <div key={key}><dt>{title}</dt><dd>{active[key]}</dd></div>)}
        </dl> : <p>Нет данных по текущей волне.</p>}
        <Link to={current ? '/admin/pilot?' + query(current) : '/admin/pilot'}>Открыть воронку и фильтры</Link>
        <h3>Ручная сверка</h3>
        {cohorts.length ? <Link to="/admin/pilot?review=1">Групп для проверки: {flagged.length}</Link>
          : <p className="pilot-note">Нет данных. После старта здесь появятся группы с пропущенными событиями, отзывами согласия или спорными повторами.</p>}
        {flagged.map(row => <Link key={query(row)} to={'/admin/pilot?' + query(row)}>
          {waves[row.wave]} · {row.build} · {row.version}: {review(row)[0]}</Link>)}
      </section>
      <section className="pilot-card">
        <h2>Состояние сервиса</h2>
        <dl className="pilot-counts">
          <div><dt>API</dt><dd>{health.api === 'ok' ? 'Доступен' : 'Нет данных'}</dd></div>
          {jobs.map(([key,title]) => <div key={key}><dt>{title}</dt><dd>{!health[key] ? 'Нет данных' :
            <>{health[key].status === 'ok' ? 'Успешно' : 'Ошибка'}<br /><small>{time(health[key].at)}</small></>}</dd></div>)}
        </dl>
        <p>Ошибки процесса API: {health.errors.exception + health.errors.http_5xx}</p>
        <p className="pilot-note">С {time(health.errors_since)}. Если результата проверки нет, уточните его у оператора.</p>
        <Link to="/admin/health">Проверки и категории ошибок</Link>
      </section>
    </div>
  </>
}

export default function AdminOverviewPage() {
  const [refresh,setRefresh] = useState(0)
  const [result,setResult] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/admin/overview', {signal}).then(
      data => { if (!signal.aborted) setResult({data}) },
      () => { if (!signal.aborted) setResult({error:true}) })
    return () => controller.abort()
  },[refresh])
  return <AdminShell title="Обзор">
    {!result && <p role="status">Загружаем обзор…</p>}
    {result?.error && <p role="alert">Не удалось загрузить обзор. Проверьте подключение и права доступа.</p>}
    {result?.data && <Overview data={result.data} />}
    <button className="btn btn--ghost" disabled={!result} onClick={() => {
      setResult(null); setRefresh(n => n + 1)
    }}>{result?.error ? 'Повторить' : 'Обновить обзор'}</button>
  </AdminShell>
}
