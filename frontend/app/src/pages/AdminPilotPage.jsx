import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { waves, review } from '../lib/pilotReview.js'
import { PilotIntervals } from '../components/PilotIntervals.jsx'
import { PilotRecruitment } from '../components/PilotRecruitment.jsx'
import { PilotReceipts } from '../components/PilotReceipts.jsx'
import { request } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AdminShell } from '../components/AdminShell.jsx'
import '../styles/pilot.css'

const stages = [
  ['started', 'Вошли в исследование'],
  ['plan_created', 'Составили план'],
  ['stock_reviewed', 'Сверили запасы'],
  ['list_approved', 'Проверили список'],
  ['purchase_recorded', 'Записали покупку'],
  ['cycle_completed', 'Подтвердили основную закупку'],
]
const outcomes = [
  ['n0', 'N0 · Первое окно закрыто'],
  ['n1', 'N1 · Первая закупка в срок'],
  ['n2', 'N2 · Самостоятельный повтор в срок'],
  ['pending_first', 'Открыто первых окон'],
  ['pending_second', 'Открыто вторых окон'],
  ['unknown_second', 'Повтор требует сверки'],
]

export function Cohort({ data, owner = false }) {
  return <section className="pilot-card">
    <h2>{waves[data.wave] ?? data.wave}</h2>
    <p className="pilot-note">Сборка: {data.build} · Согласие: {data.version}</p>
    <p>Отозвали согласие после старта: <strong>{data.withdrawn_started ?? 'Нет данных'}</strong>. В воронку ниже они не входят.</p>
    {data.withdrawn_started > 0 && <p className="pilot-warning" role="alert">
      Нужна ручная сверка состава волны и допустимости итогового расчёта. Заменять семьи нельзя.
    </p>}
    <h3>Семьи по этапам</h3>
    <ol className="pilot-stages">
      {stages.map(([key, title]) => <li key={key}>
        <div><span>{title}</span><strong>{data[key] ?? 'Нет данных'}</strong></div>
        {data.started > 0 && data[key] != null &&
          <progress aria-label={title} value={data[key]} max={data.started} />}
      </li>)}
    </ol>
    <h3>Окна наблюдения</h3>
    <dl className="pilot-counts">{outcomes.map(([key, title]) =>
      <div key={key}><dt>{title}</dt><dd>{data[key] ?? 'Нет данных'}</dd></div>)}
    </dl>
    <p className="pilot-note">Первое окно длится 168 часов от входа, второе отсчитывается 336 часов от первой закупки. Открытое окно не означает неудачу.</p>
    <PilotIntervals data={data} owner={owner} />
    {review(data).length > 0 && <div className="pilot-warning">
      <h3>Ручная сверка</h3>
      <ul>{review(data).map(task => <li key={task}>{task}</li>)}</ul>
      <p className="pilot-note">Решение фиксируется в протоколе, не в событиях семьи.</p>
    </div>}
  </section>
}

export default function AdminPilotPage() {
  const { user } = useAuth()
  const [cohorts, setCohorts] = useState(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [params, setParams] = useSearchParams()
  const fields = [['wave','Волна'], ['build','Сборка'], ['version','Версия согласия']]
  const manual = params.get('review') === '1'
  function select(key, value) {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, {replace:true})
  }

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/admin/pilot', { signal }).then(data => {
      if (!signal.aborted) setCohorts(data.cohorts)
    }).catch(err => {
      if (!signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [refresh])

  const rows = cohorts?.filter(row => fields.every(([key]) => !params.get(key) || row[key] === params.get(key))
    && (!manual || review(row).length > 0))
  const loading = !cohorts && !error
  return <AdminShell title="Пилот">
    {user.is_admin === true && user.admin_role === 'owner' && Number.isSafeInteger(user.id) &&
      <>
        <PilotRecruitment key={'recruit-' + user.id} />
        <PilotReceipts key={'receipts-' + user.id} />
      </>}
    <div className="pilot-card">
      <h2>Воронка по волнам</h2>
      {user.admin_role === 'analyst' && (
        <p className="pilot-note">Группы менее 5 семей со стартом скрыты.</p>
      )}
      <p>Каждая семья учитывается один раз на этапе. Этапы связаны по позиции из меню до покупки. Волны и версии показаны отдельно.</p>
      <p className="pilot-note">Это контроль сбора данных, а не итоговая оценка гипотез.</p>
      <div className="pilot-filters">{fields.map(([key,label]) => <label key={key}>{label}
        <select className="field__input" value={params.get(key) || ''} onChange={e => select(key,e.target.value)}>
          <option value="">Все</option>
          {[...new Set(cohorts?.map(row => row[key]))].map(id =>
            <option key={id} value={id}>{key === 'wave' ? waves[id] : id}</option>)}
        </select>
      </label>)}</div>
      <label className="pilot-check"><input type="checkbox" checked={manual}
        onChange={e => select('review',e.target.checked ? '1' : '')} />Только группы для ручной сверки</label>
      {params.size > 0 && <button className="btn btn--link" onClick={() => setParams({})}>Сбросить фильтры</button>}
      <button className="btn btn--ghost" type="button" disabled={loading} onClick={() => {
        setCohorts(null)
        setError('')
        setRefresh(n => n + 1)
      }}>{error ? 'Повторить' : 'Обновить данные'}</button>
      {loading && <p role="status">Загружаем воронку…</p>}
      {error && <p role="alert">{error}</p>}
      {rows?.length === 0 && <p role="status">Нет данных по выбранным фильтрам.</p>}
    </div>
    {rows?.map(row => <Cohort key={JSON.stringify([row.wave, row.build, row.version])} data={row}
      owner={user.is_admin === true && user.admin_role === 'owner'} />)}
  </AdminShell>
}
