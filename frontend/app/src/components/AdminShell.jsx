import { PantryDock } from './PantryDock.jsx'
import { AdminHeader } from './AdminHeader.jsx'
import { ChartIcon, ClipboardListIcon, FeedbackIcon, NewsIcon, UserIcon } from './icons.jsx'
import { useAuth } from '../auth/useAuth.js'
import { adminRoutes } from '../auth/adminAccess.js'
import '../styles/pantry.css'
import '../styles/settings.css'
import '../styles/admin.css'

const ADMIN_TABS = [
  { key: 'admin-news', title: 'Новости', icon: <NewsIcon />, path: '/admin/news' },
  { key: 'admin-feedback', title: 'Обращения', icon: <FeedbackIcon />, path: '/admin/feedback' },
  {
    key: 'admin-users',
    title: 'Доступ',
    icon: <UserIcon />,
    path: '/admin/users',
  },
  { key: 'admin-pilot', title: 'Пилот', icon: <ChartIcon />, path: '/admin/pilot' },
  { key: 'admin-audit', title: 'Журнал', icon: <ClipboardListIcon />, path: '/admin/audit' },
]

export function AdminShell({ title, children, toast, onAdd }) {
  const { user } = useAuth()
  const allowed = adminRoutes(user)
  const tabs = ADMIN_TABS.filter(tab => allowed.includes(tab.path))
  return (
    <div className="pantry pantry--admin">
      <div className="pantry__app">
        <AdminHeader />

        <main className="content">
          <h1 className="settings__title">{title}</h1>
          {children}
        </main>
      </div>

      <PantryDock tabs={tabs} onAdd={onAdd} addLabel="Добавить новость" />

      {toast !== undefined && (
        <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  )
}
