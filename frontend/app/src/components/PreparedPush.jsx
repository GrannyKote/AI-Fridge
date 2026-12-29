import { useEffect, useState } from 'react'
import { disablePush, enablePush, pushStatus } from '../lib/preparedPush.js'

export function PreparedPush({user}) {
  const [status, setStatus] = useState(null)
  const [warning, setWarning] = useState('')
  const [revision, setRevision] = useState(0)
  useEffect(() => {
    let current = true
    pushStatus(user).then(value => {
      if (current) setStatus(value)
    }).catch(() => {
      if (current) setStatus({message:'Не удалось проверить уведомления. Проверьте доступ браузера.'})
    })
    return () => { current = false }
  }, [user, revision])

  async function update() {
    setWarning('')
    setStatus(null)
    try {
      if (status.local) await disablePush(user)
      else if (status.key) await enablePush(user, status)
    } catch (error) {
      setWarning(error?.constructor === Error ? error.message :
        'Браузер не подтвердил изменение. Проверьте настройки уведомлений.')
    } finally {
      setRevision(n => n + 1)
    }
  }

  return <section className="settings-block" aria-labelledby="prepared-title">
    <strong id="prepared-title">Сроки хранения готовых блюд</strong>
    <p>Можно получать напоминания, даже когда приложение закрыто. Названия блюд и данные семьи не показываются.</p>
    <p>Подписка действует до 90 дней без автопродления. При включении сервер получит адрес и ключи подписки. Доставка зависит от службы браузера и настроек устройства.</p>
    <p role="status">{status?.message ?? 'Проверяем уведомления…'}</p>
    {warning && <p role="alert">{warning}</p>}
    {status && (status.local || status.key) && <button type="button" className="btn btn--ghost" onClick={update}>
      {status.local ? 'Отключить на этом устройстве' : 'Включить уведомления'}
    </button>}
    {status && <button type="button" className="btn btn--link" onClick={() => {
      setStatus(null)
      setWarning('')
      setRevision(n => n + 1)
    }}>Проверить статус</button>}
  </section>
}
