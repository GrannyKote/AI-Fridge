import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { loadPilotDocuments } from '../api/pilotDocuments.js'
import '../styles/pilotDocuments.css'

export function PilotDocuments({ data: { mode, version, documents } }) {
  return <>
    <p className="pilot-documents__status">
      {mode === 'live' ? 'Документы пилота' : 'Проект документов'} · Версия {version}
      {mode === 'disabled' && '. Пилот отключён.'}
      {mode === 'dry_run' && '. Тестовый режим.'}
    </p>
    {documents.map(doc =>
      <details key={doc.code} open={doc.code === 'privacy'}>
        <summary>{doc.title}</summary>
        <p className="pilot-documents__version">Версия {doc.version}</p>
        <div className="pilot-documents__text">
          {doc.available && doc.text?.trim() ? doc.text : 'Текст документа пока недоступен.'}
        </div>
      </details>
    )}
  </>
}

export default function PilotDocumentsPage() {
  const [data, setData] = useState(null)
  const [failed, setFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    loadPilotDocuments(controller.signal).then(result => {
      if (!controller.signal.aborted) setData(result)
    }).catch(() => {
      if (!controller.signal.aborted) setFailed(true)
    })
    return () => controller.abort()
  }, [attempt])

  return <main className="pilot-documents">
    <title>Политика и условия пилота · ПродуктыДома</title>
    <Link to="/">ПродуктыДома</Link>
    <h1>Политика конфиденциальности и условия пилота</h1>
    <p>Чтение документов не означает согласия на участие в пилоте.</p>
    {failed ? <>
      <p role="alert">Не удалось загрузить документы.</p>
      <button className="btn btn--ghost" type="button" onClick={() => {
        setFailed(false)
        setAttempt(value => value + 1)
      }}>Попробовать снова</button>
    </> : data ? <PilotDocuments data={data} /> : <p role="status">Загружаем документы…</p>}
  </main>
}
