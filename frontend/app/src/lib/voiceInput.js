export const voiceNotice = 'Браузер может отправить речь своему сервису распознавания. Запись начнётся только по кнопке. Можно ввести текст вручную.'

function speechEngine() {
  return globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition
}

export function voiceSupported() {
  return typeof speechEngine() === 'function'
}

// Только один фрагмент речи. Запрос разрешения происходит внутри жеста пользователя.
export function startVoice({onText, onError, onEnd}) {
  const Engine = speechEngine()
  let speech
  let ended = false
  function finish(error) {
    if (ended) return
    ended = true
    if (error) onError(error)
    onEnd()
  }
  function cancel() {
    if (ended) return
    finish()
    speech?.abort()
  }
  if (!Engine) {
    finish('Браузер не поддерживает распознавание речи. Введите текст вручную.')
    return cancel
  }
  try {
    speech = new Engine()
    speech.lang = 'ru-RU'
    speech.continuous = false
    speech.interimResults = false
    speech.maxAlternatives = 1
    speech.onresult = event => {
      if (ended) return
      const text = Array.from(event.results, result => result[0]?.transcript || '').join(' ').trim()
      if (text) onText(text)
      finish(text ? '' : 'Речь не разобрана. Попробуйте ещё раз или введите текст.')
    }
    speech.onerror = event => {
      const reasons = {
        'not-allowed':'Доступ к микрофону не разрешён.',
        'service-not-allowed':'Распознавание речи отключено.',
        'audio-capture':'Микрофон недоступен.',
        network:'Сервис распознавания недоступен.',
      }
      finish((reasons[event.error] || 'Речь не разобрана.') + ' Введите текст вручную.')
    }
    speech.onend = () => finish('Нет результата. Повторите запись или введите текст.')
    speech.start()
  } catch {
    finish('Не удалось включить микрофон. Введите текст вручную.')
  }
  return cancel
}
