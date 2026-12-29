import { useEffect, useMemo, useState } from 'react'
import { ReadyContext } from '../lib/useReadyMeals.js'
import { request } from '../api/client.js'
import { usePurchaseChanged } from '../lib/purchaseEvents.js'
import { agenda, familyDay } from '../lib/servings.js'

// Один снимок семьи для колокольчика, календаря и главной страницы.
export function ReadyMeals({groupId, children}) {
  const [today, setToday] = useState(familyDay)
  const [revision, refresh] = useState(0)
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')
  const reload = () => refresh(n=>n+1)
  usePurchaseChanged(reload)
  useEffect(() => {
    const tick = () => setToday(familyDay())
    const timer = setInterval(tick, 60000)
    function focus() { tick(); reload() }
    window.addEventListener('focus', focus)
    return () => { clearInterval(timer); window.removeEventListener('focus', focus) }
  }, [])
  useEffect(() => {
    if (!groupId) return
    const controller = new AbortController()
    const { signal } = controller
    request('/groups/' + groupId + '/meals/leftovers?include_today=true', {signal})
      .then(data => {
        if (!signal.aborted) { setRows(data); setError('') }
      })
      .catch(e => { if (!signal.aborted) setError(e.message) })
    return () => controller.abort()
  }, [groupId,today,revision])
  const items = useMemo(()=>agenda((rows || []).filter(r=>r.remaining !== 0), today), [rows,today])
  const activity = (rows || []).filter(r=>r.today === today && (r.eaten_today || r.discarded_today))
  const alerts = items.filter(item=>item.warning)
  return <ReadyContext.Provider value={{today,items,activity,alerts,reload,error,loading:rows == null && !!groupId}}>
    {children}
  </ReadyContext.Provider>
}
