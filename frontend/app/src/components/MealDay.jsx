import { useState } from 'react'
import { Link } from 'react-router-dom'
import { dayMarks, dayPlan } from '../lib/mealDay.js'
import { portionsText } from '../lib/servings.js'
import { useMealMembers } from '../lib/mealMembers.js'
import { useReadyMeals } from '../lib/useReadyMeals.js'
import '../styles/mealDay.css'

function quantity(plan) {
  const total = plan.count + ' порц.'
  if (!plan.grams) return total
  return total + ' · ' + plan.grams + ' г' + (plan.unweighed ? ' + ' + plan.unweighed + ' порц. без веса' : '')
}

export function MealDay({entries, day, member = null, compact = false}) {
  const [byTime,setByTime] = useState(true)
  const {today, activity = [], items} = useReadyMeals()
  const {people} = useMealMembers()
  const plan = dayPlan(entries, day, byTime)
  const marks = dayMarks(day === today ? activity : [], member)
  const expired = day === today && member == null ? items.filter(i=>i.priority === 0) : []
  const summary = <>
    {plan.count > 0 ? <span>Блюд в плане: {plan.dishes} · {quantity(plan)}</span> :
      <span>На этот день готовых порций в плане нет.</span>}
    {!!marks.rows.length && <span>Съели: {marks.eaten} порц.
      {member == null && <> · Выбросили: {marks.discarded} порц.</>}</span>}
    {!!expired.length && <span className="meal-day__expired">Просрочено: {expired.length} · не входит в план</span>}
  </>
  const body = <>
    {plan.count > 0 && <>
      <div className="meal-day__switch" role="group" aria-label="Вид сводки">
        <button type="button" aria-pressed={byTime} onClick={()=>setByTime(true)}>По времени</button>
        <button type="button" aria-pressed={!byTime} onClick={()=>setByTime(false)}>Блюда</button>
      </div>
      {plan.groups.map(group=><div key={group.label} className="meal-day__group">
        {byTime && <h4>{group.label}</h4>}
        {group.dishes.map(({row,parts,count,grams})=>
          <Link key={row.id} className="meal-day__line" to={'/menu?ready=1#prepared-' + row.id}>
            <strong>{row.name}</strong><b>{portionsText(count,grams)}</b>
            {!compact && parts.some(p=>p.user_id != null) && <span>
              {parts.map(p=>(people.find(person=>person.id === p.user_id)?.name || 'Участник') +
                ' · ' + p.slot + ' · ' + portionsText(p.count,p.grams)).join('; ')}
            </span>}
          </Link>)}
      </div>)}
    </>}
    {!!marks.rows.length && <div className="meal-day__group">
      <h4>Сегодня отметили</h4>
      {marks.rows.map(r=><div key={r.id} className="meal-day__line">
        <strong>{r.name}</strong><span>{[r.eaten && 'Съели: ' + r.eaten + ' порц.',
          r.discarded && 'Выбросили: ' + r.discarded + ' порц.'].filter(Boolean).join(' · ')}</span>
      </div>)}
    </div>}
    {!!expired.length && <div className="meal-day__group">
      <h4 className="meal-day__expired">Срок истёк. Не употребляйте</h4>
      {expired.map(({row})=><Link key={row.id} className="meal-day__line" to={'/menu?ready=1#prepared-' + row.id}>
        <strong>{row.name}</strong><b>{portionsText(row.remaining,row.remaining_g)}</b>
      </Link>)}
    </div>}
  </>
  if (compact) return <details className="meal-day">
    <summary>Сводка семьи за день{summary}</summary>{body}
  </details>
  return <section className="meal-day" aria-label="Сводка за день">
    <div className="meal-day__totals" aria-live="polite">{summary}</div>{body}
  </section>
}
