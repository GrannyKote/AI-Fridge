import { useEffect, useRef, useState } from 'react'
import { readyVoiceDraft } from '../lib/readyVoiceDraft.js'
import { startVoice, voiceNotice, voiceSupported } from '../lib/voiceInput.js'
import '../styles/readyVoiceDraft.css'

export function ReadyVoicePreview({draft, disabled, onApply}) {
  const {name, total_g:total, serving_g:size} = draft
  return <div className="ready-voice-preview">
    <div role="status">
      <strong>{name}</strong>
      <div>Всего {total} г · порция {size} г</div>
      <div>Порций: {Math.ceil(total / size)}
        {total % size > 0 && ' · последняя ' + total % size + ' г'}
      </div>
    </div>
    <small>Это черновик. Перенос заменит название и вес в форме. Проверьте их и укажите срок годности самостоятельно.</small>
    <button type="button" disabled={disabled} onClick={onApply}>Перенести в форму</button>
  </div>
}

export function ReadyVoiceDraft({onDraft, disabled = false}) {
  const panel = useRef(null)
  const cancel = useRef(null)
  const [listening, setListening] = useState(false)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [draft, setDraft] = useState(null)

  useEffect(() => {
    function stopHidden() {
      if (document.hidden) cancel.current?.()
    }
    document.addEventListener('visibilitychange', stopHidden)
    return () => {
      document.removeEventListener('visibilitychange', stopHidden)
      cancel.current?.()
    }
  }, [])
  useEffect(() => { if (disabled) cancel.current?.() }, [disabled])

  function change(value) {
    setText(value)
    setDraft(null)
    setError('')
  }
  function check(value) {
    change(value)
    try { setDraft(readyVoiceDraft(value)) }
    catch (err) { setError(err.message) }
  }
  function record() {
    if (listening) return cancel.current?.()
    change(text)
    setListening(true)
    cancel.current = startVoice({onText:check, onError:setError, onEnd:() => setListening(false)})
  }
  function apply() {
    if (!draft || disabled || listening) return
    onDraft(draft)
    change('')
    panel.current.open = false
  }

  return <details ref={panel} className="ready-voice"
    onToggle={e => { if (!e.currentTarget.open) cancel.current?.() }}>
    <summary>Заполнить голосом или текстом</summary>
    <small>{voiceSupported() ? voiceNotice : 'Распознавание речи недоступно. Введите фразу вручную.'}</small>
    <label>Название, общий вес и порция
      <textarea rows={2} maxLength={512} autoComplete="off" placeholder="Овсяная каша, 600 граммов, порция 200"
        disabled={disabled || listening} value={text} onChange={e => change(e.target.value)} />
    </label>
    {voiceSupported() && <button type="button" disabled={disabled} onClick={record}>
      {listening ? 'Остановить запись' : 'Продиктовать'}
    </button>}
    <button type="button" disabled={disabled || listening || !text.trim()}
      onClick={() => check(text)}>Разобрать фразу</button>
    {listening && <p role="status">Слушаю…</p>}
    {error && <p role="alert">{error}</p>}
    {draft && <ReadyVoicePreview draft={draft} disabled={disabled} onApply={apply} />}
  </details>
}
