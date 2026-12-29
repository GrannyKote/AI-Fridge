import { useEffect, useRef, useState } from 'react'
import { request } from '../api/client.js'
import { captureClip, checkClip, recordingType } from '../lib/voiceClip.js'

export function VoiceClip({groupId,onText,disabled,lock}) {
  const [available,setAvailable] = useState(false)
  const [phase,setPhase] = useState('idle')
  const [error,setError] = useState('')
  const [clip,setClip] = useState(null)
  const file = useRef(null)
  const capture = useRef(null)
  const upload = useRef(null)
  const route = '/groups/'+groupId+'/speech'
  useEffect(()=>{
    const controller = new AbortController()
    request(route+'/status',{signal:controller.signal})
      .then(result=>{ if (!controller.signal.aborted) setAvailable(result?.available === true) })
      .catch(()=>{})
    return ()=>{
      controller.abort()
      capture.current?.cancel()
      upload.current?.abort()
      lock(false)
    }
  },[route,lock])
  if (!available) return null
  const canRecord = navigator.mediaDevices?.getUserMedia && recordingType()
  function reset() {
    capture.current?.cancel()
    upload.current?.abort()
    setError('')
    setPhase('idle')
    setClip(null)
    lock(false)
  }
  function accept(blob) {
    try {
      setClip(checkClip(blob))
      setError('')
      lock(true)
      setPhase('ready')
    } catch (err) { reset(); setError(err.message) }
  }
  function record() {
    setError('')
    lock(true)
    setPhase('waiting')
    capture.current = captureClip({media:navigator.mediaDevices, Recorder:MediaRecorder,
      onStart:()=>setPhase('recording'), onClip:accept,
      onError:message=>{reset();setError(message)}})
  }
  async function send() {
    const controller = new AbortController()
    upload.current = controller
    setPhase('sending')
    setError('')
    const form = new FormData()
    form.append('file',clip,'voice')
    try {
      const result = await request(route,{method:'POST',form,signal:controller.signal})
      if (controller.signal.aborted) return
      if (!result?.text?.trim()) throw new Error('Речь не распознана.')
      reset()
      onText(result.text.trim())
    } catch (err) {
      if (!controller.signal.aborted) { setPhase('ready'); setError(err.message) }
    }
  }
  return <div className="food-note__row" role="group" aria-label="Запись на сервере приложения">
    <strong>Голосовая заметка</strong>
    <small>Запишите до 10 секунд или выберите аудио до 12 секунд и 960 КиБ.
      Запись уйдёт на сервер приложения только по кнопке «Отправить на расшифровку».</small>
    {phase!=='idle' && <p role="status">{{
      waiting:'Разрешите доступ к микрофону.',recording:'Идёт запись…',
      ready:'Запись готова. Расшифровка добавится к тексту в поле. Проверьте названия и количество.',sending:'Распознаём речь…',
    }[phase]}</p>}
    {error && <p role="alert">{error}</p>}
    <div className="food-note__actions">
      {phase==='idle' ? <>
        {canRecord && <button type="button" className="btn btn--ghost" disabled={disabled} onClick={record}>Записать голос</button>}
        <input ref={file} type="file" hidden accept="audio/webm,audio/ogg,audio/mp4,audio/wav,audio/x-wav"
          onChange={e=>{ const audio=e.target.files?.[0]; e.target.value=''; if (audio) accept(audio) }} />
        <button type="button" className="btn btn--ghost" disabled={disabled} onClick={()=>file.current.click()}>Выбрать аудио</button>
      </> : <>
        {phase==='recording' && <button type="button" className="btn btn--primary" onClick={()=>capture.current.stop()}>Остановить</button>}
        {phase==='ready' && <button type="button" className="btn btn--primary" onClick={send}>Отправить на расшифровку</button>}
        <button type="button" className="btn btn--ghost" onClick={reset}>{phase==='sending'?'Прервать ожидание':'Отменить запись'}</button>
      </>}
    </div>
  </div>
}
