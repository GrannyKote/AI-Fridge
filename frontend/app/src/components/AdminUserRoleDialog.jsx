import { useLayoutEffect, useRef, useState } from 'react'
import { adminUsersApi } from '../api/client.js'
import { roleName, roleNames, roleReasons } from '../auth/adminAccess.js'
import { FormAlert } from './FormAlert.jsx'

const permissions = {
  owner: 'Все разделы, включая смену ролей и просмотр журнала.',
  support: 'Только обращения, вложения и ответы пользователям.',
  analyst: 'Только сводные данные пилота и продуктовые показатели.',
  editor: 'Общий справочник продуктов и версии блюд. Без частных рецептов и чеков.',
  operator: 'Состояние сервиса и сводка ошибок без персональных данных.',
  none: 'Доступ ко всем разделам панели будет закрыт.',
}

export function AdminUserRoleDialog({ user, onClose, onSaved, onRefresh }) {
  const dialog = useRef(null)
  const [role, setRole] = useState(user.admin_role)
  const [reason, setReason] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [pending, setPending] = useState(false)
  const [conflict, setConflict] = useState(false)
  const [error, setError] = useState('')
  const changed = role !== user.admin_role
  const ready = changed && reason && confirmed && !pending && !conflict

  useLayoutEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  async function submit(event) {
    event.preventDefault()
    if (!ready) return
    setPending(true)
    setError('')
    try {
      onSaved(await adminUsersApi.changeRole(user.id, role, user.admin_role, reason))
    } catch (err) {
      setConfirmed(false)
      if (err.status === 409) {
        setConflict(true)
        setError('Роль не изменена. Обновите список и проверьте текущие права пользователя.')
      } else {
        setError(err.message)
      }
    } finally {
      setPending(false)
    }
  }

  return (
    <dialog className="dialog__sheet admin-role" ref={dialog} aria-labelledby="role-title"
      onCancel={event => { event.preventDefault(); if (!pending) onClose() }}>
      <h2 className="dialog__title" id="role-title">Доступ к панели</h2>
      <form className="form" onSubmit={submit}>
        <p className="admin-users__dialog-login">
          <strong>{user.login}</strong> · № {user.id}<br />
          Сейчас: {roleName(user.admin_role)}
        </p>
        <label className="field">
          <span className="field__label">Новая роль</span>
          <select className="field__input field__select" value={role ?? ''} disabled={pending || conflict}
            onChange={event => {
              setRole(event.target.value || null)
              setConfirmed(false)
              setError('')
            }}>
            <option value="">{user.admin_role === null ? 'Выберите роль' : 'Отозвать роль'}</option>
            {Object.entries(roleNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
          {changed && <span className="field__hint">{permissions[role ?? 'none']}</span>}
        </label>
        <label className="field">
          <span className="field__label">Причина</span>
          <select className="field__input field__select" required value={reason} disabled={pending || conflict}
            onChange={event => {
              setReason(event.target.value)
              setConfirmed(false)
              setError('')
            }}>
            <option value="">Выберите причину</option>
            {Object.entries(roleReasons).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        {changed && reason && !conflict && (
          <label className="admin-role__confirm">
            <input type="checkbox" required checked={confirmed} disabled={pending}
              onChange={event => setConfirmed(event.target.checked)} />
            <span>Подтверждаю изменение для <strong>{user.login}</strong>: {roleName(user.admin_role)} → {roleName(role)}</span>
          </label>
        )}
        <FormAlert>{error}</FormAlert>
        {conflict ? (
          <button className="btn btn--primary" type="button" onClick={onRefresh}>Обновить список</button>
        ) : (
          <button className={role === null && changed ? 'btn admin-news__delete' : 'btn btn--primary'}
            type="submit" disabled={!ready}>
            {pending ? 'Сохраняем…' : role === null && changed ? 'Отозвать роль' : 'Сохранить роль'}
          </button>
        )}
        <button className="btn btn--ghost" type="button" disabled={pending} onClick={onClose}>Отмена</button>
      </form>
    </dialog>
  )
}
