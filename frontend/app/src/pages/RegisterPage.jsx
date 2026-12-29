import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { entries, entryVariant, trackEntry } from '../lib/entryExperiment.js'
import { AuthLayout } from '../components/AuthLayout.jsx'
import { focusInvalidField } from '../lib/focusInvalidField.js'
import { FormAlert } from '../components/FormAlert.jsx'
import { TextField } from '../components/TextField.jsx'
import { useAuth } from '../auth/useAuth.js'
import { hasSeenGuestExample } from '../auth/registration.js'
import {
  PASSWORD_MIN,
  hasErrors,
  validateLogin,
  validatePassword,
  validatePasswordRepeat,
} from '../lib/validation.js'

export default function RegisterPage() {
  const { signUp, inviteCode } = useAuth()
  const location = useLocation()
  const variant = entryVariant(location.search)
  const fromStart = location.state?.fromStart && !inviteCode

  const [login, setLogin] = useState('')
  const [password, setPassword] = useState('')
  const [passwordRepeat, setPasswordRepeat] = useState('')
  const [errors, setErrors] = useState({ login: '', password: '', passwordRepeat: '' })
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)

  function clearError(field) {
    setErrors((current) => ({ ...current, [field]: '' }))
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (pending) return
    setFormError('')

    const nextErrors = {
      login: validateLogin(login),
      password: !password.trim() ? 'Введите пароль, а не только пробелы' :
        password.length > 256 ? 'Максимум 256 символов' : validatePassword(password),
      passwordRepeat: validatePasswordRepeat(password, passwordRepeat),
    }
    setErrors(nextErrors)

    if (hasErrors(nextErrors)) {
      focusInvalidField(event.currentTarget)
      return
    }

    setPending(true)
    try {
      // RequireGuest handles the redirect once the account becomes active.
      await signUp(login.trim(), password)
      trackEntry(variant,'registered')
    } catch (error) {
      setFormError(error.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <AuthLayout
      title="Регистрация"
      subtitle={inviteCode ? 'После регистрации вы сможете проверить приглашение в семью.' :
        entries[variant]?.subtitle || (hasSeenGuestExample()
          ? 'После регистрации откроется «Сегодня». Данные из примера не переносятся.'
          : 'После регистрации откроется пример без записи в вашу кладовую и список покупок. Его можно пропустить.')}
      backTo={variant ? '/start?variant='+variant : fromStart ? '/' : '/login'}
    >
      <form className="form" onSubmit={handleSubmit} noValidate>
        <TextField
          label="Логин"
          value={login}
          onChange={(value) => {
            setLogin(value)
            clearError('login')
          }}
          error={errors.login}
          hint="От 3 до 20 символов: латиница, цифры и знаки . _ -"
          placeholder="Например, ivan.petrov"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck="false"
          enterKeyHint="next"
        />

        <TextField
          label="Пароль"
          type="password"
          value={password}
          onChange={(value) => {
            setPassword(value)
            clearError('password')
            clearError('passwordRepeat')
          }}
          error={errors.password}
          hint={`Минимум ${PASSWORD_MIN} символов`}
          placeholder="Придумайте пароль"
          autoComplete="new-password"
          enterKeyHint="next"
        />

        <TextField
          label="Повторить пароль"
          type="password"
          value={passwordRepeat}
          onChange={(value) => {
            setPasswordRepeat(value)
            clearError('passwordRepeat')
          }}
          error={errors.passwordRepeat}
          placeholder="Введите пароль ещё раз"
          autoComplete="new-password"
          enterKeyHint="go"
        />

        <FormAlert>{formError}</FormAlert>

        <button className="btn btn--primary auth__submit" type="submit" disabled={pending}>
          {pending ? 'Создаём аккаунт...' : 'Зарегистрироваться'}
        </button>
      </form>

      <div className="auth__footer">
        <p className="auth__note">
          Уже есть аккаунт?{' '}
          <Link className="btn btn--link" to="/login" state={{ fromStart }}>
            Войти
          </Link>
        </p>
      </div>
    </AuthLayout>
  )
}
