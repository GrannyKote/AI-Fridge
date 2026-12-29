import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { request } from '../api/client.js'
import { familyProgress } from '../lib/familyProgress.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { MealBuddy } from './MealBuddy.jsx'
import { CheckIcon } from './icons.jsx'
import '../styles/familyProgress.css'

const shortDate = iso => iso.slice(5).split('-').reverse().join('.')

export function ProgressDetails({ progress }) {
  const { week, weekLabel, level, name, next, flower, rewards, cooked, completedAll } = progress
  return <details className="family-progress">
    <summary>
      <MealBuddy level={level} flower={flower} quiet />
      <span className="family-progress__body">
        <span className="family-progress__line">
          <strong>Прогресс семьи</strong>
          <span className="family-progress__level">Уровень {level}</span>
        </span>
        <span>{weekLabel}</span>
        {week.planned > 0 && <progress aria-label="Приготовлено по плану за неделю"
          value={week.completed} max={week.planned} />}
      </span>
      <svg className="family-progress__arrow" aria-hidden="true" viewBox="0 0 24 24"><path d="m6 9 6 6 6-6" /></svg>
    </summary>
    <div className="family-progress__details">
      <section>
        <h3>План с {shortDate(week.start)} по {shortDate(week.end)}</h3>
        {completedAll && <strong className="family-progress__success">Всё запланированное приготовлено!</strong>}
        <p>Считаем подтверждённые готовки из блюд, запланированных с понедельника по воскресенье по Москве.
          Отменённые планы и отдельно добавленные готовые блюда не входят.</p>
        <Link to={week.planned ? '/forecast?tab=meals' : '/menu?week=1'}>
          {week.planned ? 'Статистика блюд' : 'Подобрать меню на неделю'}
        </Link>
      </section>
      <section>
        <h3>Уровень {level} · {name}</h3>
        <p>Готовок за всё время: {cooked}. {next
          ? 'Следующий уровень «' + next.name + '» при ' + next.threshold + ' ' +
            (next.threshold === 1 ? 'подтверждённой готовке.' : 'подтверждённых готовках.')
          : 'Открыт высший уровень!'}</p>
        {next && <progress aria-label={'Готовки до уровня «' + next.name + '»'} max={next.threshold} value={cooked} />}
        <ul aria-label="Достижения семьи">
          {rewards.map(reward => <li key={reward.title} className={reward.earned ? 'earned' : ''}>
            <span>{reward.earned ? <CheckIcon /> : null}<b>{reward.title}</b></span>
            <span className="sr-only">{reward.earned ? 'Получено' : 'Пока не получено'}</span>
            {reward.condition}
          </li>)}
        </ul>
        <p>Награды остаются при смене недели. При отмене действия уровень и награды пересчитываются.
          Вес и число съеденных порций на уровень не влияют.</p>
      </section>
    </div>
  </details>
}

export function FamilyProgress({ groupId, today }) {
  const [revision, setRevision] = useState(0)
  const [progress, setProgress] = useState(null)
  const [failed, setFailed] = useState(false)
  const reload = () => setRevision(value => value + 1)
  usePurchaseChanged(reload)
  useEffect(() => {
    window.addEventListener('focus', reload)
    return () => window.removeEventListener('focus', reload)
  }, [])
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request('/groups/' + groupId + '/insights/meals', { signal })
      .then(data => {
        if (signal.aborted) return
        const result = familyProgress(data, groupId)
        setProgress(result)
        setFailed(!result)
      })
      .catch(() => {
        if (!signal.aborted) { setProgress(null); setFailed(true) }
      })
    return () => controller.abort()
  }, [groupId, today, revision])
  if (progress) return <ProgressDetails progress={progress} />
  return <div className="family-progress family-progress__line" role="status">
    {failed ? <>
      Прогресс семьи пока недоступен
      <button className="btn btn--link" onClick={() => { setFailed(false); reload() }}>Повторить</button>
    </> : 'Проверяем прогресс семьи…'}
  </div>
}
