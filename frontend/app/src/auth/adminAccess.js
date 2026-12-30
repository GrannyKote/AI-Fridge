const routes = {
  owner: ['/admin/overview', '/admin/feedback', '/admin/pilot', '/admin/analytics', '/admin/products',
    '/admin/dishes', '/admin/receipts', '/admin/news', '/admin/health', '/admin/users', '/admin/audit'],
  support: ['/admin/feedback'],
  analyst: ['/admin/pilot', '/admin/analytics'],
  editor: ['/admin/products', '/admin/dishes'],
  operator: ['/admin/health'],
}

export const roleNames = {
  owner: 'Владелец',
  support: 'Поддержка',
  analyst: 'Аналитик',
  editor: 'Редактор',
  operator: 'Оператор',
}

export function roleName(role) {
  if (role === null) return 'Без роли'
  return Object.hasOwn(roleNames, role) ? roleNames[role] : 'Роль неизвестна'
}

export const roleReasons = {
  appointment: 'Назначение',
  transfer: 'Перевод',
  departure: 'Прекращение работы',
  correction: 'Исправление ошибки',
}

export function adminRoutes(user) {
  if (user?.is_admin !== true || !Number.isSafeInteger(user.id)) return []
  const role = user.admin_role
  return typeof role === 'string' && Object.hasOwn(routes, role) ? routes[role] : []
}

// В старых профилях был только is_admin. Это не подтверждает права владельца.
export function adminHome(user) {
  return adminRoutes(user)[0] ?? '/login'
}
