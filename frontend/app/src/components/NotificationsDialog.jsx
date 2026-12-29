import { useEffect, useMemo, useRef, useState } from 'react'
import { daysUntil, displayProductName, formatNumber, statusOf } from '../lib/pantry.js'
import { mealsApi } from '../api/client.js'
import { recipeIdeas } from '../lib/mealNeeds.js'
import { ClockIcon, WarningIcon } from './icons.jsx'
import '../styles/dialog.css'

const GROUPS = [
  { key: 'expired', title: 'Просрочено', icon: <WarningIcon /> },
  { key: 'soon', title: 'Скоро испортится', icon: <ClockIcon /> },
]

export function NotificationsDialog({ groupId, products = [], dishes = [], mealStatus, onMeals, onClose, onGo, onViewed }) {
  const viewed = useRef(false)
  const [recipes, setRecipes] = useState([])
  useEffect(() => {
    if (!groupId || !products.some(p => statusOf(p) === 'soon')) return
    let active = true
    mealsApi.recipes(groupId).then(rows => { if (active) setRecipes(rows) })
      .catch(() => { if (active) setRecipes(null) })
    return () => { active = false }
  }, [groupId, products])

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape') {
        onClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose])

  useEffect(() => {
    if (products.length > 0 && !viewed.current) {
      viewed.current = true
      onViewed?.()
    }
  }, [onViewed, products.length])

  const groups = useMemo(
    () =>
      GROUPS.map((group) => ({
        ...group,
        items: products.filter((product) => statusOf(product) === group.key)
          .sort((a,b) => a.best_before.localeCompare(b.best_before)),
      })).filter((group) => group.items.length > 0),
    [products],
  )

  return (
    <div className="dialog" role="dialog" aria-modal="true" aria-label="Требуют внимания">
      <button className="dialog__backdrop" type="button" onClick={onClose} aria-label="Закрыть" />

      <div className="dialog__sheet">
        <div className="dialog__grabber" aria-hidden="true" />

        <h2 className="dialog__title">Требуют внимания</h2>

        <div className="notifications__panel">
          {mealStatus && <p role="status">{mealStatus}</p>}
          {dishes.length > 0 && <section className="notifications__group notifications__group--soon">
            <h3 className="notifications__head"><ClockIcon />Готовые блюда · {dishes.length}</h3>
            <ul className="notifications__list">
              {dishes.map(({row,warning})=><li key={row.id} className="notifications__item">
                <strong>{row.name}</strong><div>{warning}</div>
              </li>)}
            </ul>
            <button className="btn btn--primary" type="button" onClick={onMeals}>Открыть календарь еды</button>
          </section>}
          {groups.length === 0 && !dishes.length && !mealStatus ? (
            <p className="notifications__empty">Всё в порядке</p>
          ) : (
            groups.map((group) => (
              <section className={`notifications__group notifications__group--${group.key}`} key={group.key}>
                <h3 className="notifications__head">
                  {group.icon}
                  {group.title} · {group.items.length}
                </h3>
                <ul className="notifications__list">
                  {group.items.map((product) => (
                    <li className="notifications__item" key={product.id}>
                      <strong>{displayProductName(product.name)}</strong> · до {product.best_before.split('-').reverse().join('.')}
                      <div>{product.needs_review ? 'Уточните остаток' :
                        formatNumber(product.remaining) + ' ' + product.unit}</div>
                      {group.key === 'soon' && recipeIdeas(product, recipes || [], daysUntil(product.best_before))
                        .map(idea => <div key={idea.id}>
                          {idea.name} · на {idea.portions} порц. нужно {formatNumber(idea.need)} {product.unit}
                          {!idea.enough && ' (этой партии недостаточно)'}
                        </div>)}
                    </li>
                  ))}
                </ul>
              </section>
            ))
          )}
        </div>

        <button className="btn btn--primary" type="button" onClick={onGo}>
          Перейти в кладовую
        </button>
        {recipes === null && <p role="status">Не удалось загрузить рецепты</p>}
      </div>
    </div>
  )
}
