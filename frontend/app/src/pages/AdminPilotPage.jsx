import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { AdminShell } from '../components/AdminShell.jsx'
import '../styles/pilot.css'

const waves = { dry_run: 'Внутренний прогон', preliminary: 'Предварительная волна', main: 'Основная волна' }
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

export function Cohort({ data }) {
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
  </section>
}

export default function AdminPilotPage() {
  const { user } = useAuth()
  const [cohorts, setCohorts] = useState(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [wave, setWave] = useState('')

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

  const rows = cohorts?.filter(row => !wave || row.wave === wave)
  const loading = !cohorts && !error
  return <AdminShell title="Пилот">
    <div className="pilot-card">
      {user.admin_role === 'analyst' && (
        <p className="pilot-note">Группы менее 5 семей со стартом скрыты.</p>
      )}
      <p>Каждая семья учитывается один раз на этапе. Этапы связаны по позиции из меню до покупки. Волны и версии показаны отдельно.</p>
      <p className="pilot-note">Это контроль сбора данных, а не итоговая оценка гипотез.</p>
      <label>Волна
        <select value={wave} onChange={e => setWave(e.target.value)}>
          <option value="">Все волны</option>
          {Object.entries(waves).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <button className="btn btn--ghost" type="button" disabled={loading} onClick={() => {
        setCohorts(null)
        setError('')
        setRefresh(n => n + 1)
      }}>{error ? 'Повторить' : 'Обновить данные'}</button>
      {loading && <p role="status">Загружаем воронку…</p>}
      {error && <p role="alert">{error}</p>}
      {rows?.length === 0 && <p role="status">Нет данных для выбранной волны.</p>}
    </div>
    {rows?.map(row => <Cohort key={JSON.stringify([row.wave, row.build, row.version])} data={row} />)}
  </AdminShell>
}
