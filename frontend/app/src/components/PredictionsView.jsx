import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../auth/useAuth.js'
import { displayProductName } from '../lib/pantry.js'
import { confirmPrediction, estimateAmount, estimateDate, loadPredictions } from '../lib/predictions.js'
import { notifyPurchaseChanged, usePurchaseChanged } from '../lib/purchaseEvents.js'
import { BarsIcon, CalendarIcon, CartIcon, RefreshIcon } from './icons.jsx'
import { PageState } from './PageState.jsx'
import { PredictionFeedback } from './PredictionFeedback.jsx'
import '../styles/predictions.css'

function StockEstimate({product}) {
  const review = product.reliability !== 'ok'
  const rate = product.daily_usage == null ? null : Number(product.daily_usage.toPrecision(4))
  return (
    <article className="panel prediction-card">
      <header className="prediction-row">
        <h3>{displayProductName(product.name)}</h3>
        <span className={'prediction-tag' + (review ? ' prediction-tag--review' : '')}>
          {review ? 'Сверьте остаток' : 'Остаток учтён'}
        </span>
      </header>
      <dl className="prediction-values">
        <div><dt>В запасе</dt>
          <dd>{review ? 'Нужно уточнить' : estimateAmount(product.remaining,product.unit)}</dd>
        </div>
        <div><dt>В среднем за день</dt>
          <dd>{estimateAmount(rate,product.unit)}</dd>
        </div>
        <div><dt>Запас закончится</dt>
          <dd>{estimateDate(review ? null : product.runout_date)}</dd>
        </div>
        <div><dt>Ближайший срок годности</dt>
          <dd>{review ? 'Нужно уточнить' : estimateDate(product.earliest_expiry,'Не указан')}</dd>
        </div>
      </dl>
      {review && <p className="prediction-caution">{product.reasons[0]} <Link to="/pantry">В кладовую</Link></p>}
      <details className="prediction-reasons">
        <summary>Как считали</summary>
        <p>Дней наблюдения: {product.observed_days}. Из них с расходом: {product.usage_days}.</p>
        {product.reasons.slice(review ? 1 : 0).map(reason => <p key={reason}>{reason}</p>)}
      </details>
    </article>
  )
}

