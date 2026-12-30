import { useEffect, useRef, useState } from 'react'
import { CameraIcon, MinusIcon, PlusIcon } from './icons.jsx'

export function LocalPicker({accept, onFile, disabled, children}) {
  const input = useRef(null)
  return <>
    <input type="file" hidden ref={input} accept={accept} onChange={event => {
      const file = event.target.files?.[0]
      event.target.value = ''
      if (file) onFile(file)
    }} />
    <button type="button" className="btn btn--ghost" disabled={disabled}
      onClick={() => input.current.click()}>{children}</button>
  </>
}

function Viewer({source, invalid}) {
  const [url,setUrl] = useState('')
  const [zoom,setZoom] = useState(100)
  useEffect(() => {
    const local = URL.createObjectURL(source)
    setUrl(local)
    setZoom(100)
    return () => URL.revokeObjectURL(local)
  },[source])
  if (!url) return null
  if (source.type === 'application/pdf') return <>
    <object className="labels-view" data={url} type="application/pdf" aria-label="Оригинал чека в PDF">
      Встроенный просмотр PDF недоступен. Откройте документ отдельно.
    </object>
    <a href={url} target="_blank" rel="noopener noreferrer">Открыть PDF в отдельной вкладке</a>
  </>
  return <>
    <div className="labels-view" tabIndex={0} role="region" aria-label="Фото чека">
      <img src={url} alt="Оригинал чека" style={{width:zoom+'%'}} onError={invalid} />
    </div>
    <div className="labels-bar">
      <button type="button" className="btn btn--ghost" disabled={zoom <= 50} aria-label="Уменьшить"
        onClick={() => setZoom(zoom-25)}><MinusIcon /></button>
      <button type="button" className="btn btn--link" title="По ширине" onClick={() => setZoom(100)}>{zoom}%</button>
      <button type="button" className="btn btn--ghost" disabled={zoom >= 400} aria-label="Увеличить"
        onClick={() => setZoom(zoom+25)}><PlusIcon /></button>
    </div>
  </>
}

export function AdminReceiptSource({source, open, close, invalid}) {
  return <section className="labels-source labels-panel" aria-label="Оригинал">
    <div className="labels-bar">
      <h2>Оригинал</h2>
      {source && <button type="button" className="btn btn--link" onClick={close}>Убрать</button>}
    </div>
    {source ? <Viewer source={source} invalid={invalid} /> : <div className="labels-empty">
      <CameraIcon />
      <strong>Фото или PDF чека</strong>
      <p>JPEG, PNG, WebP или PDF до 32 МиБ. Выбирайте только доверенные файлы.</p>
    </div>}
    <LocalPicker accept="image/jpeg,image/png,image/webp,application/pdf" onFile={open}>
      {source ? 'Заменить оригинал' : 'Выбрать файл'}
    </LocalPicker>
    <small>Оригинал остаётся на устройстве. В JSON он не попадает.</small>
  </section>
}
