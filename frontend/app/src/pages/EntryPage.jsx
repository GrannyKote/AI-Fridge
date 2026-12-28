import { useEffect } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { AuthLayout } from '../components/AuthLayout.jsx'
import { entries, entryVariant, trackEntry } from '../lib/entryExperiment.js'

export function EntryPage() {
  const variant = entryVariant(useLocation().search) || 'plan'
  const copy = entries[variant]
  useEffect(() => { trackEntry(variant,'view') }, [variant])
  return <AuthLayout title={copy.title} subtitle={copy.subtitle}>
    <article className="entry-example">
      <strong>ПродуктыДома</strong>
      <p>{copy.example}</p>
      <small>Количество можно исправить до подтверждения.</small>
    </article>
    <Link className="btn btn--primary" to={'/register?variant='+variant}
      onClick={() => trackEntry(variant,'start')}>{copy.action}</Link>
    <Link className="btn btn--ghost" to="/login">Уже есть аккаунт? Войти</Link>
  </AuthLayout>
}
