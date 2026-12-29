import { useEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { canWithdraw, hasTerms, helpOptions, pilotGroup, pilotPayload, submitPilot } from '../lib/pilot.js'
import '../styles/pilot.css'

const dateTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone:'Europe/Moscow', dateStyle:'medium', timeStyle:'short',
})

function Check({checked, onChange, children}) {
  return <label className="pilot-check">
    <input type="checkbox" checked={checked} onChange={e => onChange(e.target.checked)} />
    <span>{children}</span>
  </label>
}

function Invitation({data, run}) {
  const [eligible, setEligible] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const [declined, setDeclined] = useState(false)
  const input = {eligible, accepted, version:data.version, terms_digest:data.terms_digest}
  if (declined) return <>
    <p role="status">Участие не начато. Отказ не отправлен в журнал исследования.</p>
    <button type="button" className="btn btn--ghost" onClick={() => setDeclined(false)}>Вернуться к приглашению</button>
  </>
  if (!hasTerms(data))
    return <p>Условия приглашения пока недоступны. Участие не начато.</p>
  return <>
    <h3>Условия приглашения · {data.version}</h3>
    <p className="pilot-terms">{data.terms}</p>
    <Check checked={eligible} onChange={setEligible}>
      Мне исполнилось 18 лет. Я прошёл проверку условий участия и представляю только свою семью.
    </Check>
    <Check checked={accepted} onChange={setAccepted}>
      Я прочитал условия версии {data.version} и добровольно соглашаюсь на участие. Могу отозвать согласие в настройках.
    </Check>
    <button type="button" className="btn btn--primary" disabled={!pilotPayload(data, 'consent', input)}
      onClick={() => run('consent', input)}>Дать согласие</button>
    <button type="button" className="btn btn--ghost" onClick={() => {
      setEligible(false)
      setAccepted(false)
      setDeclined(true)
    }}>Не участвовать</button>
  </>
}

function Cycle({data, cycle, run}) {
  const [main, setMain] = useState(false)
  const [newPlan, setNewPlan] = useState(false)
  const [assistance, setAssistance] = useState('')
  const input = {cycle_id:cycle.cycle_id, new_plan:newPlan, confirmed_main:main, assistance}
  return <section className="pilot-cycle">
    <h3>Закупка №{cycle.cycle_id}</h3>
    {cycle.confirmed ? <p>Основная закупка подтверждена.</p>
      : cycle.can_confirm !== true ? <p>{cycle.reason || 'Пока нет оснований для подтверждения.'}</p>
      : <>
        <Check checked={newPlan} onChange={setNewPlan}>Это новый план блюд с учётом запасов и проверенным списком.</Check>
        <Check checked={main} onChange={setMain}>Основная закупка состоялась. Это не частичная покупка, не исправление и не дозаказ.</Check>
        <fieldset className="pilot-actions">
          <legend>Помощь команды при этой закупке</legend>
          {helpOptions.map(([value, label]) => <label key={value} className="pilot-check">
            <input type="radio" name={'pilot-help-' + cycle.cycle_id} value={value}
              checked={assistance === value} onChange={() => setAssistance(value)} />
            <span>{label}</span>
          </label>)}
        </fieldset>
        <button className="btn btn--primary" type="button" disabled={!pilotPayload(data, 'confirm', input)}
          onClick={() => run('confirm', input)}>Подтвердить основную закупку</button>
      </>}
  </section>
}

function Withdrawal({run}) {
  const [open, setOpen] = useState(false)
  if (!open) return <button className="btn btn--ghost" type="button" onClick={() => setOpen(true)}>Отозвать согласие</button>
  return <>
    <p>Прекратить участие? Сбор новых событий исследования остановится. В этом профиле останется доступен ручной ввод.</p>
    <button type="button" className="btn btn--ghost" onClick={() => run('withdraw', {withdraw:true})}>Подтвердить отзыв согласия</button>
    <button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>Отмена</button>
  </>
}

export function PilotStatus({data, run, busy, error, refresh}) {
  if (!['invited','consented','active','ended','withdrawn'].includes(data?.state)) return null
  return <section className="pilot-card" id="pilot" aria-busy={busy}>
    <h2>Участие в исследовании</h2>
    {data.wave === 'dry_run' && <p className="pilot-warning">Внутренний прогон. Используйте только вымышленные данные. Это не согласие на реальное исследование.</p>}
    <fieldset className="pilot-actions" disabled={busy}
      key={JSON.stringify([data.state, data.version, data.build, data.wave, data.terms_digest])}>
      {data.state === 'invited' && <Invitation data={data} run={run} />}
      {data.state === 'withdrawn' && <p role="status">Согласие отозвано. Участие прекращено.</p>}
      {canWithdraw(data.state) && <>
        {data.state === 'consented' && <>
          <p role="status">Согласие принято. Наблюдение начнётся только после отдельного входа в исследование.</p>
          <button type="button" className="btn btn--primary" onClick={() => run('start')}>Войти в исследование</button>
        </>}
        {data.state === 'ended' && <p>Период наблюдения завершён.</p>}
        {data.state === 'active' && <>
          <p role="status">Участие активно.</p>
          {data.started_at && <p>Начало: {dateTime.format(new Date(data.started_at))} МСК</p>}
          {data.deadline && <p>Окончание окна: {dateTime.format(new Date(data.deadline))} МСК</p>}
        </>}
        {data.terms && <details><summary>Условия приглашения · {data.version}</summary>
          <p className="pilot-terms">{data.terms}</p></details>}
        <Withdrawal run={run} />
        {data.state === 'active' && data.cycles?.map(cycle =>
          <Cycle key={cycle.cycle_id} data={data} cycle={cycle} run={run} />)}
      </>}
      {error && <p role="alert">{error}</p>}
      {data.state !== 'withdrawn' && <button type="button" className="btn btn--ghost" onClick={refresh}>Обновить статус</button>}
    </fieldset>
  </section>
}

function ResearchProfile({user, group}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(true)
  const [revision, setRevision] = useState(0)
  const pending = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    const {signal} = controller
    request('/groups/' + group + '/pilot', {signal})
      .then(result => { if (!signal.aborted) setData(result) })
      .catch(err => { if (!signal.aborted) setError(err.message) })
      .finally(() => { if (!signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [group, revision])

  async function run(action, input) {
    if (busy || pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    try {
      setData(await submitPilot(user, data, action, input))
    } catch (err) {
      setError(err.message + ' Обновите статус, чтобы проверить результат.')
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  function refresh() {
    setBusy(true)
    setError('')
    setRevision(n => n + 1)
  }
  if (!data && error) return <div className="pilot-card">
    <p role="alert">Не удалось проверить доступ к исследованию.</p>
    <button type="button" disabled={busy} className="btn btn--ghost" onClick={refresh}>Повторить</button>
  </div>
  return <PilotStatus data={data} busy={busy} run={run} error={error} refresh={refresh} />
}

export function PilotPanel() {
  const {user} = useAuth()
  const group = pilotGroup(user)
  return group ? <ResearchProfile key={user.id + ':' + group} user={user} group={group} /> : null
}
