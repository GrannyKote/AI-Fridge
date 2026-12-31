import { useEffect, useState } from 'react'
import { request } from '../api/client.js'
import { AdminShell } from '../components/AdminShell.jsx'
import { aliasEdit } from '../lib/adminProducts.js'
import '../styles/adminProducts.css'

const root = '/admin/products'
const post = (path, body) => request(root + path, { method: 'POST', body })
const samples = ['Молоко паст. 2,5% 2 × 0,5 л', 'Кеф. 1% 900 мл', 'Рис басм. 800 г', 'Яйца С1 10 шт']
const statuses = { unknown: 'Совпадений нет', ambiguous: 'Несколько совпадений', suggested: 'Одно совпадение' }
const number = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 6 })
const time = new Intl.DateTimeFormat('ru-RU', { dateStyle: 'short', timeStyle: 'short' })

export function Recognition({ result }) {
  const a = result.amount
  return (
    <div className="ap-recognition">
      <strong>{statuses[result.status]}</strong>
      {result.candidates.map(c => (
        <span key={c.base_product_id + ':' + c.variant_id}>{c.name} · {c.category}</span>
      ))}
      <span>{a
        ? number.format(a.count) + ' × ' + number.format(a.size) + ' ' + a.unit + ' = ' +
          number.format(a.quantity) + ' ' + a.base_unit
        : 'Количество и единица не определены'}</span>
    </div>
  )
}

export function AliasPreview({ preview, cancel, confirm, busy }) {
  const undo = preview.undo_of != null
  return (
    <section className="ap-box" aria-label="Последствия изменения">
      <h2>{undo ? 'Отмена изменения № ' + preview.undo_of : 'Проверка перед сохранением'}</h2>
      <p>{preview.operation === 'add' ? 'Добавить' : 'Удалить'} связь «{preview.key}» с
        продуктом «{preview.base}»{preview.variant && ', вариант «' + preview.variant + '»'}.</p>
      <div className="ap-comparison">
        <div>Сейчас · связей: {preview.count_before}<Recognition result={preview.before} /></div>
        <div>После · связей: {preview.count_after}<Recognition result={preview.after} /></div>
      </div>
      {preview.after.status === 'ambiguous' && <p className="ap-warning">Название станет неоднозначным.
        При распознавании понадобится выбрать продукт.</p>}
      <p>Изменится общий поиск и распознавание новых строк с этим названием для всех семей.
        Личные правила имеют приоритет. Запасы и прошлые покупки не изменятся.</p>
      <div className="ap-actions">
        <button type="button" className="btn btn--ghost" onClick={cancel} disabled={busy}>Назад</button>
        <button type="button" className="btn btn--primary" onClick={confirm} disabled={busy}>
          {undo ? 'Подтвердить отмену' : 'Применить для всех'}
        </button>
      </div>
    </section>
  )
}

