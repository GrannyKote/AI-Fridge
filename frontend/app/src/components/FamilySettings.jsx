import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { familyApi } from '../api/family.js'
import { useAuth } from '../auth/useAuth.js'
import { invitationCode, preferenceLabels } from '../lib/family.js'
import '../styles/family.css'

function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  async function run(action) {
    if (busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try { setNotice(await action()) }
    catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  const feedback = error ? <p role="alert">{error}</p> : notice ? <p role="status">{notice}</p> : null
  return { busy, run, feedback }
}

const dateTime = value => new Date(value).toLocaleString('ru-RU', { dateStyle:'short', timeStyle:'short' })
const groupTitle = group => group.name + ' №' + group.id

function JoinFamily() {
  const { inviteCode, dismissInvite, switchFamily, user } = useAuth()
  const [input, setInput] = useState(inviteCode)
  const [preview, setPreview] = useState(null)
  const { busy, run, feedback } = useAction()

  function check(event) {
    event.preventDefault()
    run(async () => {
      const code = invitationCode(input)
      if (!code) throw new Error('Вставьте ссылку или полный код приглашения.')
      setPreview({ ...await familyApi.preview(code), code })
    })
  }
  function join() {
    run(async () => {
      const groups = await familyApi.join(preview.code, preview.group_id)
      switchFamily(groups, preview.group_id)
      dismissInvite()
    })
  }
  function reset() {
    setPreview(null)
    setInput('')
    dismissInvite()
  }
  return <details open={Boolean(inviteCode)}>
    <summary>Вступить в семью</summary>
    {preview ? <div className="family-stack">
      <strong>{preview.name} №{preview.group_id}</strong>
      <p>Вас приглашает {preview.invited_by}. Код действует до {dateTime(preview.expires_at)}.</p>
      <p>Вы войдёте как {user.login}. У семьи будут общие кладовая, покупки и меню.
        Прежняя семья и все её данные останутся доступны отдельно.</p>
      <button className="btn btn--primary" disabled={busy} onClick={join}>Подтвердить вступление</button>
      <button className="btn btn--ghost" disabled={busy} onClick={reset}>Отказаться</button>
    </div> : <form className="family-stack" onSubmit={check}>
      <label className="field">Ссылка или код приглашения
        <input className="field__input" value={input} onChange={e => setInput(e.target.value)}
          autoComplete="off" autoCapitalize="none" spellCheck={false} maxLength={2048} disabled={busy} />
      </label>
      <button className="btn btn--primary" disabled={busy || !input.trim()}>Проверить приглашение</button>
      {inviteCode && <button type="button" className="btn btn--ghost" disabled={busy} onClick={reset}>Отмена</button>}
    </form>}
    {feedback}
  </details>
}

function Invites({ groupId, invitations, update }) {
  const [issued, setIssued] = useState(null)
  const { busy, run, feedback } = useAction()
  function issue() {
    run(async () => {
      const result = await familyApi.createInvite(groupId)
      setIssued({ ...result, url: window.location.origin + '/settings#invite=' + result.code })
      update({ invitations: [{ id:result.id, expires_at:result.expires_at }, ...invitations] })
    })
  }
  function revoke(id) {
    run(async () => {
      await familyApi.revokeInvite(groupId, id)
      if (issued?.id === id) setIssued(null)
      update({ invitations: invitations.filter(item => item.id !== id) })
      return 'Приглашение отозвано.'
    })
  }
  function copy(text) {
    run(async () => {
      try { await navigator.clipboard.writeText(text) }
      catch { throw new Error('Выделите текст в поле и скопируйте его вручную.') }
      return 'Скопировано.'
    })
  }
  return <details>
    <summary>Пригласить участника</summary>
    <div className="family-stack">
      <p>Код на 24 часа для одного человека. Получатель сможет менять общую кладовую, покупки и меню и видеть ограничения участников. Передайте код лично.</p>
      {issued ? <>
        <strong>Приглашение №{issued.id} до {dateTime(issued.expires_at)}</strong>
        <p>Скопируйте сейчас. После закрытия страницы код нельзя восстановить.</p>
        <label className="field">Ссылка
          <input className="field__input" readOnly value={issued.url} onFocus={e => e.target.select()} />
        </label>
        <button className="btn btn--primary" disabled={busy} onClick={() => copy(issued.url)}>Скопировать ссылку</button>
        <label className="field">Код
          <input className="field__input" readOnly value={issued.code} onFocus={e => e.target.select()} />
        </label>
        <button className="btn btn--ghost" disabled={busy} onClick={() => copy(issued.code)}>Скопировать код</button>
        <button className="btn btn--link" disabled={busy} onClick={() => setIssued(null)}>Скрыть код</button>
      </> : <button className="btn btn--primary" disabled={busy} onClick={issue}>Создать приглашение</button>}
      {feedback}
      {invitations.map(item => <div key={item.id} className="family-row">
        <span>№{item.id} до {dateTime(item.expires_at)}</span>
        <button className="btn btn--link" aria-label={'Отозвать приглашение №' + item.id}
          disabled={busy} onClick={() => revoke(item.id)}>Отозвать</button>
      </div>)}
    </div>
  </details>
}

function Assignment({ groupId, members, purchase, owner, update }) {
  const { busy, run, feedback } = useAction()
  if (!purchase) return <p>Когда появится закупка, владелец сможет назначить ответственного.</p>
  if (!owner) return <p>Ответственный за закупку: {members.find(m => m.user_id === purchase.assignee_id)?.login || 'не назначен'}</p>
  function change(value) {
    run(async () => {
      update({ purchase: await familyApi.assign(groupId, purchase.id, Number(value) || null) })
      return value ? 'Ответственный назначен.' : 'Назначение снято.'
    })
  }
  return <div className="family-stack">
    <label className="field">Ответственный за текущую закупку
      <select className="field__input" value={purchase.assignee_id ?? ''} disabled={busy} onChange={e => change(e.target.value)}>
        <option value="">Не назначен</option>
        {members.map(member => <option key={member.user_id} value={member.user_id}>{member.login}</option>)}
      </select>
    </label>
    {feedback}
  </div>
}

function Preferences({ groupId, member, options, update }) {
  const { busy, run, feedback } = useAction()
  function save(event) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    run(async () => {
      const result = await familyApi.preferences(groupId, {
        preferences: preferenceLabels(form.get('preferences')),
        exclusions: preferenceLabels(form.get('exclusions')),
        allergens: form.getAll('allergens'),
      })
      update(result)
      return 'Сохранено для подбора меню в этой семье.'
    })
  }
  return <details>
    <summary>Мои предпочтения и исключения</summary>
    <form className="family-stack" onSubmit={save}>
      <p>Эти настройки видны всей семье. Укажите названия через запятую.</p>
      <label className="field">Что люблю
        <input className="field__input" name="preferences" placeholder="Рис, гречка" disabled={busy}
          defaultValue={member.preferences.join(', ')} />
      </label>
      <label className="field">Какие ингредиенты исключить
        <input className="field__input" name="exclusions" placeholder="Лук, чеснок" disabled={busy}
          defaultValue={member.exclusions.join(', ')} />
      </label>
      <fieldset disabled={busy}>
        <legend>Исключить аллергены</legend>
        <div className="family-options">
          {options.map(tag => <label key={tag}>
            <input name="allergens" type="checkbox" value={tag} defaultChecked={member.allergens.includes(tag)} />
            {tag}
          </label>)}
        </div>
      </fieldset>
      <p>Фильтр не гарантирует безопасность при аллергии. Проверьте состав и маркировку продуктов.</p>
      <button className="btn btn--primary" disabled={busy}>Сохранить для меню</button>
      {feedback}
      <Link to="/menu?week=1">Подобрать меню на неделю</Link>
    </form>
  </details>
}