export function PredictionReport({data, busy, onRefresh, onConfirm, issue}) {
  const [selection,setSelection] = useState(null)
  const {group_id:groupId, recommendations, products, cold_start:cold} = data
  const reviewCount = products.filter(product => product.reliability !== 'ok').length
  return (
    <div className="predictions">
      <section className="panel prediction-card prediction-overview">
        <header className="prediction-row">
          <h2 className="panel__title"><CalendarIcon />Следующая закупка</h2>
          <button type="button" className="btn btn--link" disabled={busy} onClick={onRefresh}>
            <RefreshIcon />Обновить
          </button>
        </header>
        <strong className="prediction-date">{estimateDate(data.next_purchase_date,'Нет оценки даты')}</strong>
        <p>{data.purchase_reason}</p>
        <small>Расчёт на {estimateDate(data.as_of)} по записям вашей семьи. Это ориентир, не назначенная дата.</small>
        {cold && <div className="prediction-prompt">
          <strong>Для прогноза пока недостаточно данных</strong>
          <p>Отмечайте расход в кладовой. Нужны записи хотя бы в три разных дня за последние 28 дней и неделя наблюдений.</p>
          <Link to={products.length ? '/pantry' : '/pantry?add=1'}>
            {products.length ? 'Открыть кладовую' : 'Добавить продукт'}
          </Link>
        </div>}
        {reviewCount > 0 && <p className="prediction-caution">
          Сверьте остатки в кладовой: {reviewCount}. Для этих продуктов докупку не предлагаем.
        </p>}
        <Link to="/shopping">{cold ? 'Составить список вручную' : 'Открыть покупки'}</Link>
      </section>
      {!cold && <section>
        <h2 className="group__head"><CartIcon />Что докупить на {data.horizon_days} дней</h2>
        {!recommendations.length && <p>Пока нет предложений. Можно <Link to="/shopping">составить список вручную</Link>.</p>}
        <div className="group__list">
          {recommendations.map(item => {
            const selected = selection === item.product_id
            const name = displayProductName(item.name)
            const amount = estimateAmount(item.quantity,item.unit)
            return (
              <article className="panel prediction-card" key={item.product_id}>
                <header className="prediction-row">
                  <h3>{name}</h3>
                  <strong className="prediction-amount">{amount}</strong>
                </header>
                <p>{item.reason}</p>
                {!selected ? (
                  <button type="button" className="btn btn--ghost" disabled={busy || !!issue}
                    onClick={() => setSelection(item.product_id)} aria-label={'В покупки: ' + name + ', ' + amount}>
                    <CartIcon />В покупки
                  </button>
                ) : (
                  <div className="prediction-prompt">
                    <strong>Добавить в {data.purchase_id ? 'текущий' : 'новый'} список: {name}, {amount}?</strong>
                    <p>Сначала проверим актуальность предложения. Остатки в кладовой не изменятся.</p>
                    {issue ? <>
                      <p role="alert" className="field__error">{issue}</p>
                      <Link to="/shopping">Сверить покупки</Link>
                      <button type="button" className="btn btn--ghost" onClick={onRefresh}>Обновить прогноз</button>
                    </> : <div className="prediction-actions">
                      <button type="button" className="btn btn--primary" disabled={busy} onClick={() => onConfirm(item)}>
                        {busy ? 'Проверяем…' : 'Подтвердить'}
                      </button>
                      <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => setSelection(null)}>
                        Отмена
                      </button>
                    </div>}
                  </div>
                )}
                <PredictionFeedback groupId={groupId} productId={item.product_id} />
              </article>
            )
          })}
        </div>
      </section>}
      {products.length > 0 && <section>
        <h2 className="group__head"><BarsIcon />Расход и запас</h2>
        <p className="prediction-explanation">Дата окончания запаса показывает, когда семья может израсходовать продукт. Срок годности смотрите отдельно.</p>
        <div className="group__list">
          {products.map(product => <StockEstimate product={product} key={product.product_id} />)}
        </div>
      </section>}
    </div>
  )
}

function FamilyPredictions({user,groupId}) {
  const [data,setData] = useState(null)
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(false)
  const [issue,setIssue] = useState('')
  const [notice,setNotice] = useState('')
  const reading = useRef(null)
  const writing = useRef(null)

  const load = useCallback(async () => {
    if (writing.current) return
    reading.current?.abort()
    const controller = new AbortController()
    reading.current = controller
    setError('')
    setIssue('')
    setData(null)
    try {
      const latest = await loadPredictions(groupId,controller.signal)
      if (!controller.signal.aborted) setData(latest)
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message)
    }
  }, [groupId])

  useEffect(() => {
    load()
    return () => {
      reading.current?.abort()
      writing.current?.abort()
    }
  }, [load])
  usePurchaseChanged(load)

  async function confirm(item) {
    if (writing.current || issue) return
    const controller = new AbortController()
    writing.current = controller
    setBusy(true)
    setNotice('')
    try {
      await confirmPrediction(user,data,item,controller.signal)
      if (controller.signal.aborted) return
      setNotice('В покупки добавлено: ' + item.name + ', ' + estimateAmount(item.quantity,item.unit) + '.')
      writing.current = null
      notifyPurchaseChanged()
    } catch (err) {
      if (!controller.signal.aborted) setIssue(err.message)
    } finally {
      writing.current = null
      setBusy(false)
    }
  }

  return <>
    {notice && <p className="prediction-notice" role="status">{notice} <Link to="/shopping">К списку</Link></p>}
    {error ? <PageState title="Не удалось получить прогноз" detail={error} onRetry={load} />
      : data ? <PredictionReport data={data} busy={busy} onRefresh={load} onConfirm={confirm} issue={issue} />
        : <PageState loading title="Проверяем историю покупок и расход…" />}
  </>
}

export function PredictionsView({groupId}) {
  const {user} = useAuth()
  return <FamilyPredictions key={user.id + ':' + groupId} groupId={groupId} user={user} />
}