export default function AdminProductsPage() {
  const [text, setText] = useState(samples[0])
  const [query, setQuery] = useState('')
  const [catalog, setCatalog] = useState(null)
  const [result, setResult] = useState(null)
  const [choice, setChoice] = useState(null)
  const [preview, setPreview] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [revision, setRevision] = useState(0)
  const base = catalog?.bases.find(b => b.id === choice?.base)
  const variant = base?.variants.find(v => v.id === choice.variant)
  const edit = base && result ? aliasEdit(result, base.id, choice.variant) : null
  useEffect(() => {
    if (preview || error || notice) window.scrollTo(0, 0)
  }, [preview, error, notice])
  const units = [...new Set(catalog?.products.filter(p => p.base_product_id === base?.id &&
    (!choice?.variant || p.variant_id === choice.variant) && p.unit).map(p => p.unit))]

  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    request(root + '?q=' + encodeURIComponent(query), { signal }).then(data => {
      if (!signal.aborted) setCatalog(data)
    }).catch(err => { if (!signal.aborted) setError(err.message) })
    return () => controller.abort()
  }, [query, revision])

  async function run(fn) {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await fn()
    } catch (err) {
      setPreview(null)
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  function example(value) {
    setText(value)
    setResult(null)
    setError('')
    setNotice('')
  }

  function search(event) {
    event.preventDefault()
    setQuery(new FormData(event.currentTarget).get('q').trim())
    setChoice(null)
    setCatalog(null)
    setError('')
    setRevision(r => r + 1)
  }

  function review(changeId) {
    run(async () => {
      const data = changeId
        ? await post('/changes/' + changeId + '/preview')
        : await post('/preview', edit)
      setPreview(data)
      window.scrollTo(0, 0)
    })
  }

  function confirm() {
    run(async () => {
      const { undo_of: id, ticket } = preview
      const saved = id ? await post('/changes/' + id + '/undo', { ticket }) : await post('/apply', { ticket, edit })
      setPreview(null)
      setNotice(id ? 'Изменение отменено.' : 'Связь обновлена. Изменение № ' + saved.id + '.')
      setResult(null)
      setChoice(null)
      setCatalog(null)
      setQuery('')
      setRevision(r => r + 1)
    })
  }

  return (
    <AdminShell title="Продукты и распознавание">
      <div className="ap-editor" aria-busy={busy}>
        {error && <p className="ap-warning" role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        {preview ? <AliasPreview preview={preview} busy={busy} cancel={() => setPreview(null)} confirm={confirm} /> : (
          <fieldset disabled={busy}>
            <section className="ap-box">
              <h2>Пример строки чека</h2>
              <p>Используйте только вымышленные названия без личных данных, кодов и реквизитов.</p>
              <div className="ap-actions">{samples.map(s =>
                <button type="button" key={s} className="btn btn--ghost" onClick={() => example(s)}>{s}</button>)}</div>
              <form onSubmit={event => {
                event.preventDefault()
                run(async () => setResult(await post('/inspect', { text })))
              }}>
                <input aria-label="Вымышленная строка чека" required value={text} maxLength={512}
                  autoComplete="off" onChange={e => example(e.target.value)} />
                <button className="btn btn--primary" disabled={!text.trim()}>Проверить</button>
              </form>
              {result && <div aria-live="polite">
                <p>Название: «{result.normalized}» · прямых связей: {result.aliases.length}</p>
                {result.stem_aliases.length > 0 && <p>Есть синоним основы без процента жирности.</p>}
                <Recognition result={result} />
                {result.undo_id && <button className="btn btn--link" onClick={() => review(result.undo_id)}>
                  Проверить отмену № {result.undo_id}
                </button>}
              </div>}
            </section>
            <section className="ap-box">
              <h2>Общий справочник</h2>
              <form onSubmit={search}>
                <input name="q" type="search" defaultValue={query} aria-label="Поиск по справочнику"
                  placeholder="Продукт, вариант или синоним" maxLength={512} />
                <button className="btn btn--ghost">Найти</button>
              </form>
              {!catalog && !error && <p>Загрузка…</p>}
              {catalog && <>
                {catalog.more && <p>Показаны первые совпадения. Уточните запрос.</p>}
                {catalog.products.length > 0 && <details>
                  <summary>Общие товары ({catalog.products.length})</summary>
                  {catalog.products.map(p => <p key={p.id}>{p.name} · {p.unit || 'без единицы'}</p>)}
                </details>}
                {catalog.bases.length === 0 ? <p>Нет подходящих базовых продуктов.</p> : (
                  <label>Базовый продукт
                    <select value={base?.id ?? ''} onChange={e => setChoice({ base: Number(e.target.value), variant: null })}>
                      <option value="">Выберите продукт</option>
                      {catalog.bases.map(b => <option key={b.id} value={b.id}>{b.name} · {b.category}</option>)}
                    </select>
                  </label>
                )}
                {base && <>
                  <p>Базовый срок: {base.expires_in} дн. Используется для расчёта, если дата на упаковке неизвестна.</p>
                  <label>Вариант
                    <select value={choice.variant ?? ''} onChange={e => setChoice({
                      base: base.id, variant: Number(e.target.value) || null,
                    })}>
                      <option value="">Только базовый продукт</option>
                      {base.variants.map(v => <option key={v.id} value={v.id}>{v.name}</option>)}
                    </select>
                  </label>
                  <p>Единицы найденных товаров: {units.join(', ') || 'нет данных'}</p>
                  <p>Синонимы: {base.aliases.filter(a => a.variant_id === choice.variant).map(a => a.name).join(', ') || 'нет'}</p>
                  {edit ? <>
                    <p>«{result.normalized}» → {variant?.name || base.name}</p>
                    <button className="btn btn--primary" onClick={() => review(null)}>
                      {edit.operation === 'add' ? 'Проверить добавление связи' : 'Проверить удаление связи'}
                    </button>
                  </> : <p>Проверьте пример выше, чтобы сопоставить его с продуктом.</p>}
                </>}
              </>}
            </section>
            {catalog?.history.length > 0 && <section className="ap-box">
              <h2>Последние изменения</h2>
              <p>Можно отменить последнее изменение каждого названия. Перед отменой проверьте последствия.</p>
              {catalog.history.map(c => <div className="ap-actions" key={c.id}>
                <span>№ {c.id} · {time.format(new Date(c.created_at))} · {c.name_key}</span>
                <button className="btn btn--ghost" onClick={() => review(c.id)}>Проверить отмену</button>
              </div>)}
            </section>}
          </fieldset>
        )}
      </div>
    </AdminShell>
  )
}
