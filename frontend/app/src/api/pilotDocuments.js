const order = ['privacy', 'participation', 'research', 'F1', 'V1', 'M1', 'M2', 'M3']

export async function loadPilotDocuments(signal) {
  // The session client adds a bearer token even to GET requests.
  const base = import.meta.env?.VITE_API_URL ?? '/api'
  const response = await fetch(`${base}/pilot/documents`, {
    credentials: 'omit', cache: 'no-store', referrerPolicy: 'no-referrer', signal,
  })
  if (!response.ok) throw new Error('Не удалось загрузить документы')
  const { mode, version, documents } = await response.json()
  const ordered = order.map(code => documents.find(doc => doc.code === code)).filter(Boolean)
  if (ordered[0]?.code !== 'privacy') throw new Error('Нет политики конфиденциальности')
  return { mode, version, documents: ordered }
}
