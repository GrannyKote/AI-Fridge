import { useEffect, useRef, useState } from 'react'
import { adminAuditApi } from '../api/client.js'
import { roleName, roleReasons } from '../auth/adminAccess.js'
import { AdminShell } from '../components/AdminShell.jsx'
import '../styles/dialog.css'

const actions = {
  bootstrap_owner: 'Создание первого владельца',
  product_analytics: 'Просмотр продуктовых метрик',
  service_health: 'Проверка сервиса', admin_overview: 'Просмотр обзора',
  list_support_queue: 'Просмотр очереди', get_support_ticket: 'История обращения',
  update_support_ticket: 'Изменение обращения',
  search_admin_products: 'Поиск в справочнике', inspect_product_line: 'Проверка строки чека',
  preview_alias_change: 'Предпросмотр синонима', apply_alias_change: 'Изменение синонима',
  preview_alias_undo: 'Проверка отмены синонима', undo_alias_change: 'Отмена изменения синонима',
  list_dishes: 'Просмотр каталога блюд', get_dish: 'Открытие блюда', create_dish: 'Новое блюдо',
  save_dish: 'Сохранение черновика', review_dish: 'Передача на проверку', return_dish: 'Возврат в работу',
  publish_dish: 'Публикация блюда', dish_history: 'История блюда', dish_version: 'Открытие версии',
  create_base: 'Создание базового продукта',
  create_variant: 'Добавление варианта продукта',
  set_classification: 'Изменение классификации товара',
  list_users: 'Просмотр пользователей',
  update_user_password: 'Смена пароля',
  change_role: 'Изменение роли',
  list_feedback: 'Просмотр списка обращений',
  get_feedback: 'Открытие обращения',
  get_feedback_item: 'Получение вложения',
  reply_to_feedback: 'Ответ на обращение',
  create_news: 'Создание новости',
  list_news: 'Просмотр списка новостей',
  list_news_viewers: 'Просмотр списка читателей',
  get_news: 'Открытие новости',
  update_news: 'Изменение новости',
  delete_news: 'Удаление новости',
  aliases: 'Просмотр синонимов',
  add_alias: 'Добавление синонима',
  delete_alias: 'Удаление синонима',
  aggregates: 'Просмотр сводки пилота',
  admin_pilot_status: 'Просмотр набора в пилот',
  admin_pilot_plan: 'Фиксация плана набора в пилот',
  admin_pilot_pause: 'Приостановка назначений в пилот',
  admin_pilot_resume: 'Возобновление назначений в пилот',
  admin_pilot_check: 'Проверка группы перед назначением в пилот',
  admin_pilot_assign: 'Назначение профиля пилота группе',
  admin_pilot_receipts: 'Просмотр журнала подтверждений пилота',
  list_audit: 'Просмотр журнала',
}

const objects = {
  analytics: 'Продуктовая аналитика',
  health: 'Сервис', dish: 'Блюдо', alias_change: 'Изменение синонима', overview: 'Обзор',
  user: 'Пользователь', news: 'Новость', feedback: 'Обращение', attachment: 'Вложение',
  group: 'Группа',
  base: 'Базовый продукт', variant: 'Вариант продукта', product: 'Товар',
  alias: 'Синоним', pilot: 'Пилот', audit: 'Журнал',
}
const reasons = {
  initial_setup: 'Первичная настройка сервера',
  ...roleReasons,
  work: 'Служебная задача',
  access_denied: 'Недостаточно прав',
  request_failed: 'Не удалось выполнить запрос',
}
const results = { success: 'Успешно', denied: 'Отказано', error: 'Ошибка' }
const dateTime = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'medium' })

function label(labels, code) {
  return Object.hasOwn(labels, code) ? labels[code] : 'Нет данных'
}

export function AuditEntry({ item }) {
  const date = new Date(item.created_at)
  return (
    <li className="admin-audit__entry">
      <div className="admin-audit__line">
        <time dateTime={date.toISOString()}>{dateTime.format(date)}</time>
        <span className={item.result === 'success' ? 'admin-audit__success' : 'admin-audit__failure'}>
          {label(results, item.result)} · {item.status_code}
        </span>
      </div>
      <strong>{label(actions, item.action)}</strong>
      <dl>
        <div><dt>Сотрудник</dt><dd>{item.action === 'bootstrap_owner'
          ? 'Серверная консоль' : <>№ {item.actor_id} · {roleName(item.actor_role)}</>}</dd></div>
        <div><dt>Объект</dt><dd>
          {label(objects, item.object_type)}{item.object_id != null && ` № ${item.object_id}`}
        </dd></div>
        {item.action === 'change_role' && (item.old_role != null || item.new_role != null) && (
          <div><dt>{item.result === 'success' ? 'Роль' : 'Запрос'}</dt>
            <dd>{roleName(item.old_role)} → {roleName(item.new_role)}</dd>
          </div>
        )}
        <div><dt>Причина</dt><dd>{label(reasons, item.reason)}</dd></div>
      </dl>
    </li>
  )
}

export default function AdminAuditPage() {
  const [cursors, setCursors] = useState([null])
  const [page, setPage] = useState(null)
  const [error, setError] = useState('')
  const navigation = useRef(null)
  const loading = !page && !error

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    adminAuditApi.list(cursors.at(-1), signal).then(data => {
      if (!signal.aborted) setPage(data)
    }).catch(err => {
      if (!signal.aborted) setError(err.message)
    })
    return () => controller.abort()
  }, [cursors])

  function openPage(stack) {
    setPage(null)
    setError('')
    setCursors(stack)
    navigation.current.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }

  return (
    <AdminShell title="Журнал действий">
      <div className="admin-audit__line" ref={navigation} tabIndex={-1}>
        <span role="status">Страница {cursors.length}</span>
        <button className="btn btn--link" type="button" onClick={() => openPage([null])} disabled={loading}>
          {cursors.length > 1 ? 'К последним записям' : 'Обновить'}
        </button>
      </div>
      {loading && <p role="status">Загружаем журнал…</p>}
      {error && (
        <div className="pantry__message">
          <p role="alert">{error}</p>
          <button className="btn btn--ghost" type="button" onClick={() => openPage([...cursors])}>
            Повторить
          </button>
        </div>
      )}
      {page?.items.length === 0 && <p role="status">Записей нет.</p>}
      {page?.items.length > 0 && (
        <ol className="news__list">
          {page.items.map(item => <AuditEntry key={item.id} item={item} />)}
        </ol>
      )}
      {(cursors.length > 1 || page?.next_before_id != null) && (
        <nav aria-label="Страницы журнала" className="admin-audit__pages">
          <button className="btn btn--ghost" type="button" disabled={loading || cursors.length === 1}
            onClick={() => openPage(cursors.slice(0, -1))}>Новее</button>
          <button className="btn btn--ghost" type="button" disabled={page?.next_before_id == null}
            onClick={() => openPage([...cursors, page.next_before_id])}>Старее</button>
        </nav>
      )}
    </AdminShell>
  )
}
