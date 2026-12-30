import { useState } from 'react'
import { NavLink } from 'react-router-dom'
import { AdminHeader } from './AdminHeader.jsx'
import { BarsIcon, ChartIcon, ClipboardListIcon, FeedbackIcon, NewsIcon, UserIcon, MenuIcon,
  BagIcon, UtensilsIcon, HouseIcon, AlertIcon, LogoMark, CameraIcon } from './icons.jsx'
import { useAuth } from '../auth/useAuth.js'
import { adminRoutes } from '../auth/adminAccess.js'
import '../styles/pantry.css'
import '../styles/settings.css'
import '../styles/admin.css'

const sections = {
  overview: ['Обзор', HouseIcon], feedback: ['Обращения', FeedbackIcon],
  pilot: ['Пилот', ChartIcon], analytics: ['Аналитика', BarsIcon],
  products: ['Продукты', BagIcon], dishes: ['Блюда', UtensilsIcon],
  receipts: ['Разметка чеков', CameraIcon],
  news: ['Новости', NewsIcon], health: ['Сервис', AlertIcon],
  users: ['Доступ', UserIcon], audit: ['Журнал', ClipboardListIcon],
}

export function AdminShell({ title, children, toast, onAdd }) {
  const { user } = useAuth()
  const [open, setOpen] = useState(false)
  return (
    <div className="pantry pantry--admin">
      <div className="pantry__app">
        <aside className="staff-menu">
          <div className="staff-menu__brand">
            <LogoMark /> ПродуктыДома
            <button type="button" onClick={() => setOpen(!open)} aria-expanded={open}
              aria-label={open ? 'Скрыть меню' : 'Открыть меню'} aria-controls="staff-sections"><MenuIcon /></button>
          </div>
          <div className={open ? 'staff-menu__panel is-open' : 'staff-menu__panel'} id="staff-sections">
            <nav aria-label="Разделы управления">
              {adminRoutes(user).map(path => {
                const [label, Icon] = sections[path.split('/').pop()]
                return <NavLink to={path} key={path} onClick={() => setOpen(false)}>
                  <Icon />{label}
                </NavLink>
              })}
            </nav>
            <AdminHeader />
          </div>
        </aside>
        <main className="content">
          <h1 className="settings__title">{title}</h1>
          {onAdd && <button type="button" className="btn btn--primary" onClick={onAdd}>Добавить новость</button>}
          {children}
        </main>
      </div>
      {toast !== undefined && (
        <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  )
}
