import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { waves } from '../lib/pilotReview.js'
import '../styles/pilotRecruitment.css'

const success = {
  plan: 'План набора зафиксирован.',
  pause: 'Новые назначения приостановлены.',
  resume: 'Пауза снята.',
  assign: 'Профиль назначен. Согласие и старт остаются за семьёй.',
}

function recruitmentError(err) {
  if (err.status === 403) return 'Управление набором доступно только владельцу.'
  const detail = typeof err.detail === 'string' ? err.detail : ''
  if (err.status === 409) return 'Конфликт или устаревшие данные. ' + detail +
    ' Обновите набор и повторите проверку.'
  if (err.status === 422) return detail || 'Проверьте введённые данные и обновите набор.'
  return 'Не удалось подтвердить состояние набора. Обновите данные перед повторной попыткой.'
}

export function RecruitmentError({ error }) {
  return <p className="pilot-warning" role="alert">{recruitmentError(error)}</p>
}

export function PilotRecruitment() {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/admin/pilot/status', { signal }).then(data => {
      if (!signal.aborted) setStatus(data)
    }).catch(err => {
      if (!signal.aborted) setError(err)
    })
    return () => controller.abort()
  }, [refresh])

  async function submit(action, fields) {
    if (busy) return
    setBusy(true)
    setNotice('')
    try {
      const data = await request('/admin/pilot/' + action, {
        method: 'POST', body: { revision: status.revision, ...fields },
      })
      if (action === 'check') return data
      setStatus(data)
      setNotice(success[action])
    } catch (err) {
      // Не повторяем запись: даже при потере ответа она могла пройти.
      setStatus(null)
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  const loading = !status && !error
  return <section className="pilot-card pilot-recruit">
    <div className="pilot-recruit__header">
      <h2>Набор в текущую волну</h2>
      <button type="button" className="btn btn--link" disabled={loading || busy} onClick={() => {
        setStatus(null)
        setNotice('')
        setError(null)
        setRefresh(n => n + 1)
      }}>Обновить набор</button>
    </div>
    {loading && <p role="status">Загружаем план набора…</p>}
    {error && <RecruitmentError error={error} />}
    {busy && <p role="status">Выполняем запрос…</p>}
    {notice && <p role="status">{notice}</p>}
    {status && <RecruitmentControls key={status.revision} status={status} busy={busy} submit={submit} />}
  </section>
}

export function RecruitmentControls({ status, busy, submit }) {
  const { current, plan, writable, revision } = status
  if (!current) return <p>Текущая волна не настроена. Назначения недоступны.</p>
  const enabled = current.wave === 'dry_run' && writable === true && !!revision
  const full = plan && plan.assigned >= plan.target_n
  return <>
    <p><strong>{waves[current.wave] ?? current.wave}</strong> · Сборка: {current.build} · Согласие: {current.version}</p>
    {plan && <>
      <dl className="pilot-counts">
        <div><dt>План (N)</dt><dd>{plan.target_n}</dd></div>
        <div><dt>Назначено по плану</dt><dd>{plan.assigned}</dd></div>
        <div><dt>Свободно мест</dt><dd>{Math.max(0, plan.target_n - plan.assigned)}</dd></div>
      </dl>
      <p className="pilot-note">Учтены только назначения после фиксации плана. Отзыв согласия не освобождает место.</p>
      {full && <p>Все места заняты. Новые назначения недоступны.</p>}
      {plan.paused && <p>Назначения на паузе. Ранее выданные профили сохраняются.</p>}
    </>}
    {!enabled ? <p className="pilot-warning">Только просмотр. {current.wave === 'dry_run'
      ? 'Проверьте настройки и версию условий участия перед продолжением.'
      : 'Управление доступно лишь при включённом внутреннем прогоне (dry_run).'}</p>
      : !plan ? <PlanForm busy={busy} submit={submit} />
        : <>
          <button type="button" className="btn btn--ghost" disabled={busy}
            onClick={() => submit(plan.paused ? 'resume' : 'pause')}>
            {plan.paused ? 'Снять паузу' : 'Приостановить назначения'}
          </button>
          {!plan.paused && !full && <GroupForm busy={busy} submit={submit} />}
        </>}
  </>
}

function PlanForm({ busy, submit }) {
  const [value, setValue] = useState('')
  const valid = /^[1-9]\d*$/.test(value) && Number(value) <= 10000
  return <div className="pilot-actions">
    <label>План набора (N), от 1 до 10 000
      <input className="field__input" inputMode="numeric" value={value} disabled={busy}
        onChange={e => setValue(e.target.value)} />
    </label>
    <p className="pilot-note">После фиксации изменить N нельзя. Фильтры воронки не влияют на выбор волны.</p>
    <button type="button" className="btn btn--primary" disabled={!valid || busy}
      onClick={() => submit('plan', { target_n: Number(value) })}>
      {valid ? 'Зафиксировать N = ' + value : 'Зафиксировать план'}
    </button>
  </div>
}

function GroupForm({ busy, submit }) {
  const [value, setValue] = useState('')
  const [check, setCheck] = useState(null)
  const groupId = Number(value)
  const valid = /^[1-9]\d*$/.test(value) && groupId <= 2147483647
  return <div className="pilot-actions">
    <h3>Назначение профиля</h3>
    <p className="pilot-note">Назначение не заменяет согласие семьи и не запускает пилот.</p>
    <div className="pilot-recruit__check">
      <label>ID группы (group_id)
        <input className="field__input" inputMode="numeric" autoComplete="off" disabled={busy}
          value={value} onChange={e => {
            setValue(e.target.value)
            setCheck(null)
          }} />
      </label>
      <button type="button" className="btn btn--ghost" disabled={busy || !valid} onClick={async () => {
        setCheck(null)
        setCheck(await submit('check', { group_id: groupId }))
      }}>Проверить группу</button>
    </div>
    {value && !valid && <p role="alert">Введите номер группы от 1 до 2147483647 без пробелов и ведущих нулей.</p>}
    {check && <Screening check={check} groupId={groupId} busy={busy} submit={submit} />}
  </div>
}

export function Screening({ check, groupId, busy, submit }) {
  const [confirmed, setConfirmed] = useState(false)
  if (check.eligible !== true) return <p className="pilot-warning" role="alert">
    Назначение недоступно. {check.reason}
  </p>
  return <>
    <p role="status">Группа № {groupId} прошла проверку. Исследовательский профиль заменит обычный пробный доступ.</p>
    <label className="pilot-check">
      <input type="checkbox" checked={confirmed} disabled={busy} onChange={e => setConfirmed(e.target.checked)} />
      Подтверждаю, что проверены критерии отбора, отсутствие дублей и полномочия оператора.
    </label>
    <button type="button" className="btn btn--primary" disabled={busy || !confirmed}
      onClick={() => submit('assign', { group_id: groupId, confirm_screening: true })}>
      Назначить профиль группе № {groupId}
    </button>
  </>
}
