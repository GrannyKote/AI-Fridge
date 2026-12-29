import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { AdminShell } from '../components/AdminShell.jsx'
import '../styles/adminHealth.css'

const categories = {
  exception: 'Сервер: исключения',
  http_5xx: 'Сервер: ответы 5xx',
  runtime: 'Клиент: выполнение кода',
  rejection: 'Клиент: асинхронные операции',
  render: 'Клиент: отображение',
}
const missing = 'Нет данных'
const formatter = new Intl.DateTimeFormat('ru-RU', {
  dateStyle: 'short', timeStyle: 'medium', timeZone: 'Europe/Moscow',
})
function time(at) {
  return typeof at === 'string' && Number.isFinite(Date.parse(at))
    ? formatter.format(new Date(at)) + ' МСК' : missing
}
function count(value) {
  return Number.isSafeInteger(value) && value >= 0 ? value : missing
}

function Result({ title, item }) {
  const failed = item?.status === 'failed'
  const known = failed || item?.status === 'ok'
  return <div>
    <dt>{title}</dt>
    <dd className={failed ? 'health-failed' : undefined}>
      {known ? (failed ? 'Ошибка' : 'Успешно') : missing}
      {known && <small>{time(item.at)}</small>}
    </dd>
  </div>
}

export function HealthReport({ data }) {
  const sending = data.push_enabled && data.push_send_enabled
  return <div className="health-report">
    <section>
      <h2>Проверка сервиса</h2>
      <dl>
        <div><dt>API</dt><dd>{data.api === 'ok' ? 'Доступен' : missing}
          <small>{time(data.checked_at)}</small></dd></div>
        <Result title="Резервная копия" item={data.backup} />
        <Result title="Контрольное восстановление" item={data.restore} />
      </dl>
      <p>Показаны последние зарегистрированные результаты. Если записи нет, проверьте задачу вручную.</p>
    </section>
    <section>
      <h2>Push-уведомления</h2>
      <dl>
        <div><dt>Отправка в настройках</dt><dd>{sending ? 'Разрешена' :
          data.push_enabled === false || data.push_send_enabled === false ? 'Выключена' : missing}</dd></div>
        <Result title="Последний запуск отправки" item={data.push} />
        {data.push && <>
          <div><dt>Принято провайдером</dt><dd>{count(data.push.accepted)}</dd></div>
          <div><dt>Ошибок отправки</dt><dd>{count(data.push.failed)}</dd></div>
          <div><dt>Удалено подписок</dt><dd>{count(data.push.removed)}</dd></div>
        </>}
      </dl>
      <p>Приём провайдером не подтверждает доставку на устройство.</p>
    </section>
    <section>
      <h2>Ошибки по категориям</h2>
      <p>Только текущий процесс API. Начало отсчёта: {time(data.errors_since)}.</p>
      <dl>{Object.entries(categories).map(([key, title]) => (
        <div key={key}><dt>{title}</dt>
          <dd>{data.errors?.[key] === 999999 ? '999 999+' : count(data.errors?.[key])}</dd>
        </div>
      ))}</dl>
    </section>
  </div>
}

export default function AdminHealthPage() {
  const [version, setVersion] = useState(0)
  const [result, setResult] = useState(null)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/admin/health', { signal }).then(
      data => { if (!signal.aborted) setResult({ data }) },
      () => { if (!signal.aborted) setResult({ failed: true }) },
    )
    return () => controller.abort()
  }, [version])
  return <AdminShell title="Состояние сервиса">
    <button type="button" className="health-refresh" disabled={!result}
      onClick={() => { setResult(null); setVersion(v => v + 1) }}>
      {result ? 'Обновить' : 'Проверяем…'}
    </button>
    {result?.failed && <p role="alert">Не удалось получить состояние сервиса. Повторите проверку.</p>}
    {result?.data && <HealthReport data={result.data} />}
  </AdminShell>
}
