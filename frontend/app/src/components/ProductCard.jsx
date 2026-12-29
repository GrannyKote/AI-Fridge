import { CheckIcon, TrashIcon, UtensilsIcon } from './icons.jsx'
import { packageLabel } from '../lib/packages.js'
import {
  badgeTextOf,
  categoryView,
  displayProductName,
  formatAmount,
  formatPrice,
  statusOf,
} from '../lib/pantry.js'

export function ProductCard({
  product,
  selected = false,
  actionsDisabled = false,
  onToggleSelect,
  onAction,
  onEdit,
}) {
  const status = statusOf(product)
  const name = displayProductName(product.name)
  const { emoji, tone } = categoryView(product.category, product.category_id ?? 0)
  const subtitle = [product.storage_place, product.brand, packageLabel(product.package), formatPrice(product.price)]
    .filter(Boolean).join(' · ')
  const amount = product.needs_review ? 'Нужно сверить' : formatAmount(product)

  return (
    <article
      className={`card card--${status}${selected ? ' card--selected' : ''}`}
      aria-label={name}
    >
      <button
        className={`card__thumb card__thumb--${tone}${selected ? ' is-selected' : ''}`}
        type="button"
        onClick={() => onToggleSelect?.(product)}
        aria-label={selected ? `Снять выбор «${name}»` : `Выбрать «${name}»`}
        aria-pressed={selected}
      >
        {selected ? <CheckIcon /> : emoji}
      </button>

      <div className="card__body">
        <button
          className="card__title card__title-btn"
          type="button"
          disabled={actionsDisabled || !onEdit}
          onClick={() => onEdit?.(product)}
          aria-label={`Редактировать «${name}»`}
          aria-describedby={`stock-${product.id}`}
        >
          <span>{name}</span>
          <span className="card__amount">{amount}</span>
        </button>
        <p className="card__meta" id={`stock-${product.id}`}>
          <span className="sr-only">{amount}</span>
          <span className={`card__badge card__badge--${status}`}>{badgeTextOf(product)}</span>
          {subtitle && <span className="card__place">{subtitle}</span>}
        </p>
      </div>

      <div className="card__actions">
        <button
          className="icon-btn"
          type="button"
          disabled={actionsDisabled}
          onClick={() => onAction(product, 'use')}
          aria-label={`Использовать «${name}»`}
          title="Использовать"
        >
          <UtensilsIcon />
        </button>
        <button
          className="icon-btn icon-btn--danger"
          type="button"
          disabled={actionsDisabled}
          onClick={() => onAction(product, 'delete')}
          aria-label={`Удалить «${name}»`}
          title="Списать или удалить"
        >
          <TrashIcon />
        </button>
      </div>
    </article>
  )
}
