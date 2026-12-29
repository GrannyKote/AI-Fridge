import { useState } from 'react'
import { request } from '../api/client.js'
import { TextField } from './TextField.jsx'
import { FormAlert } from './FormAlert.jsx'
import { AuthLayout } from './AuthLayout.jsx'
import { Link } from 'react-router-dom'

export function RecoveryCode() {
  const [open, setOpen] = useState(false)
  return <details className="settings-block" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>Резервный код для входа</summary>
    {open && <IssueCode />}
  </details>
}

function IssueCode() {
  const [password, setPassword] = useState('')
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function issue(e) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const result = await request('/auth/recovery-code', { method: 'POST', body: { password } })
      setCode(result.code)
    } catch (err) { setError(err.message) }
    finally { setBusy(false); setPassword('') }
  }
  return code ? <div role="status">
      <p>Сохраните код в надёжном месте. После закрытия его нельзя посмотреть снова.</p>
      <code style={{ overflowWrap:'anywhere', userSelect:'all' }}>{code}</code>
      <button className="btn btn--ghost" type="button" onClick={() => setCode('')}>Сохранено, скрыть</button>
    </div> : <form className="form" onSubmit={issue}>
      <p>Если забудете пароль, этот код позволит задать новый. Код действует один раз. При создании нового кода старый перестанет работать.</p>
      <TextField label="Текущий пароль" type="password" autoComplete="current-password"
        value={password} onChange={setPassword} required />
      <FormAlert>{error}</FormAlert>
      <button className="btn btn--ghost" disabled={busy || !password}>Создать резервный код</button>
    </form>
}

export function RecoverAccount() {
  const [login, setLogin] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [repeat, setRepeat] = useState('')
  const [done, setDone] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function submit(e) {
    e.preventDefault()
    if (busy) return
    if (password !== repeat) return setError('Пароли не совпадают')
    setBusy(true)
    setError('')
    try {
      await request('/auth/recover', { method:'POST', body:{login:login.trim(), code:code.trim(), new_password:password} })
      setCode(''); setPassword(''); setRepeat(''); setDone(true)
    } catch (err) { setError(err.message) }
    finally { setBusy(false) }
  }
  return <AuthLayout title={done ? 'Пароль изменён' : 'Восстановление доступа'} backTo="/login"
    subtitle={done ? 'Войдите заново. На всех устройствах нужно будет снова войти и включить уведомления.'
      : 'Нужен резервный код, который вы заранее создали в настройках. Поддержка не выдаёт пароли.'}>
    {done ? <Link className="btn btn--primary" to="/login">Войти</Link> :
      <form className="form" onSubmit={submit}>
        <TextField label="Логин" required autoComplete="username" value={login} onChange={setLogin} />
        <TextField label="Резервный код" type="password" required autoComplete="off" value={code} onChange={setCode} />
        <TextField label="Новый пароль" hint="Не менее 10 символов" required minLength={10} maxLength={256}
          type="password" autoComplete="new-password" value={password} onChange={setPassword} />
        <TextField label="Повторите пароль" required type="password" autoComplete="new-password"
          value={repeat} onChange={setRepeat} />
        <FormAlert>{error}</FormAlert>
        <button className="btn btn--primary" disabled={busy}>Сохранить новый пароль</button>
      </form>}
  </AuthLayout>
}
