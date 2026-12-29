import { useEffect, useState } from 'react'
import { adminUsersApi } from '../api/client.js'
import { useAuth } from '../auth/useAuth.js'
import { roleName, roleNames } from '../auth/adminAccess.js'
import { AdminShell } from '../components/AdminShell.jsx'
import { AdminUserPasswordDialog } from '../components/AdminUserPasswordDialog.jsx'
import { AdminUserRoleDialog } from '../components/AdminUserRoleDialog.jsx'
import '../styles/dialog.css'

const registeredAtFormatter = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

function formatRegisteredAt(value) {
  if (!value) {
    return '—'
  }
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : registeredAtFormatter.format(date)
}

export function UserRow({ item, currentId, onRole, onPassword }) {
  const self = item.id === currentId
  const knownRole = item.admin_role === null || Object.hasOwn(roleNames, item.admin_role)

  return (
    <li className="admin-users__item">
      <div className="admin-users__main">
        <strong className="admin-users__login">{item.login}</strong>
        <time className="admin-users__time" dateTime={item.datetime_registered ?? undefined}>
          {formatRegisteredAt(item.datetime_registered)}
        </time>
      </div>
      <span className="admin-users__role">
        № {item.id} · {roleName(item.admin_role)}{self && ' · Это вы'}
      </span>
      {!self && (
        <div className="admin-users__actions">
          {knownRole && (
            <button className="btn btn--ghost" type="button" aria-haspopup="dialog"
              onClick={() => onRole(item)}>
              {item.admin_role === null ? 'Назначить роль' : 'Изменить роль'}
            </button>
          )}
          <button className="btn btn--ghost" type="button" aria-haspopup="dialog"
            onClick={() => onPassword(item)}>
            Сменить пароль
          </button>
        </div>
      )}
    </li>
  )
}

export default function AdminUsersPage() {
  const { user } = useAuth()
  const [items, setItems] = useState([])
  const [refresh, setRefresh] = useState(0)
  const [state, setState] = useState('loading')
  const [error, setError] = useState('')
  const [passwordUser, setPasswordUser] = useState(null)
  const [roleUser, setRoleUser] = useState(null)
  const [toast, setToast] = useState('')

  function reload() {
    setRoleUser(null)
    setState('loading')
    setRefresh(n => n + 1)
  }

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    adminUsersApi.list(signal).then(data => {
      if (signal.aborted) return
      setItems(data)
      setError('')
      setState('ready')
    }).catch(loadError => {
      if (signal.aborted) return
      setError(loadError.message)
      setState('error')
    })
    return () => controller.abort()
  }, [refresh])

  useEffect(() => {
    if (!toast) {
      return undefined
    }
    const timer = window.setTimeout(() => setToast(''), 2400)
    return () => window.clearTimeout(timer)
  }, [toast])

  return (
    <AdminShell title="Управление пользователями" toast={toast}>
      {state === 'loading' && <p className="pantry__message">Загружаем пользователей...</p>}

      {state === 'error' && (
        <div className="pantry__message">
          <p>{error}</p>
          <button className="btn btn--ghost" type="button" onClick={reload}>
            Повторить
          </button>
        </div>
      )}

      {state === 'ready' && items.length === 0 && (
        <p className="pantry__message">Пользователей пока нет</p>
      )}

      {state === 'ready' && items.length > 0 && (
        <ul className="news__list admin-users__list">
          {items.map((item) => (
            <UserRow key={item.id} item={item} currentId={user.id}
              onRole={setRoleUser} onPassword={setPasswordUser} />
          ))}
        </ul>
      )}

      {roleUser != null && (
        <AdminUserRoleDialog
          user={roleUser}
          onClose={() => setRoleUser(null)}
          onRefresh={reload}
          onSaved={updated => {
            setItems(list => list.map(item => item.id === updated.id ? updated : item))
            setRoleUser(null)
            setToast(updated.admin_role === null ? 'Роль отозвана' : 'Роль сохранена')
          }}
        />
      )}

      {passwordUser != null && (
        <AdminUserPasswordDialog
          user={passwordUser}
          onClose={() => setPasswordUser(null)}
          onSaved={() => setToast('Пароль изменён')}
        />
      )}
    </AdminShell>
  )
}
