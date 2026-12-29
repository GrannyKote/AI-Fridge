import { useEffect, useId, useRef, useState } from 'react'
import { feedbackApi } from '../api/client.js'
import { attachmentError, imageTypes, maxImages } from '../lib/feedbackFiles.js'
import { CameraIcon, TrashIcon } from './icons.jsx'
import { FormAlert } from './FormAlert.jsx'
import '../styles/dialog.css'

export function FeedbackDialog({ onClose, onSent }) {
  const textId = useId()
  const fileId = useId()
  const fileRef = useRef(null)
  const [text, setText] = useState('')
  const [files, setFiles] = useState([])
  const [previews, setPreviews] = useState([])
  const [error, setError] = useState('')
  const [fileError, setFileError] = useState('')
  const [formError, setFormError] = useState('')
  const [pending, setPending] = useState(false)

  useEffect(() => {
    function handleKeyDown(event) {
      if (event.key === 'Escape' && !pending) {
        onClose()
      }
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [onClose,pending])

  useEffect(() => {
    const urls = files.map((file) => URL.createObjectURL(file))
    setPreviews(urls)
    return () => urls.forEach((url) => URL.revokeObjectURL(url))
  }, [files])

  function addFiles(selected) {
    const problem = attachmentError(files, selected)
    setFileError(problem)
    if (!problem) setFiles((current) => [...current, ...selected])
  }

  function removeFile(index) {
    setFiles((current) => current.filter((_, itemIndex) => itemIndex !== index))
    setFileError('')
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (pending) return
    setFormError('')

    const message = text.trim()
    if (!message) {
      setError('Введите текст отзыва')
      return
    }

    setPending(true)
    try {
      const ticket = await feedbackApi.create(message, files)
      onSent(ticket)
    } catch (submitError) {
      setFormError(submitError.message)
    } finally {
      setPending(false)
    }
  }

  return (
    <div className="dialog" role="dialog" aria-modal="true" aria-labelledby="feedback-title">
      <button className="dialog__backdrop" type="button" disabled={pending} onClick={onClose} aria-label="Закрыть" />

      <div className="dialog__sheet">
        <div className="dialog__grabber" aria-hidden="true" />

        <h2 className="dialog__title" id="feedback-title">
          Обратная связь
        </h2>
        <p className="dialog__subtitle">Администратор увидит ваш логин, текст и выбранные изображения.
          Не отправляйте пароли, контакты или целые чеки. Скройте личные данные на снимках.</p>

        <form className="form" onSubmit={handleSubmit} noValidate>
          <div className={`field${error && !text.trim() ? ' field--invalid' : ''}`}>
            <label className="field__label" htmlFor={textId}>
              Отзыв
            </label>
            <div className="field__control">
              <textarea
                id={textId}
                disabled={pending}
                aria-invalid={!!error}
                className="field__input field__textarea"
                value={text}
                onChange={(event) => {
                  setText(event.target.value)
                  setError('')
                }}
                placeholder="Что вы хотели сделать? На каком шаге возникла проблема?"
                rows={5}
                maxLength={4000}
              />
            </div>
            {error && <p className="field__error" role="alert">{error}</p>}
          </div>

          <div className="field">
            <span className="field__label" id={`${fileId}-label`}>
              Картинки
            </span>
            <div className="feedback__photos" role="group" aria-labelledby={`${fileId}-label`}>
              {files.map((file, index) => (
                <div className="feedback__photo" key={`${file.name}-${file.size}-${index}`}>
                  <img src={previews[index]} alt="" />
                  <button
                    className="feedback__remove"
                    type="button"
                    disabled={pending}
                    onClick={() => removeFile(index)}
                    aria-label={`Удалить ${file.name}`}
                  >
                    <TrashIcon />
                  </button>
                </div>
              ))}

              {files.length < maxImages && (
                <button
                  className="feedback__add"
                  type="button"
                  disabled={pending}
                  onClick={() => fileRef.current?.click()}
                >
                  <CameraIcon />
                  Добавить
                </button>
              )}
            </div>
            <input
              id={fileId}
              ref={fileRef}
              className="feedback__file"
              type="file"
              accept={imageTypes.join(',')}
              disabled={pending}
              multiple
              onChange={(event) => {
                addFiles(Array.from(event.target.files ?? []))
                event.target.value = ''
              }}
            />
            {fileError && <p className="field__error" role="alert">{fileError}</p>}
            <p className="field__hint">Необязательно. Выбрано: {files.length} из {maxImages}, до 5 МБ каждое.</p>
          </div>

          <FormAlert>{formError}</FormAlert>

          <button className="btn btn--primary" type="submit" disabled={pending}>
            {pending ? 'Отправляем...' : 'Отправить'}
          </button>
          <button type="button" className="btn btn--ghost" disabled={pending} onClick={onClose}>Отмена</button>
        </form>
      </div>
    </div>
  )
}
