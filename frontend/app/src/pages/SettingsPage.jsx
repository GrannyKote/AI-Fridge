import { useAuth } from '../auth/useAuth.js'
import { AppHeader } from '../components/AppHeader.jsx'
import { FamilySettings } from '../components/FamilySettings.jsx'
import { MealExample } from '../components/MealExample.jsx'
import { RecoveryCode } from '../components/AccountRecovery.jsx'
import { PilotHelp } from '../components/PilotHelp.jsx'
import { PilotDocumentsLink } from '../components/PilotDocumentsLink.jsx'
import { PreparedPush } from '../components/PreparedPush.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { ClipboardListIcon, LogoutIcon } from '../components/icons.jsx'
import { useTheme } from '../theme/useTheme.js'
import { APP_VERSION } from '../lib/appVersion.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/settings.css'
import { useState } from 'react'
import { reminderKey, readReminder, writeReminder } from '../lib/repeatReminder.js'

export default function SettingsPage() {
  const { user, signOut } = useAuth()
  const { preference, changeTheme } = useTheme()
  const [toast, setToast] = useToast()

  const letter = (user.login?.trim()?.[0] ?? '?').toUpperCase()
  const group = user.groups?.[0]
  const groupName = group ? group.name + ' №' + group.id : ''
  const key = reminderKey(user)
  const [interval, setIntervalDays] = useState(() => readReminder(key).days)

  return (
    <div className="pantry pantry--list pantry--settings">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          <section className="settings-profile" aria-label="Профиль">
            <div className="settings-profile__avatar" aria-hidden="true">
              {letter}
            </div>
            <div className="settings-profile__text">
              <p className="settings-profile__name">{user.login}</p>
              {groupName && <p className="settings-profile__meta">{groupName}</p>}
            </div>
          </section>

          <MealExample />
          <PilotHelp />
          <PilotDocumentsLink />

          <fieldset className="settings-theme">
            <legend>Тема оформления</legend>
            <div className="settings-theme__options">
              {[['system', 'Системная'], ['light', 'Светлая'], ['dark', 'Тёмная']].map(([key, label]) => (
                <label key={key}>
                  <input type="radio" name="theme" value={key} checked={preference === key}
                    onChange={() => changeTheme(key)} />
                  {label}
                </label>
              ))}
            </div>
          </fieldset>

          <FamilySettings />
          <RecoveryCode key={user.id} />

          {group?.data_mode === 'real' && <PreparedPush user={user} />}

          {key && <section className="settings-block">
            <label>Напомнить о следующей закупке
              <select className="field__input" value={interval} onChange={e => {
                const days = Number(e.target.value)
                if (writeReminder(key,{days})) setIntervalDays(days)
                else setToast('Нет доступа к настройкам браузера')
              }}>
                <option value="0">Не напоминать</option>
                <option value="7">Через 7 дней</option>
                <option value="14">Через 14 дней</option>
              </select>
            </label>
            <p>Только в этом браузере, после завершённой закупки. Без писем и push-уведомлений.</p>
          </section>}
          <div className="settings-footer">
            <section className="settings-about" aria-label="О приложении">
              <div className="settings-about__head">
                <span className="settings-about__icon" aria-hidden="true">
                  <ClipboardListIcon />
                </span>
                <h2 className="settings-about__title">ПродуктыДома</h2>
                <span className="settings-about__badge">{APP_VERSION}</span>
              </div>
              <p className="settings-about__text">
                Планируйте блюда, проверяйте остатки и собирайте список покупок.
              </p>
            </section>

            <button className="settings-logout" type="button" onClick={signOut}>
              <LogoutIcon />
              Выйти из аккаунта
            </button>
          </div>
        </main>
      </div>

      <PantryDock />

      <div className={`toast${toast ? ' is-visible' : ''}`} role="status" aria-live="polite">
        {toast}
      </div>
    </div>
  )
}
