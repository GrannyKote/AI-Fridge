import { createContext, useContext, useEffect, useState } from 'react'
import { request } from '../api/client.js'
import '../styles/prediction-feedback.css'

const Opinions = createContext(null)
const choices = [
  ['useful', 'Полезно'],
  ['unneeded', 'Не нужно'],
  ['wrong_stock', 'Остаток неверный'],
]

// Один запрос для всех рекомендаций. При смене семьи состояние сбрасывается.
export function FeedbackProvider({ groupId, children }) {
  return <FeedbackState key={groupId} groupId={groupId}>{children}</FeedbackState>
}

function FeedbackState({ groupId, children }) {
  const path = '/groups/' + groupId + '/prediction-feedback'
  const [ratings, setRatings] = useState(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    request(path, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setRatings(data) })
      .catch(e => { if (!controller.signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [path, attempt])

  async function update(productId, rating) {
    const result = await request(path + '/' + productId, { method: 'PUT', body: { rating } })
    setRatings(current => ({ ...current, [productId]: result.rating }))
  }

  return <Opinions.Provider value={{ ratings, update, groupId }}>
    {error && <div role="alert" className="rating-alert">
      Не удалось загрузить ваши оценки. {error}
      <button type="button" onClick={() => { setError(''); setAttempt(v => v + 1) }}>Повторить</button>
    </div>}
    {children}
  </Opinions.Provider>
}

export function PredictionFeedback({ groupId, productId }) {
  const context = useContext(Opinions)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  if (context?.groupId !== groupId || !context?.ratings || !productId) return null
  const current = context.ratings[productId]

  async function rate(value) {
    setError('')
    setBusy(true)
    setSaved(false)
    try {
      await context.update(productId, value)
      setSaved(true)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return <details className="product-rating">
    <summary>{current ? 'Ваша оценка: ' + choices.find(([v]) => v === current)?.[1] : 'Оценить совет'}</summary>
    <p>Оценку видите только вы. Она не меняет запасы или список покупок.</p>
    <div role="group" aria-label="Оценить рекомендацию">
      {choices.map(([value, label]) => <button key={value} type="button" disabled={busy}
        aria-pressed={current === value} onClick={() => rate(value)}>{label}</button>)}
      {current && <button type="button" disabled={busy} onClick={() => rate(null)}>Снять оценку</button>}
    </div>
    <span role="status">{busy ? 'Сохраняем…' : saved && (current ? 'Оценка сохранена' : 'Оценка удалена')}</span>
    {error && <span role="alert">{error}</span>}
  </details>
}
