import { parseFoodVoice } from './foodVoice.js'

const types = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4', 'audio/webm']
const limit = 960 * 1024

// A grammar check, not an estimate of the speech model's accuracy.
export function clipWarning(text) {
  try { parseFoodVoice(text) }
  catch (error) { return 'Проверьте расшифровку. ' + error.message }
  return ''
}

export function recordingType(Recorder = globalThis.MediaRecorder) {
  return types.find(type => Recorder?.isTypeSupported?.(type))
}

export function checkClip(blob) {
  if (!blob?.size) throw new Error('Запись пустая. Повторите попытку.')
  if (blob.size > limit) throw new Error('Выберите запись до 960 КиБ.')
  if (!/^audio\/(?:webm|ogg|mp4|wav|x-wav)(?:;|$)/i.test(blob.type))
    throw new Error('Нужна запись WebM, Ogg, MP4 или WAV.')
  return blob
}

// Own the tracks even if permission arrives after the panel was closed.
export function captureClip({ media, Recorder, onStart, onClip, onError }) {
  let stream, recorder, timer, closed = false
  const parts = []
  function release() {
    clearTimeout(timer)
    stream?.getTracks().forEach(track => track.stop())
    stream = null
  }
  function stop() {
    if (recorder?.state === 'recording') recorder.stop()
    release()
  }
  function cancel() {
    closed = true
    stop()
    parts.length = 0
  }
  function fail() {
    if (closed) return
    cancel()
    onError('Не удалось записать голос. Проверьте доступ к микрофону или выберите файл.')
  }
  async function start() {
    try {
      stream = await media.getUserMedia({audio:true})
      if (closed) return release()
      recorder = new Recorder(stream, {mimeType:recordingType(Recorder),audioBitsPerSecond:64000})
      recorder.ondataavailable = event => {
        if (!closed && event.data.size) parts.push(event.data)
      }
      recorder.onerror = fail
      recorder.onstop = () => {
        release()
        if (closed) return
        closed = true
        onClip(new Blob(parts,{type:parts[0]?.type || recorder.mimeType}))
        parts.length = 0
      }
      recorder.start()
      timer = setTimeout(stop, 10000)
      onStart()
    } catch { fail() }
  }
  start()
  return {stop,cancel}
}