export function FamilySettings() {
  const { user, switchFamily, inviteCode } = useAuth()
  const groupId = user.groups?.[0]?.id
  const [groups, setGroups] = useState(user.groups || [])
  const [data, setData] = useState(null)
  const [failure, setFailure] = useState('')
  const [retry, setRetry] = useState(0)
  const { hash } = useLocation()
  const { run, busy, feedback } = useAction()
  const me = data?.members.find(member => member.user_id === user.id)
  const owner = me?.role === 'owner'

  useEffect(() => {
    let live = true
    familyApi.groups().then(values => {
      if (live) setGroups(values)
      if (groupId) return familyApi.get(groupId)
    }).then(family => {
      if (live) setData(family)
    }).catch(err => { if (live) setFailure(err.message) })
    return () => { live = false }
  }, [groupId, retry])

  useEffect(() => {
    if (hash === '#family' || inviteCode) document.getElementById('family')?.scrollIntoView()
  }, [hash, inviteCode])

  function refresh() {
    setFailure('')
    setData(null)
    setRetry(n => n + 1)
  }
  function update(changes) { setData(old => old && ({ ...old, ...changes })) }
  function switchTo(id) {
    run(async () => switchFamily(await familyApi.groups(), id))
  }
  function updateMe(profile) {
    update({ members:data.members.map(m => m === me ? { ...m, ...profile } : m) })
  }
  return <section id="family" aria-labelledby="family-title" className="family-settings family-stack">
    <div className="family-row">
      <h2 id="family-title">Моя семья</h2>
      <button className="btn btn--link" onClick={refresh}>Обновить</button>
    </div>
    {groups.length > 1 || groups.some(g => g.id !== groupId) ? <>
      <label className="field">Активная семья
        <select className="field__input" disabled={busy} value={groupId ?? ''} onChange={e => switchTo(Number(e.target.value))}>
          {!groups.some(g => g.id === groupId) && <option value="" disabled>Выберите семью</option>}
          {groups.map(g => <option key={g.id} value={g.id}>{groupTitle(g)}</option>)}
        </select>
      </label>
      <p>У каждой семьи свои покупки, кладовая и меню. Данные не переносятся.</p>
      {feedback}
    </> : null}
    <JoinFamily key={inviteCode} />
    {failure ? <p role="alert">{failure}</p> : groupId && !data && <p role="status">Загружаем семью…</p>}
    {me && <>
      <ul>
        {data.members.map(member => <li key={member.user_id} className="family-row">
          <span>{member.login}{member === me && ' (вы)'}</span>
          <span>{member.role === 'owner' ? 'Владелец' : 'Участник'}</span>
        </li>)}
      </ul>
      {!data.members.some(m => m.role === 'owner') && <p>Владелец не подтверждён. Приглашения и назначения недоступны.</p>}
      <Assignment groupId={groupId} purchase={data.purchase} members={data.members} owner={owner} update={update} />
      {owner && <Invites groupId={groupId} invitations={data.invitations} update={update} />}
      <Preferences groupId={groupId} member={me} options={data.allergen_options} update={updateMe} />
    </>}
  </section>
}
