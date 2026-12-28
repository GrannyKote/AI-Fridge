import { useAuth } from '../auth/useAuth.js'
import { AppHeader } from '../components/AppHeader.jsx'
import { PantryDock } from '../components/PantryDock.jsx'
import { ClipboardListIcon, LogoutIcon, MoonIcon } from '../components/icons.jsx'
import { useTheme } from '../theme/useTheme.js'
import { APP_VERSION } from '../lib/appVersion.js'
import { useToast } from '../lib/useToast.js'
import '../styles/pantry.css'
import '../styles/settings.css'
import '../styles/meals.css'
import { Link } from 'react-router-dom'
import { useState } from 'react'
import { reminderKey, readReminder, writeReminder } from '../lib/repeatReminder.js'

export default function SettingsPage() {
  const { user, signOut } = useAuth()
  const { isDark, setDark } = useTheme()
  const [toast, setToast] = useToast()

  const letter = (user.login?.trim()?.[0] ?? '?').toUpperCase()
  const groupName = user.groups?.[0]?.name ?? ''
  const key = reminderKey(user)
  const [interval, setIntervalDays] = useState(() => readReminder(key).days)

  return (
    <div className="pantry pantry--settings">
      <div className="pantry__app">
        <AppHeader onToast={setToast} />

        <main className="content">
          <h1 className="settings__title">Настройки</h1>

          <section className="settings-profile" aria-label="Профиль">
            <div className="settings-profile__avatar" aria-hidden="true">
              {letter}
            </div>
            <div className="settings-profile__text">
              <p className="settings-profile__name">{user.login}</p>
              {groupName && <p className="settings-profile__meta">{groupName}</p>}
            </div>
          </section>

          <section className="settings-block" aria-labelledby="appearance-title">
            <h2 className="settings-block__title" id="appearance-title">
              Внешний вид
            </h2>

            <div className="settings-row">
              <span className="settings-row__label">
                <MoonIcon />
                Тёмная тема
              </span>
              <button
                className={`theme-switch${isDark ? ' is-on' : ''}`}
                type="button"
                role="switch"
                aria-checked={isDark}
                aria-label="Тёмная тема"
                onClick={() => setDark(!isDark)}
              >
                <span className="theme-switch__thumb" />
              </button>
            </div>
          </section>

          {key && <section className="settings-block">
            <label>Напомнить о следующей закупке
              <select value={interval} onChange={e => {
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
          <details className="meals">
            <summary>Как пользоваться приложением</summary>
            <article><strong>Покупки и блюда</strong>
              <p>Откройте «План блюд». Выберите дни, добавьте блюдо, укажите порции и состав. Для повторного использования отметьте «Сохранить как новый рецепт».</p>
              <p>Нажмите «Сверить». Ноль означает, что продукта нет. Если не уверены, выберите «Не знаю». Перенесите недостающее кнопкой «В список покупок», проверьте категорию и количество.</p>
              <p>Назначьте день закупки. Чтобы сохранить список для семьи, откройте «Ещё» и выберите «Согласовать список».</p>
              <p>Нажмите «Начать покупки», оставьте отмеченным только купленное и проверьте количество. Нажмите «Зачислить в кладовую». Чтобы докупить оставшееся, снова выберите «Начать покупки». После готовки проверьте расход в карточке блюда.</p>
              <Link to="/shopping">Перейти к покупкам</Link>
            </article>
            <article><strong>Кладовая</strong>
              <p>Нажмите название для правки, значок слева для выбора нескольких продуктов. Нажатие места хранения при выделении переносит выбранные продукты. Для обычной фильтрации сначала снимите выбор.</p>
              <p>«Сбросить поиск и фильтры» возвращает все товары. Через значок приборов укажите расход или фактический остаток. Ошибочную операцию отмените в «Истории кладовой».</p>
            </article>
            <article><strong>Прогнозы и помощь</strong>
              <p>В «Прогнозах» выберите тип и период. Прогноз не списывает продукты. Для обращения нажмите «Обратная связь» в шапке. Ответ ищите в «Новостях».</p>
            </article>
          </details>
          <div className="settings-footer">
            <section className="settings-about" aria-label="О приложении">
              <div className="settings-about__head">
                <span className="settings-about__icon" aria-hidden="true">
                  <ClipboardListIcon />
                </span>
                <h2 className="settings-about__title">AI-Fridge</h2>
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
