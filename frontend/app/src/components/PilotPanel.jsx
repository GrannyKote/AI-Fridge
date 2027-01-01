import { useEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import {
  canRevoke, canWithdraw, checkPilotSession, hasTerms, helpOptions, optionalCodes,
  pilotCopy, pilotGroup, pilotPayload, submitPilot,
} from '../lib/pilot.js'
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

function DocumentText({doc}) {
  return <details>
    <summary>{doc.title} · {doc.version}</summary>
    <p className="pilot-terms">{doc.text}</p>
    <p className="pilot-note">Контрольная сумма: {doc.digest}</p>
  </details>
}

function Invitation({data, run}) {
  const [eligible, setEligible] = useState(false)
  const [accepted, setAccepted] = useState(false)
  const [declined, setDeclined] = useState(false)
  const [research, setResearch] = useState(false)
  const [optional, setOptional] = useState([])
  const input = {eligible, accepted, research, optional, version:data.version, terms_digest:data.terms_digest}
  if (declined) return <>
    <p role="status">Участие не начато. Отказ не отправлен в журнал исследования.</p>
    <button type="button" className="btn btn--ghost" onClick={() => setDeclined(false)}>Вернуться к приглашению</button>
  </>
  if (!hasTerms(data))
    return <p>Условия приглашения пока недоступны. Участие не начато.</p>
  const docs = Object.fromEntries(data.documents.map(doc => [doc.code, doc]))
  return <>
    <h3>Условия приглашения · {data.version}</h3>
    <DocumentText doc={docs.participation} />
    <Check checked={eligible} onChange={setEligible}>
      Я старше 18 лет, нахожусь в России и действую от своего имени.
    </Check>
    <Check checked={accepted} onChange={setAccepted}>
      Я прочитал условия версии {data.version} и добровольно соглашаюсь на участие. Могу отозвать согласие в настройках.
    </Check>
    <DocumentText doc={docs.privacy} />
    <DocumentText doc={docs.research} />
    <Check checked={research} onChange={setResearch}>
      Соглашаюсь на обработку моих персональных данных для исследования на условиях документа «{docs.research.title}».
    </Check>
    <h3>Дополнительные разрешения</h3>
    <p className="pilot-note">Для участия можно не выбирать ни одного. Каждое разрешение можно отозвать отдельно.</p>
    {optionalCodes.map(code => {
      const doc = docs[code]
      return <div key={code} className="pilot-cycle">
        <DocumentText doc={doc} />
        {doc.available && doc.required === false
          ? <Check checked={optional.includes(code)} onChange={checked => setOptional(previous =>
            checked ? [...previous, code] : previous.filter(item => item !== code))}>
            Даю разрешение {code}: {doc.title}
          </Check>
          : <p className="pilot-note">{code}: сейчас недоступно</p>}
      </div>
    })}
    <button type="button" className="btn btn--primary" disabled={!pilotPayload(data, 'consent', input)}
      onClick={() => run('consent', input)}>Дать согласие</button>
    <button type="button" className="btn btn--ghost" onClick={() => {
      setEligible(false)
      setAccepted(false)
      setResearch(false)
      setOptional([])
      setDeclined(true)
    }}>Не участвовать</button>
  </>
}

const decisions = {accepted:'Согласие дано', declined:'Согласие не дано', shown:'Доступно для ознакомления', withdrawn:'Отозвано'}

function Journal({data, run, download}) {
  if (!data.history?.length) return null
  const {documents, history} = pilotCopy(data)
  return <details>
    <summary>Мой журнал согласий и отдельный отзыв разрешений</summary>
    <div className="pilot-actions">
      {data.terms_digest && <p className="pilot-note">Пакет {data.version}: {data.terms_digest}</p>}
      {documents.map(doc => <DocumentText key={doc.code} doc={doc} />)}
      <ol className="pilot-history">
        {history.map(({code, decision, version, digest, at}, index) => <li key={index}>
          <strong>{documents.find(doc => doc.code === code)?.title || code}: {code === 'privacy' ? decisions.shown : decisions[decision]}</strong>
          <p>{dateTime.format(new Date(at))} МСК · {version}</p>
          <p className="pilot-note">{digest}</p>
        </li>)}
      </ol>
      <button type="button" className="btn btn--ghost" onClick={download}>Скачать копию журнала (JSON)</button>
      {optionalCodes.filter(code => canRevoke(data, code)).map(code =>
        <button type="button" className="btn btn--ghost" key={code} onClick={() => run('revoke', {code})}>
          Отозвать только {code}: {documents.find(doc => doc.code === code)?.title}
        </button>)}
    </div>
  </details>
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
    <p>Прекратить участие и отозвать все разрешения? Наблюдение остановится. Журнал решений, аккаунт и покупки не удалятся автоматически.</p>
    <button type="button" className="btn btn--ghost" onClick={() => run('withdraw', {withdraw:true})}>Подтвердить отзыв согласия</button>
    <button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>Отмена</button>
  </>
}

export function PilotStatus({data, run, busy, error, refresh, download}) {
  if (!['invited','consented','active','ended','withdrawn'].includes(data?.state)) return null
  return <section className="pilot-card" id="pilot" aria-busy={busy}>
    <h2>Участие в исследовании</h2>
    {data.wave === 'dry_run' && <p className="pilot-warning">Внутренний прогон. Используйте только вымышленные данные. Это не согласие на реальное исследование.</p>}
    <fieldset className="pilot-actions" disabled={busy}
      key={JSON.stringify([data.state, data.version, data.build, data.wave, data.terms_digest])}>
      {data.state === 'invited' && <Invitation data={data} run={run} />}
      {data.state === 'withdrawn' && <p role="status">Согласие отозвано. Участие прекращено.</p>}
      {data.state !== 'invited' && <Journal data={data} run={run} download={download} />}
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
        {!data.history?.length && data.terms && <details><summary>Условия приглашения · {data.version}</summary>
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
    async function load() {
      try {
        checkPilotSession(user)
        const result = await request('/groups/' + group + '/pilot', {signal})
        checkPilotSession(user)
        if (!signal.aborted) setData(result)
      } catch (err) {
        if (!signal.aborted) {
          setData(null)
          setError(err.message)
        }
      } finally {
        if (!signal.aborted) setBusy(false)
      }
    }
    load()
    return () => controller.abort()
  }, [group, revision, user])

  async function run(action, input) {
    if (busy || pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const result = await submitPilot(user, data, action, input)
      checkPilotSession(user)
      setData(result)
    } catch (err) {
      setError(err.message + ' Обновите статус, чтобы проверить результат.')
    } finally {
      pending.current = false
      setBusy(false)
    }
  }
  function download() {
    try {
      checkPilotSession(user)
      const link = document.createElement('a')
      link.download = 'pilot-consent.json'
      link.href = URL.createObjectURL(new Blob([JSON.stringify(pilotCopy(data), null, 2)], {type:'application/json'}))
      try {
        link.click()
      } finally {
        setTimeout(() => URL.revokeObjectURL(link.href), 1000)
      }
    } catch {
      setError('Не удалось скачать журнал. Проверьте профиль и откройте настройки заново.')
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
  return <PilotStatus data={data} busy={busy} run={run} error={error} refresh={refresh} download={download} />
}

export function PilotPanel() {
  const {user} = useAuth()
  const group = pilotGroup(user)
  return group ? <ResearchProfile key={user.id + ':' + group} user={user} group={group} /> : null
}
