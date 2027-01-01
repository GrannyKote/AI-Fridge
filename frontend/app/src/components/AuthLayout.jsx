import { useLayoutEffect, useRef } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeftIcon, LogoMark } from './icons.jsx'
import { PilotDocumentsLink } from './PilotDocumentsLink.jsx'
import '../styles/auth.css'

export function AuthLayout({ title, subtitle, backTo, children }) {
  const heading = useRef(null)
  useLayoutEffect(() => {
    const previous = document.title
    document.title = title + ' · ПродуктыДома'
    heading.current.focus()
    return () => { document.title = previous }
  }, [title])

  return (
    <main className="auth">
      <div className="auth__card">
        <header className="auth__head">
          {backTo ? (
            <Link className="auth__back" to={backTo}>
              <ArrowLeftIcon />
              Назад
            </Link>
          ) : (
            <LogoMark className="auth__logo" />
          )}

          <h1 className="auth__title" ref={heading} tabIndex={-1}>{title}</h1>
          <p className="auth__subtitle">{subtitle}</p>
        </header>

        {children}
        <PilotDocumentsLink />
      </div>
    </main>
  )
}
