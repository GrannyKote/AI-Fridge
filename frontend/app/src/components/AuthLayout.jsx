import { Link } from 'react-router-dom'
import { ArrowLeftIcon } from './icons.jsx'
import { BrandLogo } from './BrandLogo.jsx'
import '../styles/auth.css'

export function AuthLayout({ title, subtitle, backTo, children }) {
  return (
    <div className="auth">
      <div className="auth__card">
        <header className="auth__head">
          <BrandLogo className="auth__logo" />
          {backTo ? (
            <Link className="auth__back" to={backTo}>
              <ArrowLeftIcon />
              Назад
            </Link>
          ) : null}

          <h1 className="auth__title">{title}</h1>
          <p className="auth__subtitle">{subtitle}</p>
        </header>

        {children}
      </div>
    </div>
  )
}
